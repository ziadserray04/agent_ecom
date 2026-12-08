"use client";

// Espace client : conversation avec l'assistant virtuel, puis avec un conseiller apres un transfert.
// Les details techniques (agent, IA ou modele) ne s'affichent qu'en mode demo (?demo=1 a la connexion).
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import DeliveryTrack from "../../components/DeliveryTrack";
import { api, session } from "../../lib/api";
import {
  CATEGORY, ORDER_STATUS, REFUND, TICKET_STATUS, isDemo, label, money, niceDate, orderRef, orderStep, shortDate,
} from "../../lib/labels";

const OPEN_STATUSES = ["open", "waiting_advisor", "in_progress"];
const ORDER_ID = /\b[0-9a-f]{32}\b/gi;
const AGENT_NAMES = { triage: "Triage", tracking: "Tracking", complaints: "Complaints", escalation: "Escalation" };
const QUICK_ACTIONS = [
  ["Track my order", "Where is my order?"],
  ["Report a problem", "I have a problem with my order"],
  ["My tickets", "Is there any update on my ticket?"],
  ["Talk to an advisor", "I want to talk to a human advisor"],
];
const WELCOME = {
  role: "assistant",
  text: "Hello! How can I help you today? I can track an order, help with a problem on an order, " +
    "give you news about your tickets, or put you in touch with an advisor.",
};

function friendlyError(err) {
  if (err.status === 0 || err.status === 503) return "The service is not available right now. Try again in a minute.";
  return "Your message was not sent. Try again.";
}

// Remplace les numeros de commande (32 caracteres) par une reference courte et cliquable.
function MessageText({ text, onOrderClick }) {
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(ORDER_ID)) {
    parts.push(text.slice(last, match.index));
    const id = match[0].toLowerCase();
    parts.push(
      <button key={match.index} type="button" className="ref" title="Ask about this order"
        aria-label={`Ask about order ${orderRef(id)}`} onClick={() => onOrderClick(id)}>
        {orderRef(id)}
      </button>,
    );
    last = match.index + match[0].length;
  }
  parts.push(text.slice(last));
  return <>{parts}</>;
}

export default function ChatPage() {
  const router = useRouter();
  const [token, setToken] = useState(null);
  const [messages, setMessages] = useState([WELCOME]);
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState(null);
  const [orders, setOrders] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [handoffTicket, setHandoffTicket] = useState(null);
  const [drawer, setDrawer] = useState(false);
  const [demo, setDemo] = useState(false);
  const [showTech, setShowTech] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const seenEvents = useRef(new Set());
  const bottom = useRef(null);

  const logout = useCallback(() => {
    session.remove("customer_token");
    session.remove("customer_id");
    router.replace("/");
  }, [router]);

  const call = useCallback(
    async (path, options = {}) => {
      try {
        return await api(path, { ...options, token });
      } catch (err) {
        if (err.status === 401) logout(); // session expiree : retour a la connexion
        throw err;
      }
    },
    [token, logout],
  );

  useEffect(() => {
    const saved = session.get("customer_token");
    if (!saved) {
      router.replace("/");
      return;
    }
    setToken(saved);
    setDemo(isDemo());
  }, [router]);

  const refreshAccount = useCallback(async () => {
    if (!token) return;
    try {
      const [o, t] = await Promise.all([call("/me/orders"), call("/me/tickets")]);
      setOrders(o.orders);
      setTickets(t.tickets);
      setLoaded(true);
    } catch {
      /* la liste sera rechargee au prochain message */
    }
  }, [token, call]);

  useEffect(() => {
    refreshAccount();
  }, [refreshAccount]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  // Apres un transfert : toutes les 5 s, on affiche les nouvelles reponses du conseiller.
  useEffect(() => {
    if (!handoffTicket || !token) return undefined;
    const poll = async () => {
      try {
        const ticket = await call(`/me/tickets/${handoffTicket}`);
        for (const event of ticket.events.filter((e) => e.author === "advisor" && e.event_type === "message")) {
          const key = `${event.created_at}|${event.message}`;
          if (seenEvents.current.has(key)) continue;
          seenEvents.current.add(key);
          setMessages((m) => [...m, { role: "advisor", text: event.message }]);
        }
        if (!OPEN_STATUSES.includes(ticket.status)) {
          setMessages((m) => [...m, { role: "notice", text: "Your ticket is resolved. The virtual assistant is back." }]);
          setHandoffTicket(null);
          refreshAccount();
        }
      } catch {
        /* nouvel essai au prochain tour */
      }
    };
    poll();
    const timer = setInterval(poll, 5000);
    return () => clearInterval(timer);
  }, [handoffTicket, token, call, refreshAccount]);

  async function send(text) {
    const message = (text ?? input).trim();
    if (!message || busy) return;
    setInput("");
    setError("");
    setDrawer(false);
    setMessages((m) => [...m, { role: "user", text: message }]);
    setBusy(true);
    try {
      const data = await call("/chat", { method: "POST", body: { message, conversation_id: conversationId } });
      setConversationId(data.conversation_id);
      setMessages((m) => [
        ...m,
        { role: "assistant", text: data.reply, agent: data.agent, source: data.source, llm: data.llm_available },
      ]);
      if (data.escalated && data.ticket_id && data.ticket_id !== handoffTicket) {
        setHandoffTicket(data.ticket_id);
        setMessages((m) => [...m, { role: "notice", text: "You are now in touch with a support advisor." }]);
      }
      refreshAccount();
    } catch (err) {
      if (err.status !== 401) setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event) {
    event.preventDefault();
    send();
  }

  function onKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  }

  if (!token) return null;

  const human = Boolean(handoffTicket);

  return (
    <>
      <header className="topbar">
        <div className="brand"><span className="logo">SC</span> Support Center</div>
        <div className="row">
          {demo && (
            <label className="switch">
              <input type="checkbox" checked={showTech} onChange={(e) => setShowTech(e.target.checked)} />
              Technical details
            </label>
          )}
          <button className="ghost small" onClick={() => setDrawer(true)}>My orders</button>
          <button className="ghost small" onClick={logout}>Sign out</button>
        </div>
      </header>

      <main className="support">
        <section className="chat" aria-label="Conversation with support">
          <div className={`chat-head${human ? " human" : ""}`}>
            <span className={`avatar${human ? " human" : ""}`} aria-hidden="true">{human ? "SA" : "VA"}</span>
            <div>
              <div className="who">{human ? "Support advisor" : "Virtual assistant"}</div>
              <div className="state">
                {human ? `An advisor is handling ticket #${handoffTicket}` : "Usually replies in a few seconds"}
              </div>
            </div>
          </div>

          <div className="messages" role="log" aria-live="polite" aria-relevant="additions">
            {messages.map((m, i) =>
              m.role === "notice" ? (
                <div key={i} className="notice">{m.text}</div>
              ) : (
                <div key={i} className={`msg ${m.role}`}>
                  {m.role === "advisor" && <span className="sender">Support advisor</span>}
                  <div className="bubble">
                    <MessageText text={m.text} onOrderClick={(id) => send(`Order ${id}`)} />
                  </div>
                  {demo && showTech && m.role === "assistant" && m.agent && (
                    <div className="tech">
                      <span>Agent: {AGENT_NAMES[m.agent] || m.agent}</span>
                      <span>{m.source === "llm" ? "Written by the LLM, checked" : "Template reply"}</span>
                      {m.llm === false && <span>LLM offline: rules used</span>}
                    </div>
                  )}
                </div>
              ),
            )}
            {busy && (
              <div className="typing" role="status" aria-label="The assistant is typing">
                <span /><span /><span />
              </div>
            )}
            <div ref={bottom} />
          </div>

          {!busy && !human && (
            <div className="quick">
              {QUICK_ACTIONS.map(([title, text]) => (
                <button key={title} type="button" className="chip" onClick={() => send(text)}>{title}</button>
              ))}
            </div>
          )}

          <form className="composer" onSubmit={onSubmit}>
            {error && <div className="alert" role="alert">{error}</div>}
            <div className="row">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={onKeyDown}
                placeholder={human ? "Write to the advisor..." : "Ask about an order..."}
                aria-label="Your message"
                maxLength={1000}
              />
              <button type="submit" disabled={busy || !input.trim()}>Send</button>
            </div>
            <span className="hint">Press Enter to send, Shift + Enter for a new line.</span>
          </form>
        </section>
      </main>

      {drawer && (
        <>
          <div className="overlay" onClick={() => setDrawer(false)} />
          <aside className="drawer" role="dialog" aria-modal="true" aria-label="My orders and tickets">
            <div className="spread">
              <h2 style={{ fontSize: "var(--t-lg)" }}>My account</h2>
              <button className="ghost small" onClick={() => setDrawer(false)} autoFocus>Close</button>
            </div>

            <section>
              <h3>My orders</h3>
              {!loaded && <div className="stack"><span className="skeleton" /><span className="skeleton" style={{ width: "60%" }} /></div>}
              {loaded && orders.length === 0 && (
                <div className="empty"><b>No orders yet</b>Your orders will appear here.</div>
              )}
              {orders.map((o) => {
                const [statusText, tone] = label(ORDER_STATUS, o.status);
                const step = orderStep(o.status);
                return (
                  <div key={o.order_id} className="order-card">
                    <div className="spread">
                      <span className="title num">Order {orderRef(o.order_id)}</span>
                      <span className={`pill ${tone}`}>{statusText}</span>
                    </div>
                    {step !== null && <DeliveryTrack step={step} compact />}
                    <div className="spread small-text">
                      <span className="num">
                        {niceDate(o.purchased_at)} - {o.items_count} item{o.items_count > 1 ? "s" : ""} - {money(o.total_amount)}
                      </span>
                    </div>
                    {o.status !== "delivered" && o.estimated_delivery && step !== null && (
                      <span className="small-text">Expected delivery: {shortDate(o.estimated_delivery)}</span>
                    )}
                    <button className="quiet" style={{ alignSelf: "flex-start" }} onClick={() => send(`Where is my order ${o.order_id}?`)}>
                      Ask about this order
                    </button>
                  </div>
                );
              })}
            </section>

            <section>
              <h3>My tickets</h3>
              {loaded && tickets.length === 0 && (
                <div className="empty"><b>No tickets yet</b>When you report a problem, you can follow it here.</div>
              )}
              {tickets.map((t) => {
                const [statusText, tone] = label(TICKET_STATUS, t.status);
                return (
                  <div key={t.ticket_id} className="order-card">
                    <div className="spread">
                      <span className="title num">Ticket #{t.ticket_id}</span>
                      <span className={`pill ${tone}`}>{statusText}</span>
                    </div>
                    <span className="small-text">
                      {CATEGORY[t.category] || "Support ticket"}
                      {t.order_id ? ` - order ${orderRef(t.order_id)}` : ""}
                    </span>
                    {t.refund_status !== "none" && REFUND[t.refund_status] && (
                      <span className="small-text">{REFUND[t.refund_status]}{t.refund_amount ? `: ${money(t.refund_amount)}` : ""}</span>
                    )}
                  </div>
                );
              })}
            </section>
          </aside>
        </>
      )}
    </>
  );
}

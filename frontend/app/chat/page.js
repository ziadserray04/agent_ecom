"use client";

// Espace client : conversation avec l'assistant virtuel, puis avec un conseiller apres un transfert.
// Le client suit aussi ses tickets ici : reponses du conseiller, decision de remboursement, resolution.
// Les details techniques (agent, IA ou modele) ne s'affichent qu'en mode demo (?demo=1 a la connexion).
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import DeliveryTrack from "../../components/DeliveryTrack";
import { BoxIcon, LogoutIcon, SendIcon, ThumbDownIcon, ThumbUpIcon } from "../../components/Icons";
import RevealText from "../../components/RevealText";
import { api, session } from "../../lib/api";
import {
  CATEGORY, ORDER_STATUS, REFUND, TICKET_STATUS, isDemo, label, money, niceDate, orderRef, orderStep, shortDate,
} from "../../lib/labels";

const OPEN_STATUSES = ["open", "waiting_advisor", "in_progress"];
const AGENT_NAMES = { triage: "Triage", tracking: "Tracking", complaints: "Complaints", escalation: "Escalation" };
// Qui a compris le message (mode demo) : regles, NOTRE modele entraine, LLM, ou contexte de la conversation.
const TRIAGE_NAMES = { rules: "rules", model: "our trained model", llm: "LLM", context: "conversation context" };
const WRITER_NAMES = { trained: "Written by our trained model", llm: "Written by Qwen (LLM), checked", template: "Template reply" };
// null = ouvre le choix du probleme (reclamation guidee) au lieu d'envoyer une phrase.
const QUICK_ACTIONS = [
  ["Track my order", "Where is my order?"],
  ["Report a problem", null],
  ["My tickets", "Is there any update on my ticket?"],
  ["Talk to an advisor", "I want to talk to a human advisor"],
];
// Reclamation guidee : phrases claires, reconnues par les regles (bonne categorie, sans attendre le LLM).
const PROBLEMS = [
  { title: "Late delivery", text: (id) => `My order ${id} is late.` },
  { title: "Not received", text: (id) => `I did not receive my order ${id} yet.` },
  { title: "Damaged item", text: (id) => `My order ${id} arrived damaged.` },
  { title: "Wrong item", text: (id) => `My order ${id} has the wrong item.` },
  { title: "Refund", text: (id) => `I want a refund for my order ${id}, please.` },
];
// Ce que fait le systeme pendant l'attente (affiche tour a tour).
const THINKING_STEPS = [
  "Reading your message", "Looking up your order details", "Writing the reply", "Double-checking the facts",
  "Still working on it. This can take up to 30 seconds",
];
const WELCOME = {
  id: 0,
  role: "assistant",
  animate: true,
  text: "Hello! How can I help you today? I can track an order, help with a problem on an order, " +
    "give you news about your tickets, or put you in touch with an advisor.",
};

function friendlyError(err) {
  if (err.status === 0 || err.status === 503) return "The service is not available right now. Try again in a minute.";
  return "Your message was not sent. Try again.";
}

// Phrase de reclamation, avec ou sans numero de commande (sans espace en trop).
function problemSentence(problem, orderId) {
  return problem.text(orderId || "").replace(/\s+/g, " ").replace(" .", ".").replace(" ,", ",");
}

// Boutons proposes apres la derniere reponse du robot (sinon les actions habituelles).
function followUps(last) {
  if (!last || last.role !== "assistant" || !last.orderId) return null;
  const ref = orderRef(last.orderId);
  const common = [
    { title: "My tickets", text: "Is there any update on my ticket?" },
    { title: "Talk to an advisor", text: "I want to talk to a human advisor" },
  ];
  if (last.agent === "tracking") return [{ title: `Problem with order ${ref}`, problemFor: last.orderId }, ...common];
  if (last.agent === "complaints") return [{ title: `Track order ${ref}`, text: `Where is my order ${last.orderId}?` }, ...common];
  return null;
}

// "Cette reponse vous a aide ?" : l'avis est enregistre avec l'auteur de la reponse (notre modele, Qwen, template).
function RateReply({ state, onRate }) {
  if (state === "up" || state === "down") {
    return <span className="rate done" role="status">Thanks for your feedback.</span>;
  }
  return (
    <span className="rate" role="group" aria-label="Was this reply helpful?">
      <span>Helpful?</span>
      <button type="button" className="icon-btn" aria-label="Yes, this reply was helpful" onClick={() => onRate(true)}>
        <ThumbUpIcon />
      </button>
      <button type="button" className="icon-btn" aria-label="No, this reply was not helpful" onClick={() => onRate(false)}>
        <ThumbDownIcon />
      </button>
      {state === "error" && <span className="rate-error">Not saved. Try again.</span>}
    </span>
  );
}

function refundNotice(ticket) {
  if (ticket.refund_status === "approved_simulated") {
    return `Ticket #${ticket.ticket_id}: your refund of ${money(ticket.refund_amount)} is approved. ` +
      "This is a simulation: no real payment is made.";
  }
  return `Ticket #${ticket.ticket_id}: your refund request was declined.`;
}

function EngineAnswer({ title, answer, onOrderClick, rateState, onRate }) {
  return (
    <div className="compare-col">
      <div className="spread">
        <b>{title}</b>
        <span className="small-text num">{answer.seconds} s</span>
      </div>
      <p><RevealText text={answer.reply} onOrderClick={onOrderClick} /></p>
      <div className="tech">
        {answer.triage_source && (
          <span>
            Understood by: {TRIAGE_NAMES[answer.triage_source] || answer.triage_source}
            {answer.triage_confidence ? ` (${Math.round(answer.triage_confidence * 100)}%)` : ""}
          </span>
        )}
        <span>Agent: {AGENT_NAMES[answer.agent] || answer.agent}</span>
        <span>{WRITER_NAMES[answer.source] || "Template reply"}</span>
      </div>
      <RateReply state={rateState} onRate={onRate} />
    </div>
  );
}

function CompareCard({ state, onOrderClick, votes, onRate }) {
  if (state.loading) {
    return <div className="compare small-text" role="status">Asking both models... Qwen can take up to 30 seconds.</div>;
  }
  if (state.error) return <div className="compare alert" role="alert">{state.error}</div>;
  return (
    <div className="compare" aria-label="Comparison of the two models">
      <EngineAnswer title="Our trained model" answer={state.data.trained} onOrderClick={onOrderClick}
        rateState={votes.trained} onRate={(helpful) => onRate("trained", state.data.trained, helpful)} />
      <EngineAnswer title="Qwen (pre-trained model)" answer={state.data.qwen} onOrderClick={onOrderClick}
        rateState={votes.qwen} onRate={(helpful) => onRate("qwen", state.data.qwen, helpful)} />
      <p className="compare-note small-text">Comparison only: nothing is saved, so ticket numbers shown here are not real tickets.</p>
    </div>
  );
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
  const [thinkingStep, setThinkingStep] = useState(0);
  const [error, setError] = useState("");
  const [handoffTicket, setHandoffTicket] = useState(null);
  const [handoffStatus, setHandoffStatus] = useState(null);
  const [picker, setPicker] = useState(null); // reclamation guidee : { step: "problem" } ou { step: "order", problem }
  const [drawer, setDrawer] = useState(false);
  const [demo, setDemo] = useState(false);
  const [showTech, setShowTech] = useState(false);
  const [compares, setCompares] = useState({}); // id du message -> { loading, data, error }
  const [votes, setVotes] = useState({}); // avis du client : cle -> "up", "down" ou "error"
  const [loaded, setLoaded] = useState(false);
  const nextId = useRef(1);
  const seenEvents = useRef(new Set());
  const followed = useRef(null); // ticket_id -> updated_at deja vus (pour reperer ce que le conseiller a fait)
  const following = useRef(false);
  const handoffRef = useRef(null);
  const handoffStatusRef = useRef(null);
  const listRef = useRef(null);
  const inputRef = useRef(null);
  const accountButton = useRef(null);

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

  // Ajoute un message a la conversation et renvoie son identifiant.
  const add = useCallback((message) => {
    const id = nextId.current++;
    setMessages((m) => [...m, { ...message, id }]);
    return id;
  }, []);

  const setHandoff = useCallback((ticketId, status) => {
    handoffRef.current = ticketId;
    handoffStatusRef.current = status;
    setHandoffTicket(ticketId);
    setHandoffStatus(status);
  }, []);

  useEffect(() => {
    const saved = session.get("customer_token");
    if (!saved) {
      router.replace("/");
      return;
    }
    setToken(saved);
    const demoMode = isDemo();
    setDemo(demoMode);
    setShowTech(demoMode); // en demo, les details techniques sont visibles des le debut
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

  // Toujours voir le dernier message (aussi pendant que le texte apparait).
  const scrollToEnd = useCallback((smooth = false) => {
    const list = listRef.current;
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }, []);

  useEffect(() => {
    scrollToEnd(true);
  }, [messages, busy, picker, scrollToEnd]);

  // Pendant l'attente, on montre ce que fait le systeme, etape par etape.
  useEffect(() => {
    if (!busy) return undefined;
    setThinkingStep(0);
    const timer = setInterval(() => setThinkingStep((s) => Math.min(s + 1, THINKING_STEPS.length - 1)), 3500);
    return () => clearInterval(timer);
  }, [busy]);

  // La zone de saisie grandit avec le texte (jusqu'a 150 px).
  useEffect(() => {
    const box = inputRef.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight, 150)}px`;
  }, [input]);

  // Affiche dans le chat ce que le conseiller a fait sur un ticket depuis "since".
  const announce = useCallback(
    (ticket, since) => {
      const id = ticket.ticket_id;
      const isHandoff = id === handoffRef.current;
      const sinceTime = new Date(since).getTime();
      const closed = !OPEN_STATUSES.includes(ticket.status);
      if (isHandoff && ticket.status === "in_progress" && handoffStatusRef.current === "waiting_advisor") {
        add({ role: "notice", text: "An advisor joined the conversation." });
      }
      if (isHandoff) setHandoff(id, ticket.status);
      let statusChanged = false;
      for (const event of ticket.events) {
        if (event.author !== "advisor" || new Date(event.created_at).getTime() <= sinceTime) continue;
        const key = `${id}|${event.created_at}|${event.event_type}|${event.message}`;
        if (seenEvents.current.has(key)) continue;
        seenEvents.current.add(key);
        if (event.event_type === "message") {
          add({ role: "advisor", ticket: isHandoff ? null : id, text: event.message, animate: true });
        } else if (event.event_type === "refund") {
          add({ role: "notice", tone: ticket.refund_status === "approved_simulated" ? "ok" : "bad", text: refundNotice(ticket) });
        } else if (event.event_type === "status_change") {
          statusChanged = true;
        }
      }
      if (closed && (statusChanged || isHandoff)) {
        const word = ticket.status === "closed" ? "closed" : "resolved";
        add({
          role: "notice",
          tone: "ok",
          text: isHandoff ? `Ticket #${id} is ${word}. The virtual assistant is back.` : `Ticket #${id} is ${word}.`,
        });
      }
      if (isHandoff && closed) setHandoff(null, null);
    },
    [add, setHandoff],
  );

  // Suivi des tickets : on compare les dates de mise a jour, puis on lit le detail des tickets qui ont change.
  const follow = useCallback(async () => {
    if (following.current) return;
    following.current = true;
    try {
      const list = (await call("/me/tickets")).tickets;
      setTickets(list);
      const before = followed.current;
      followed.current = new Map(list.map((t) => [t.ticket_id, t.updated_at]));
      if (!before) return; // premier passage : on retient l'etat actuel, sans rien annoncer
      for (const item of list) {
        const previous = before.get(item.ticket_id);
        if (previous === item.updated_at) continue;
        if (previous === undefined && item.updated_at === item.created_at) continue; // ticket tout neuf
        const ticket = await call(`/me/tickets/${item.ticket_id}`);
        announce(ticket, previous ?? item.created_at);
      }
    } catch {
      /* nouvel essai au prochain tour */
    } finally {
      following.current = false;
    }
  }, [call, announce]);

  // Toutes les 5 s pendant un transfert, toutes les 8 s s'il reste un ticket ouvert, sinon jamais.
  const hasOpenTicket = tickets.some((t) => OPEN_STATUSES.includes(t.status));
  useEffect(() => {
    if (!token || (!handoffTicket && !hasOpenTicket)) return undefined;
    follow();
    const timer = setInterval(follow, handoffTicket ? 5000 : 8000);
    return () => clearInterval(timer);
  }, [token, handoffTicket, hasOpenTicket, follow]);

  const closeDrawer = useCallback(() => {
    setDrawer(false);
    if (accountButton.current) accountButton.current.focus();
  }, []);

  // Echap ferme le panneau "My account".
  useEffect(() => {
    if (!drawer) return undefined;
    const onKey = (event) => {
      if (event.key === "Escape") closeDrawer();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer, closeDrawer]);

  async function send(text) {
    const message = (text ?? input).trim();
    if (!message || busy) return;
    setInput("");
    setError("");
    setDrawer(false);
    setPicker(null);
    const userMessage = add({ role: "user", text: message });
    setBusy(true);
    try {
      const data = await call("/chat", { method: "POST", body: { message, conversation_id: conversationId } });
      setConversationId(data.conversation_id);
      if (data.intent === "handoff") {
        // Conversation chez le conseiller : le message lui est transmis, pas de bulle du robot.
        setMessages((m) => m.map((x) => (x.id === userMessage ? { ...x, sent: true } : x)));
      } else {
        add({
          role: "assistant", text: data.reply, agent: data.agent, source: data.source, llm: data.llm_available,
          triage: data.triage_source, confidence: data.triage_confidence, question: message, animate: true,
          intent: data.intent, orderId: data.order_id, conversation: data.conversation_id,
        });
      }
      if (data.escalated && data.ticket_id && data.ticket_id !== handoffRef.current) {
        setHandoff(data.ticket_id, "waiting_advisor");
        add({ role: "notice", text: "Your conversation is transferred to a support advisor." });
      }
      refreshAccount();
    } catch (err) {
      if (err.status !== 401) setError(friendlyError(err));
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.focus();
    }
  }

  // La meme question posee a notre modele et a Qwen (rien n'est enregistre cote serveur).
  async function compare(m) {
    setCompares((c) => ({ ...c, [m.id]: { loading: true } }));
    try {
      const data = await call("/chat/compare", { method: "POST", body: { message: m.question, order_id: m.orderId || null } });
      setCompares((c) => ({ ...c, [m.id]: { data } }));
    } catch (err) {
      if (err.status !== 401) setCompares((c) => ({ ...c, [m.id]: { error: friendlyError(err) } }));
    }
  }

  // Avis du client sur une reponse (cle = message, ou message + moteur dans la comparaison).
  async function rate(key, answer, helpful) {
    setVotes((v) => ({ ...v, [key]: helpful ? "up" : "down" }));
    const body = {
      conversation_id: answer.conversation || null, source: answer.source, agent: answer.agent || null,
      intent: answer.intent || null, helpful, question: answer.question || null, reply: answer.text || answer.reply,
    };
    try {
      await call("/chat/feedback", { method: "POST", body });
    } catch (err) {
      if (err.status !== 401) setVotes((v) => ({ ...v, [key]: "error" }));
    }
  }

  function chooseProblem(problem) {
    if (picker && picker.orderFor) send(problemSentence(problem, picker.orderFor));
    else if (orders.length > 1) setPicker({ step: "order", problem });
    else send(problemSentence(problem, orders[0] && orders[0].order_id));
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
  const next = followUps(messages[messages.length - 1]);
  const waitingAdvisor = human && handoffStatus === "waiting_advisor";
  const openTickets = tickets.filter((t) => OPEN_STATUSES.includes(t.status)).length;
  const accountLabel = openTickets
    ? `My account, ${openTickets} open ticket${openTickets > 1 ? "s" : ""}`
    : "My account";

  return (
    <>
      <header className="topbar">
        <div className="brand"><span className="logo">SC</span> Support Center</div>
        <div className="row">
          {demo && <a className="link-button" href="/model">Our model</a>}
          {demo && (
            <label className="switch">
              <input type="checkbox" checked={showTech} onChange={(e) => setShowTech(e.target.checked)} />
              Technical details
            </label>
          )}
          <button ref={accountButton} className="ghost small" onClick={() => setDrawer(true)} aria-label={accountLabel} title={accountLabel}>
            <BoxIcon className="btn-icon" /> <span className="label-text">My account</span>
            {openTickets > 0 && <span className="badge" aria-hidden="true">{openTickets}</span>}
          </button>
          <button className="ghost small" onClick={logout} aria-label="Sign out"><LogoutIcon className="btn-icon" /> <span className="label-text">Sign out</span></button>
        </div>
      </header>

      <main className="support">
        <section className="chat" aria-label="Conversation with support">
          <div className={`chat-head${human ? " human" : ""}`}>
            <span key={human ? "sa" : "va"} className={`avatar${human ? " human" : ""}`} aria-hidden="true">{human ? "SA" : "VA"}</span>
            <div>
              <div className="who">{human ? "Support advisor" : "Virtual assistant"}</div>
              <div className="state">
                {!human && "Replies in less than a minute"}
                {waitingAdvisor && `Waiting for an advisor (ticket #${handoffTicket})`}
                {human && !waitingAdvisor && `An advisor is handling ticket #${handoffTicket}`}
              </div>
            </div>
          </div>

          <div className="messages" ref={listRef} role="log" aria-live="polite" aria-relevant="additions">
            {messages.map((m) =>
              m.role === "notice" ? (
                <div key={m.id} className={`notice${m.tone ? ` ${m.tone}` : ""}`}>{m.text}</div>
              ) : (
                <div key={m.id} className={`msg ${m.role}`}>
                  {m.role === "advisor" && (
                    <span className="sender">{m.ticket ? `Support advisor, ticket #${m.ticket}` : "Support advisor"}</span>
                  )}
                  <div className="bubble">
                    <RevealText
                      text={m.text}
                      animate={Boolean(m.animate)}
                      onOrderClick={(id) => send(`Where is my order ${id}?`)}
                      onProgress={scrollToEnd}
                    />
                  </div>
                  {m.sent && <span className="sent">Sent to the advisor</span>}
                  {demo && showTech && m.role === "assistant" && m.agent && (
                    <div className="tech">
                      {m.triage && (
                        <span>
                          Understood by: {TRIAGE_NAMES[m.triage] || m.triage}
                          {m.confidence ? ` (${Math.round(m.confidence * 100)}%)` : ""}
                        </span>
                      )}
                      <span>Agent: {AGENT_NAMES[m.agent] || m.agent}</span>
                      <span>{WRITER_NAMES[m.source] || "Template reply"}</span>
                      {m.llm === false && <span>LLM offline: rules used</span>}
                    </div>
                  )}
                  {m.role === "assistant" && (WRITER_NAMES[m.source] || (demo && m.orderId && !compares[m.id])) && (
                    <div className="msg-tools">
                      {WRITER_NAMES[m.source] && (
                        <RateReply state={votes[m.id]} onRate={(helpful) => rate(m.id, m, helpful)} />
                      )}
                      {/* Comparaison seulement quand une commande precise est traitee (sinon les 2 reponses sont le meme template). */}
                      {demo && m.question && m.orderId && !compares[m.id] && (
                        <button type="button" className="quiet compare-link" onClick={() => compare(m)}>
                          Compare our model and Qwen
                        </button>
                      )}
                    </div>
                  )}
                  {compares[m.id] && (
                    <CompareCard
                      state={compares[m.id]}
                      onOrderClick={(id) => send(`Where is my order ${id}?`)}
                      votes={{ trained: votes[`${m.id}-trained`], qwen: votes[`${m.id}-qwen`] }}
                      onRate={(name, answer, helpful) => rate(`${m.id}-${name}`, { ...answer, question: m.question }, helpful)}
                    />
                  )}
                </div>
              ),
            )}
            {busy && (
              <div className="thinking" role="status">
                <div className="typing" aria-hidden="true"><span /><span /><span /></div>
                <span className="thinking-text">
                  <span key={human ? "advisor" : thinkingStep}>
                    {human ? "Sending to the advisor" : THINKING_STEPS[thinkingStep]}...
                  </span>
                </span>
              </div>
            )}
          </div>

          {!busy && !human && !picker && (
            <div className="quick">
              {(next || QUICK_ACTIONS.map(([title, text]) => ({ title, text }))).map((action, i) => (
                <button key={action.title} type="button" className="chip" style={{ "--i": i }}
                  onClick={() => {
                    if (action.text) send(action.text);
                    else setPicker({ step: "problem", orderFor: action.problemFor || null });
                  }}>
                  {action.title}
                </button>
              ))}
            </div>
          )}

          {!busy && !human && picker && (
            <div className="quick" role="group" aria-labelledby="picker-title">
              <span id="picker-title" className="quick-title">
                {picker.step === "problem"
                  ? `What is the problem${picker.orderFor ? ` with order ${orderRef(picker.orderFor)}` : ""}?`
                  : "Which order is it about?"}
              </span>
              {picker.step === "problem" && PROBLEMS.map((problem, i) => (
                <button key={problem.title} type="button" className="chip" style={{ "--i": i }} onClick={() => chooseProblem(problem)}>
                  {problem.title}
                </button>
              ))}
              {picker.step === "order" && orders.slice(0, 5).map((o, i) => (
                <button key={o.order_id} type="button" className="chip num" style={{ "--i": i }}
                  onClick={() => send(problemSentence(picker.problem, o.order_id))}>
                  {orderRef(o.order_id)} ({label(ORDER_STATUS, o.status)[0]})
                </button>
              ))}
              <button type="button" className="chip cancel" onClick={() => setPicker(null)}>Cancel</button>
            </div>
          )}

          <form className="composer" onSubmit={onSubmit}>
            {error && <div className="alert" role="alert">{error}</div>}
            <div className="row">
              <textarea
                ref={inputRef}
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={onKeyDown}
                placeholder={human ? "Write to the advisor..." : "Ask about an order..."}
                aria-label="Your message"
                maxLength={1000}
              />
              <button type="submit" className="send" disabled={busy || !input.trim()} aria-label="Send">
                <SendIcon className="btn-icon" /> Send
              </button>
            </div>
            <span className="hint">Press Enter to send, Shift + Enter for a new line.</span>
          </form>
        </section>
      </main>

      {drawer && (
        <>
          <div className="overlay" onClick={closeDrawer} />
          <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
            <div className="spread">
              <h2 id="drawer-title" className="drawer-title">My account</h2>
              <button className="ghost small" onClick={closeDrawer} autoFocus>Close</button>
            </div>

            <section>
              <h3>My orders</h3>
              {!loaded && <div className="stack"><span className="skeleton" /><span className="skeleton" style={{ width: "60%" }} /></div>}
              {loaded && orders.length === 0 && (
                <div className="empty"><b>No orders yet</b>Your orders will appear here.</div>
              )}
              {orders.map((o, i) => {
                const [statusText, tone] = label(ORDER_STATUS, o.status);
                const step = orderStep(o.status);
                return (
                  <div key={o.order_id} className="order-card rise" style={{ "--i": i }}>
                    <div className="spread">
                      <span className="title num">Order {orderRef(o.order_id)}</span>
                      <span className={`pill ${tone}`}>{statusText}</span>
                    </div>
                    {step !== null && <DeliveryTrack step={step} compact animate delay={0.25 + i * 0.12} />}
                    <span className="small-text num">
                      {niceDate(o.purchased_at)}, {o.items_count} item{o.items_count > 1 ? "s" : ""}, {money(o.total_amount)}
                    </span>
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
              {tickets.map((t, i) => {
                const [statusText, tone] = label(TICKET_STATUS, t.status);
                return (
                  <div key={t.ticket_id} className="order-card rise" style={{ "--i": i + orders.length }}>
                    <div className="spread">
                      <span className="title num">Ticket #{t.ticket_id}</span>
                      <span className={`pill ${tone}`}>{statusText}</span>
                    </div>
                    <span className="small-text">
                      {CATEGORY[t.category] || "Support ticket"}
                      {t.order_id ? `, order ${orderRef(t.order_id)}` : ""}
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

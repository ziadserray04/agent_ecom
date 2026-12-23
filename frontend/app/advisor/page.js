"use client";

// Console conseiller : liste des tickets (transferts en attente en premier), detail avec la commande
// et l'historique, reponse au client, changement de statut, decision sur un remboursement SIMULE.
import { useCallback, useEffect, useRef, useState } from "react";
import ConfirmDialog from "../../components/ConfirmDialog";
import DeliveryTrack from "../../components/DeliveryTrack";
import { ArrowIcon, LogoutIcon, SendIcon } from "../../components/Icons";
import { ToastStack, useToasts } from "../../components/Toasts";
import { api, session } from "../../lib/api";
import {
  AUTHOR, CATEGORY, ORDER_STATUS, REFUND, TICKET_STATUS, customerRef, humanize, label, lastLine, money, niceDate,
  niceDateTime, orderRef, orderStep, relativeTime, shortDate,
} from "../../lib/labels";

// "refunds" n'est pas un statut : ce sont les tickets avec une demande de remboursement a decider.
const TABS = [
  ["", "All"],
  ["waiting_advisor", "Waiting"],
  ["refunds", "Refunds"],
  ["open", "New"],
  ["in_progress", "In progress"],
  ["resolved", "Resolved"],
  ["closed", "Closed"],
];
const STATUS_OPTIONS = ["open", "waiting_advisor", "in_progress", "resolved", "closed"];

function matchesTab(ticket, tab) {
  if (!tab) return true;
  if (tab === "refunds") return ticket.refund_status === "requested";
  return ticket.status === tab;
}

// Nombre de tickets par onglet.
function countTickets(tickets) {
  const counts = { "": tickets.length, refunds: 0 };
  tickets.forEach((t) => {
    counts[t.status] = (counts[t.status] || 0) + 1;
    if (t.refund_status === "requested") counts.refunds += 1;
  });
  return counts;
}
const OPEN_STATUSES = ["open", "waiting_advisor", "in_progress"];
const PAYMENT = { credit_card: "Credit card", debit_card: "Debit card", boleto: "Boleto", voucher: "Voucher" };

function friendlyError(err) {
  if (err.status === 0 || err.status === 503) return "The service is not available right now. Try again in a minute.";
  if (err.status === 409) return "This refund was already decided.";
  if (err.status === 422) return "Check what you entered and try again.";
  return "The action failed. Try again.";
}

const INTENT = {
  order_tracking: "Order tracking", complaint: "Complaint", ticket_status: "Ticket status",
  human_handoff: "Talk to a person", other: "Other request",
};
const WRITER = { trained: "Our trained model", llm: "Qwen (pre-trained)", template: "Template" };

function percent(value) {
  return value === null || value === undefined ? "-" : `${Math.round(value * 100)}%`;
}

// Aide IA : ce que notre modele entraine comprend du ticket, et un brouillon que le conseiller relit.
function AssistBlock({ suggestion, onUse }) {
  if (!suggestion) return null;
  const s = suggestion;
  let understood = "Not sure";
  if (s.intent) {
    understood = INTENT[s.intent] || s.intent;
    if (s.category && s.category !== "none") understood += `, ${(CATEGORY[s.category] || s.category).toLowerCase()}`;
  }
  const by = s.understood_by === "model" ? `our trained model, ${percent(s.confidence)} sure`
    : s.understood_by === "rules" ? "clear keywords (rules)" : "our model is not sure";
  return (
    <section className="block assist" style={{ "--i": 3 }} aria-label="AI assistant">
      <div className="spread">
        <h3>AI assistant</h3>
        <span className="pill info">{s.written_by === "trained" ? "Our trained model" : "Template"}</span>
      </div>
      {s.customer_message && <p className="assist-quote">&ldquo;{humanize(s.customer_message)}&rdquo;</p>}
      <p className="small-text">Understood: <b>{understood}</b> ({by}).</p>
      <div className="assist-draft">{s.draft}</div>
      <div className="actions">
        <span className="small-text">
          {s.checked ? "Only facts from the database." : "Check the facts before sending."} Edit it before sending.
        </span>
        <button type="button" className="ghost" onClick={() => onUse(s.draft)}>Use this draft</button>
      </div>
    </section>
  );
}

function BarList({ rows }) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <div className="mp-bars" role="list">
      {rows.map((r) => (
        <div key={r.label} className="mp-bar-row" role="listitem" title={`${r.label}: ${r.text || r.value}`}>
          <span className="mp-bar-label">{r.label}</span>
          <span className="mp-track"><span className="mp-fill" style={{ width: `${(r.value / max) * 100}%` }} /></span>
          <span className="mp-bar-value num">{r.text || r.value}</span>
        </div>
      ))}
    </div>
  );
}

// Vue d'ensemble de la console (quand aucun ticket n'est ouvert).
function Overview({ stats, error }) {
  if (error) return <div className="case-inner"><div className="alert" role="alert">{error}</div></div>;
  if (!stats) {
    return <div className="case-inner"><div className="stack"><span className="skeleton" style={{ height: 28, width: "40%" }} /><span className="skeleton" /></div></div>;
  }
  const categories = Object.entries(stats.by_category).map(([key, n]) => ({ label: CATEGORY[key] || key, value: n }));
  const order = ["trained", "llm", "template"];
  const feedback = [...(stats.feedback || [])].sort((a, b) => order.indexOf(a.source) - order.indexOf(b.source));
  return (
    <div className="case-inner overview">
      <div>
        <h2>Overview</h2>
        <p className="sub">All tickets in the database. Select a ticket on the left to open it.</p>
      </div>
      <div className="kpis">
        <div className="kpi"><span className="kpi-value num">{stats.open}</span><span className="small-text">Open tickets</span></div>
        <div className="kpi"><span className="kpi-value num">{stats.waiting}</span><span className="small-text">Waiting for an advisor</span></div>
        <div className="kpi">
          <span className="kpi-value num">{stats.refunds_pending}</span>
          <span className="small-text">Refunds to review{stats.refunds_pending ? `, ${money(stats.pending_amount)}` : ""}</span>
        </div>
        <div className="kpi">
          <span className="kpi-value num">{stats.first_reply_minutes === null ? "-" : `${stats.first_reply_minutes} min`}</span>
          <span className="small-text">Average first advisor reply</span>
        </div>
      </div>
      <div className="overview-grid">
        <section className="block" aria-labelledby="ov-categories">
          <h3 id="ov-categories">Tickets by category</h3>
          {categories.length ? <BarList rows={categories} /> : <p className="small-text">No tickets yet.</p>}
          <p className="small-text">
            {stats.total} ticket{stats.total === 1 ? "" : "s"}: {stats.escalated} transferred to an advisor
            ({percent(stats.total ? stats.escalated / stats.total : null)}), {stats.done} resolved or closed.
          </p>
        </section>
        <section className="block" aria-labelledby="ov-refunds">
          <h3 id="ov-refunds">Simulated refunds</h3>
          <dl className="facts">
            <div><dt>Approved</dt><dd className="num">{stats.refunds_approved} ({money(stats.approved_amount)})</dd></div>
            <div><dt>Declined</dt><dd className="num">{stats.refunds_rejected}</dd></div>
            <div><dt>To review</dt><dd className="num">{stats.refunds_pending}</dd></div>
          </dl>
          <p className="small-text">No real payment is made. Every decision is taken by an advisor.</p>
        </section>
        <section className="block" aria-labelledby="ov-feedback">
          <h3 id="ov-feedback">Customer feedback on bot replies</h3>
          {stats.feedback === null && <p className="small-text">Feedback is not set up yet: run python scripts\init_support_db.py.</p>}
          {stats.feedback && feedback.length === 0 && <p className="small-text">No feedback yet. Customers can rate each reply in the chat.</p>}
          {feedback.length > 0 && (
            <BarList rows={feedback.map((f) => ({ label: WRITER[f.source] || f.source, value: f.rate || 0, text: percent(f.rate) }))} />
          )}
          {feedback.length > 0 && (
            <p className="small-text">
              Share of replies rated helpful, by who wrote the reply
              ({feedback.map((f) => `${WRITER[f.source] || f.source}: ${f.up} of ${f.total}`).join(", ")}).
            </p>
          )}
        </section>
      </div>
    </div>
  );
}

function AdvisorSignIn({ onSignedIn }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [shakeKey, setShakeKey] = useState(0);
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const data = await api("/auth/advisor-login", { method: "POST", body: { code } });
      onSignedIn(data.access_token);
    } catch (err) {
      if (err.status === 401) setError("This access code is not valid.");
      else if (err.status === 503) setError("Advisor access is not set up on the server yet.");
      else setError(friendlyError(err));
      setShakeKey((k) => k + 1);
      setBusy(false);
    }
  }

  return (
    <main className="auth-main" style={{ minHeight: "100vh" }}>
      <div className="auth-card">
        <div className="brand"><span className="logo">SC</span> Support Center</div>
        <div>
          <h2>Advisor console</h2>
          <p className="intro">Enter the access code of the support team.</p>
        </div>
        <form key={shakeKey} className={shakeKey ? "shake" : ""} onSubmit={submit}>
          {error && <div className="alert" role="alert">{error}</div>}
          <div className="field">
            <label htmlFor="access-code">Access code</label>
            <input id="access-code" type="password" value={code} onChange={(e) => setCode(e.target.value)}
              autoComplete="off" autoFocus />
          </div>
          <button type="submit" disabled={busy || !code}>
            {busy ? <><span className="spinner" /> Checking...</> : <>Open the console <ArrowIcon className="btn-icon" /></>}
          </button>
        </form>
        <div className="auth-alt spread">
          <span>Not on the support team?</span>
          <a href="/">Customer sign-in</a>
        </div>
      </div>
    </main>
  );
}

function OrderBlock({ order }) {
  const [statusText, tone] = label(ORDER_STATUS, order.status);
  const step = orderStep(order.status);
  const payments = [...new Set(order.payments.map((p) => PAYMENT[p.type] || "Other"))].join(", ") || "-";
  let delay = "-";
  if (order.is_late) delay = `${order.days_late} day${order.days_late > 1 ? "s" : ""} late`;
  else if (order.is_late === false) delay = "On time";
  return (
    <section className="block" style={{ "--i": 1 }} aria-label="Order">
      <div className="spread">
        <h3 className="num">Order {orderRef(order.order_id)}</h3>
        <span className={`pill ${tone}`}>{statusText}</span>
      </div>
      {step !== null && (
        <DeliveryTrack
          step={step}
          animate
          delay={0.3}
          dates={[order.purchased_at, order.approved_at, order.handed_to_carrier_at, order.delivered_at].map(shortDate)}
        />
      )}
      <dl className="facts">
        <div><dt>Expected delivery</dt><dd>{niceDate(order.estimated_delivery)}</dd></div>
        <div><dt>Delivered</dt><dd>{order.delivered_at ? niceDate(order.delivered_at) : "Not yet"}</dd></div>
        <div><dt>Delay</dt><dd className={order.is_late ? "late" : ""}>{delay}</dd></div>
        <div><dt>Items</dt><dd>{order.items.length} item{order.items.length > 1 ? "s" : ""}, {money(order.items_total)}</dd></div>
        <div><dt>Shipping</dt><dd>{money(order.freight_total)}</dd></div>
        <div><dt>Paid</dt><dd>{money(order.amount_paid)}</dd></div>
        <div><dt>Payment</dt><dd>{payments}</dd></div>
      </dl>
    </section>
  );
}

function Console({ token, onSignOut }) {
  const [filter, setFilter] = useState("");
  const [transferredOnly, setTransferredOnly] = useState(false);
  const [all, setAll] = useState(null); // tous les tickets : filtres et compteurs sont calcules ici
  const [fresh, setFresh] = useState(() => new Set());
  const [listError, setListError] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [ticket, setTicket] = useState(null);
  const [reply, setReply] = useState("");
  const [statusChoice, setStatusChoice] = useState("");
  const [refundConfirm, setRefundConfirm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const [stats, setStats] = useState(null);
  const [statsError, setStatsError] = useState("");
  const [suggestion, setSuggestion] = useState(null);
  const selectedRef = useRef(null);
  const caseRef = useRef(null);
  const known = useRef(null); // ticket_id -> { updated_at, status, refund_status } deja vus
  const { toasts, push, dismiss } = useToasts();

  const call = useCallback(
    async (path, options = {}) => {
      try {
        return await api(path, { ...options, token });
      } catch (err) {
        if (err.status === 401 || err.status === 403) onSignOut(); // session expiree
        throw err;
      }
    },
    [token, onSignOut],
  );

  // Repere les tickets nouveaux ou mis a jour depuis le dernier chargement (sans rien changer a l'API).
  // Alerte quand un ticket attend un conseiller ou quand une demande de remboursement arrive.
  const noteChanges = useCallback(
    (tickets) => {
      const before = known.current;
      if (before) {
        const changed = tickets.filter((t) => !before.has(t.ticket_id) || before.get(t.ticket_id).updated_at !== t.updated_at);
        if (changed.length) {
          setFresh(new Set(changed.map((t) => t.ticket_id)));
          setTimeout(() => setFresh(new Set()), 2600);
        }
        changed.forEach((t) => {
          const old = before.get(t.ticket_id) || {};
          if (t.status === "waiting_advisor" && old.status !== "waiting_advisor") {
            push(`Ticket #${t.ticket_id} is waiting for an advisor.`, "warning");
          }
          if (t.refund_status === "requested" && old.refund_status !== "requested") {
            push(`New refund request on ticket #${t.ticket_id}.`, "warning");
          }
        });
      }
      known.current = new Map(tickets.map((t) => [t.ticket_id, t]));
    },
    [push],
  );

  // Toujours la liste complete : les onglets et le filtre sont appliques dans le navigateur,
  // donc les compteurs et les alertes restent justes quel que soit l'onglet ouvert.
  const loadList = useCallback(async () => {
    try {
      const data = await call("/advisor/tickets");
      setAll(data.tickets);
      setListError("");
      noteChanges(data.tickets);
    } catch (err) {
      setListError(friendlyError(err));
    }
  }, [call, noteChanges]);

  const loadStats = useCallback(async () => {
    try {
      setStats(await call("/advisor/stats"));
      setStatsError("");
    } catch (err) {
      setStatsError(friendlyError(err));
    }
  }, [call]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  // La vue d'ensemble se met a jour quand on revient a la liste.
  useEffect(() => {
    if (!selectedId) loadStats();
  }, [selectedId, loadStats]);

  // Toutes les 5 s : nouveaux tickets et nouveaux messages du client.
  useEffect(() => {
    const timer = setInterval(async () => {
      loadList();
      const id = selectedRef.current;
      if (!id) {
        loadStats();
        return;
      }
      try {
        const data = await call(`/advisor/tickets/${id}`);
        if (selectedRef.current === data.ticket_id) setTicket(data);
      } catch {
        /* nouvel essai au prochain tour */
      }
    }, 5000);
    return () => clearInterval(timer);
  }, [loadList, loadStats, call]);

  // Les "2 min ago" se mettent a jour toutes les 30 s.
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);

  async function select(id) {
    selectedRef.current = id;
    setSelectedId(id);
    setTicket(null);
    setReply("");
    setError("");
    setRefundConfirm(null);
    setSuggestion(null);
    if (caseRef.current) caseRef.current.scrollTop = 0;
    try {
      const data = await call(`/advisor/tickets/${id}`);
      if (selectedRef.current !== id) return;
      setTicket(data);
      setStatusChoice(data.status);
      if (OPEN_STATUSES.includes(data.status)) loadSuggestion(id);
    } catch (err) {
      setError(friendlyError(err));
    }
  }

  // Aide IA : chargee a part, la console reste utilisable si elle echoue.
  async function loadSuggestion(id) {
    try {
      const data = await call(`/advisor/tickets/${id}/suggestion`);
      if (selectedRef.current === id) setSuggestion(data);
    } catch {
      /* pas d'aide IA pour ce ticket */
    }
  }

  function closeCase() {
    selectedRef.current = null;
    setSelectedId(null);
    setTicket(null);
  }

  async function act(path, body, success) {
    setBusy(true);
    try {
      const data = await call(`/advisor/tickets/${ticket.ticket_id}/${path}`, { method: "POST", body });
      setTicket(data);
      setStatusChoice(data.status);
      push(success(data), "success");
      loadList();
      return true;
    } catch (err) {
      push(friendlyError(err), "error");
      return false;
    } finally {
      setBusy(false);
      setRefundConfirm(null);
    }
  }

  async function sendReply(event) {
    event.preventDefault();
    const ok = await act("reply", { message: reply.trim() }, () => "Reply sent. The customer sees it in the chat.");
    if (ok) setReply("");
  }

  function updateStatus() {
    act("status", { status: statusChoice }, (d) => `Status changed to "${label(TICKET_STATUS, d.status)[0]}".`);
  }

  function decideRefund(approve) {
    act("refund", { approve }, () => (approve ? "Refund approved (simulation)." : "Refund declined."));
  }

  const t = ticket;
  const [statusText, tone] = t ? label(TICKET_STATUS, t.status) : ["", ""];
  const counts = all ? countTickets(all) : null;
  const waiting = counts ? counts.waiting_advisor || 0 : null;
  const list = all
    ? all.filter((item) => matchesTab(item, filter) && (!transferredOnly || item.escalated))
    : null;

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <span className="logo">SC</span> Support Center <span className="where">Advisor console</span>
        </div>
        <div className="row">
          <a className="link-button" href="/model">Our model</a>
          {waiting > 0 && <span key={waiting} className="pill wait" style={{ animation: "pop 0.35s var(--ease-spring)" }}>{waiting} waiting</span>}
          <button className="ghost small" onClick={onSignOut} aria-label="Sign out"><LogoutIcon className="btn-icon" /> <span className="label-text">Sign out</span></button>
        </div>
      </header>

      <div className={`console${selectedId ? " has-case" : ""}`}>
        <aside className="inbox" aria-label="Tickets">
          <div className="inbox-head">
            <div className="tabs" role="group" aria-label="Filter by status">
              {TABS.map(([value, name]) => (
                <button key={name} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>
                  {name}
                  {counts && counts[value] ? <span className="tab-count">{counts[value]}</span> : null}
                </button>
              ))}
            </div>
            <div className="spread small-text">
              <label className="switch">
                <input type="checkbox" checked={transferredOnly} onChange={(e) => setTransferredOnly(e.target.checked)} />
                Transferred by the assistant only
              </label>
              {list && <span className="num">{list.length} ticket{list.length === 1 ? "" : "s"}</span>}
            </div>
          </div>

          <div className="inbox-list">
            {listError && <div className="alert" role="alert" style={{ margin: 16 }}>{listError}</div>}
            {!list && !listError && (
              <div className="stack" style={{ padding: 16 }}>
                <span className="skeleton" /><span className="skeleton" style={{ width: "70%" }} />
                <span className="skeleton" /><span className="skeleton" style={{ width: "50%" }} />
              </div>
            )}
            {list && list.length === 0 && (
              <div className="empty"><b>No tickets here</b>Choose another filter to see more tickets.</div>
            )}
            {list && list.map((item, i) => {
              const [itemStatus, itemTone] = label(TICKET_STATUS, item.status);
              const active = item.ticket_id === selectedId;
              const isWaiting = item.status === "waiting_advisor";
              const isFresh = fresh.has(item.ticket_id);
              return (
                <button
                  key={item.ticket_id}
                  type="button"
                  className={`ticket${active ? " active" : ""}${isWaiting ? " waiting" : ""}${isFresh ? " fresh" : ""}`}
                  style={{ "--i": Math.min(i, 12) }}
                  aria-current={active ? "true" : undefined}
                  onClick={() => select(item.ticket_id)}
                >
                  <span className="line1">
                    <span className="num">
                      {isFresh && <span className="new-dot" aria-label="Updated" />}
                      #{item.ticket_id} {CATEGORY[item.category] || "Support ticket"}
                    </span>
                    <time title={niceDateTime(item.updated_at)}>{relativeTime(item.updated_at, now)}</time>
                  </span>
                  <span className="line2">{humanize(lastLine(item.last_message)) || "No message yet"}</span>
                  <span className="line3">
                    <span className={`pill ${itemTone}`}>{itemStatus}</span>
                    {item.priority === "high" && <span className="pill high">High priority</span>}
                    {item.refund_status === "requested" && <span className="pill wait">Refund to review</span>}
                  </span>
                </button>
              );
            })}
          </div>
        </aside>

        <main className="case" ref={caseRef}>
          {!selectedId && <Overview stats={stats} error={statsError} />}

          {selectedId && (
            <div className="case-inner" key={selectedId}>
              <button className="ghost small back" onClick={closeCase}>Back to tickets</button>

              {!t && !error && (
                <div className="stack"><span className="skeleton" style={{ height: 28, width: "50%" }} /><span className="skeleton" /></div>
              )}
              {!t && error && <div className="alert" role="alert">{error}</div>}

              {t && (
                <>
                  <div className="case-head">
                    <div>
                      <h2 className="num">Ticket #{t.ticket_id}: {CATEGORY[t.category] || "Support ticket"}</h2>
                      <p className="sub">
                        {customerRef(t.customer_unique_id)} - opened {relativeTime(t.created_at, now)}
                        {t.escalation_reason ? ` - transferred: ${humanize(t.escalation_reason)}` : ""}
                      </p>
                    </div>
                    <div className="row">
                      {t.priority === "high" && <span className="pill high">High priority</span>}
                      {t.refund_status === "approved_simulated" && <span className="pill ok">{REFUND.approved_simulated}</span>}
                      {t.refund_status === "rejected" && <span className="pill bad">{REFUND.rejected}</span>}
                      <span key={t.status} className={`pill ${tone}`} style={{ animation: "pop 0.35s var(--ease-spring)" }}>{statusText}</span>
                    </div>
                  </div>

                  {t.refund_status === "requested" && (
                    <section className="block refund" style={{ "--i": 0 }} aria-label="Refund request">
                      <div className="spread">
                        <h3>Refund request</h3>
                        <span className="pill wait">Simulation</span>
                      </div>
                      <p>
                        The customer asks for a refund of <b className="num">{money(t.refund_amount)}</b>.
                        No real payment is made: your decision is recorded on the ticket.
                      </p>
                      <div className="row">
                        <button onClick={() => setRefundConfirm("approve")} disabled={busy}>Approve refund</button>
                        <button className="danger" onClick={() => setRefundConfirm("reject")} disabled={busy}>Decline refund</button>
                      </div>
                    </section>
                  )}

                  {t.order && <OrderBlock order={t.order} />}

                  <section className="block" style={{ "--i": 2 }} aria-label="History">
                    <h3>History</h3>
                    <ol className="timeline">
                      {t.events.map((e, i) => (
                        <li key={i} className={`event ${e.author} ${e.event_type}`}>
                          <div className="who">
                            {AUTHOR[e.author] || "System"}
                            <time title={niceDateTime(e.created_at)}>{relativeTime(e.created_at, now)}</time>
                          </div>
                          <div className="what">
                            {e.event_type === "conversation" && (
                              <span className="small-text" style={{ display: "block" }}>Chat before the transfer</span>
                            )}
                            {humanize(e.message)}
                          </div>
                        </li>
                      ))}
                    </ol>
                  </section>

                  {OPEN_STATUSES.includes(t.status) && (
                    <AssistBlock suggestion={suggestion} onUse={(draft) => setReply(draft)} />
                  )}

                  <section className="block reply" style={{ "--i": 4 }} aria-label="Respond">
                    <h3>Respond</h3>
                    {OPEN_STATUSES.includes(t.status) ? (
                      <form className="stack" onSubmit={sendReply}>
                        <textarea
                          value={reply}
                          onChange={(e) => setReply(e.target.value)}
                          placeholder="Write your reply to the customer..."
                          aria-label="Reply to the customer"
                          maxLength={2000}
                        />
                        <div className="actions">
                          <span className="small-text">The customer sees your reply in the chat.</span>
                          <button type="submit" disabled={busy || !reply.trim()}>
                            {busy ? <span className="spinner" /> : <SendIcon className="btn-icon" />} Send reply
                          </button>
                        </div>
                      </form>
                    ) : (
                      <p className="small-text">This ticket is {statusText.toLowerCase()}. Reopen it to reply to the customer.</p>
                    )}
                    <div className="actions" style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
                      <div className="row">
                        <label htmlFor="ticket-status">Status</label>
                        <select id="ticket-status" value={statusChoice} onChange={(e) => setStatusChoice(e.target.value)}>
                          {STATUS_OPTIONS.map((s) => (
                            <option key={s} value={s}>{TICKET_STATUS[s][0]}</option>
                          ))}
                        </select>
                        <button className="ghost" disabled={busy || statusChoice === t.status} onClick={updateStatus}>
                          Change status
                        </button>
                      </div>
                      <span className="small-text">Resolved or closed: the assistant takes the chat back.</span>
                    </div>
                  </section>
                </>
              )}
            </div>
          )}
        </main>
      </div>

      {t && refundConfirm && (
        <ConfirmDialog
          title={refundConfirm === "approve" ? "Approve this refund?" : "Decline this refund?"}
          confirmLabel={refundConfirm === "approve" ? "Yes, approve" : "Yes, decline"}
          tone={refundConfirm === "approve" ? "primary" : "danger"}
          busy={busy}
          onConfirm={() => decideRefund(refundConfirm === "approve")}
          onCancel={() => setRefundConfirm(null)}
        >
          {refundConfirm === "approve"
            ? <>The customer will see in the chat and in My account that a refund of <b>{money(t.refund_amount)}</b> is approved. This is a simulation: no real payment is made.</>
            : <>The customer will see in the chat and in My account that the refund is declined. You can still reply to explain why.</>}
        </ConfirmDialog>
      )}

      <ToastStack toasts={toasts} onDismiss={dismiss} />
    </>
  );
}

export default function AdvisorPage() {
  const [token, setToken] = useState(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setToken(session.get("advisor_token"));
    setReady(true);
  }, []);

  const signOut = useCallback(() => {
    session.remove("advisor_token");
    setToken(null);
  }, []);

  if (!ready) return null;
  if (!token) {
    return (
      <AdvisorSignIn
        onSignedIn={(value) => {
          session.set("advisor_token", value);
          setToken(value);
        }}
      />
    );
  }
  return <Console token={token} onSignOut={signOut} />;
}

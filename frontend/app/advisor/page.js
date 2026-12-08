"use client";

// Console conseiller : liste des tickets (transferts en attente en premier), detail avec la commande
// et l'historique, reponse au client, changement de statut, decision sur un remboursement SIMULE.
import { useCallback, useEffect, useRef, useState } from "react";
import DeliveryTrack from "../../components/DeliveryTrack";
import { api, session } from "../../lib/api";
import {
  AUTHOR, CATEGORY, ORDER_STATUS, REFUND, TICKET_STATUS, customerRef, humanize, label, money, niceDate,
  niceDateTime, orderRef, orderStep, shortDate,
} from "../../lib/labels";

const TABS = [
  ["", "All"],
  ["waiting_advisor", "Waiting"],
  ["in_progress", "In progress"],
  ["open", "Open"],
  ["resolved", "Resolved"],
  ["closed", "Closed"],
];
const STATUS_OPTIONS = ["open", "waiting_advisor", "in_progress", "resolved", "closed"];
const OPEN_STATUSES = ["open", "waiting_advisor", "in_progress"];
const PAYMENT = { credit_card: "Credit card", debit_card: "Debit card", boleto: "Boleto", voucher: "Voucher" };

function friendlyError(err) {
  if (err.status === 0 || err.status === 503) return "The service is not available right now. Try again in a minute.";
  if (err.status === 409) return "This refund was already decided.";
  if (err.status === 422) return "Check what you entered and try again.";
  return "The action failed. Try again.";
}

function AdvisorSignIn({ onSignedIn }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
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
        <form onSubmit={submit}>
          {error && <div className="alert" role="alert">{error}</div>}
          <div className="field">
            <label htmlFor="access-code">Access code</label>
            <input id="access-code" type="password" value={code} onChange={(e) => setCode(e.target.value)}
              autoComplete="off" autoFocus />
          </div>
          <button type="submit" disabled={busy || !code}>{busy ? "Checking..." : "Open the console"}</button>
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
    <section className="block" aria-label="Order">
      <div className="spread">
        <h3 className="num">Order {orderRef(order.order_id)}</h3>
        <span className={`pill ${tone}`}>{statusText}</span>
      </div>
      {step !== null && (
        <DeliveryTrack
          step={step}
          dates={[order.purchased_at, order.approved_at, order.handed_to_carrier_at, order.delivered_at].map(shortDate)}
        />
      )}
      <dl className="facts">
        <div><dt>Expected delivery</dt><dd>{niceDate(order.estimated_delivery)}</dd></div>
        <div><dt>Delivered</dt><dd>{order.delivered_at ? niceDate(order.delivered_at) : "Not yet"}</dd></div>
        <div><dt>Delay</dt><dd className={order.is_late ? "late" : ""}>{delay}</dd></div>
        <div><dt>Items</dt><dd>{order.items.length} - {money(order.items_total)}</dd></div>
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
  const [list, setList] = useState(null);
  const [listError, setListError] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [ticket, setTicket] = useState(null);
  const [reply, setReply] = useState("");
  const [statusChoice, setStatusChoice] = useState("");
  const [refundConfirm, setRefundConfirm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const selectedRef = useRef(null);
  const caseRef = useRef(null);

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

  const loadList = useCallback(async () => {
    const query = new URLSearchParams();
    if (filter) query.set("status", filter);
    if (transferredOnly) query.set("escalated", "true");
    const suffix = query.toString() ? `?${query}` : "";
    try {
      const data = await call(`/advisor/tickets${suffix}`);
      setList(data.tickets);
      setListError("");
    } catch (err) {
      setListError(friendlyError(err));
    }
  }, [call, filter, transferredOnly]);

  useEffect(() => {
    setList(null);
    loadList();
  }, [loadList]);

  // Toutes les 5 s : nouveaux tickets et nouveaux messages du client.
  useEffect(() => {
    const timer = setInterval(async () => {
      loadList();
      const id = selectedRef.current;
      if (!id) return;
      try {
        const data = await call(`/advisor/tickets/${id}`);
        if (selectedRef.current === data.ticket_id) setTicket(data);
      } catch {
        /* nouvel essai au prochain tour */
      }
    }, 5000);
    return () => clearInterval(timer);
  }, [loadList, call]);

  async function select(id) {
    selectedRef.current = id;
    setSelectedId(id);
    setTicket(null);
    setReply("");
    setNotice("");
    setError("");
    setRefundConfirm(null);
    if (caseRef.current) caseRef.current.scrollTop = 0;
    try {
      const data = await call(`/advisor/tickets/${id}`);
      if (selectedRef.current !== id) return;
      setTicket(data);
      setStatusChoice(data.status);
    } catch (err) {
      setError(friendlyError(err));
    }
  }

  function closeCase() {
    selectedRef.current = null;
    setSelectedId(null);
    setTicket(null);
  }

  async function act(path, body, success) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const data = await call(`/advisor/tickets/${ticket.ticket_id}/${path}`, { method: "POST", body });
      setTicket(data);
      setStatusChoice(data.status);
      setNotice(success(data));
      loadList();
      return true;
    } catch (err) {
      setError(friendlyError(err));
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

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <span className="logo">SC</span> Support Center <span className="where">Advisor console</span>
        </div>
        <button className="ghost small" onClick={onSignOut}>Sign out</button>
      </header>

      <div className={`console${selectedId ? " has-case" : ""}`}>
        <aside className="inbox" aria-label="Tickets">
          <div className="inbox-head">
            <div className="tabs" role="group" aria-label="Filter by status">
              {TABS.map(([value, name]) => (
                <button key={name} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>
                  {name}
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
            {list && list.map((item) => {
              const [itemStatus, itemTone] = label(TICKET_STATUS, item.status);
              const active = item.ticket_id === selectedId;
              const waiting = item.status === "waiting_advisor";
              return (
                <button
                  key={item.ticket_id}
                  type="button"
                  className={`ticket${active ? " active" : ""}${waiting ? " waiting" : ""}`}
                  aria-current={active ? "true" : undefined}
                  onClick={() => select(item.ticket_id)}
                >
                  <span className="line1">
                    <span className="num">#{item.ticket_id} {CATEGORY[item.category] || "Support ticket"}</span>
                    <time>{niceDateTime(item.updated_at)}</time>
                  </span>
                  <span className="line2">{humanize(item.last_message) || "No message yet"}</span>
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
          {!selectedId && (
            <div className="empty" style={{ marginTop: 64 }}>
              <b>Select a ticket</b>Tickets waiting for an advisor are at the top of the list.
            </div>
          )}

          {selectedId && (
            <div className="case-inner">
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
                        {customerRef(t.customer_unique_id)} - opened {niceDateTime(t.created_at)}
                        {t.escalation_reason ? ` - transferred: ${humanize(t.escalation_reason)}` : ""}
                      </p>
                    </div>
                    <div className="row">
                      {t.priority === "high" && <span className="pill high">High priority</span>}
                      {t.refund_status === "approved_simulated" && <span className="pill ok">{REFUND.approved_simulated}</span>}
                      {t.refund_status === "rejected" && <span className="pill bad">{REFUND.rejected}</span>}
                      <span className={`pill ${tone}`}>{statusText}</span>
                    </div>
                  </div>

                  {notice && <div className="alert success" role="status">{notice}</div>}
                  {error && <div className="alert" role="alert">{error}</div>}

                  {t.refund_status === "requested" && (
                    <section className="block refund" aria-label="Refund request">
                      <div className="spread">
                        <h3>Refund request</h3>
                        <span className="pill wait">Simulation</span>
                      </div>
                      <p>
                        The customer asks for a refund of <b className="num">{money(t.refund_amount)}</b>.
                        No real payment is made: your decision is recorded on the ticket.
                      </p>
                      {refundConfirm ? (
                        <div className="row">
                          <span>
                            {refundConfirm === "approve"
                              ? `Approve the refund of ${money(t.refund_amount)}?`
                              : "Decline this refund?"}
                          </span>
                          <button
                            className={refundConfirm === "approve" ? "" : "danger"}
                            disabled={busy}
                            onClick={() => decideRefund(refundConfirm === "approve")}
                          >
                            {refundConfirm === "approve" ? "Yes, approve" : "Yes, decline"}
                          </button>
                          <button className="ghost" disabled={busy} onClick={() => setRefundConfirm(null)}>Cancel</button>
                        </div>
                      ) : (
                        <div className="row">
                          <button onClick={() => setRefundConfirm("approve")}>Approve refund</button>
                          <button className="danger" onClick={() => setRefundConfirm("reject")}>Decline refund</button>
                        </div>
                      )}
                    </section>
                  )}

                  {t.order && <OrderBlock order={t.order} />}

                  <section className="block" aria-label="History">
                    <h3>History</h3>
                    <ol className="timeline">
                      {t.events.map((e, i) => (
                        <li key={i} className={`event ${e.author} ${e.event_type}`}>
                          <div className="who">
                            {AUTHOR[e.author] || "System"}
                            <time>{niceDateTime(e.created_at)}</time>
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

                  <section className="block reply" aria-label="Respond">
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
                          <button type="submit" disabled={busy || !reply.trim()}>Send reply</button>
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

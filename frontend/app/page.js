"use client";

// Page de connexion du client. Les raccourcis de demo n'apparaissent qu'avec ?demo=1.
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import DeliveryTrack from "../components/DeliveryTrack";
import { ArrowIcon } from "../components/Icons";
import { api, session } from "../lib/api";

const DEMO_CUSTOMERS = [
  { id: "00172711b30d52eea8b313a7f2cced02", label: "Customer with 2 orders" },
  { id: "205d5aa158338f2b733a07326aae8c87", label: "Customer with an order on its way" },
];

function friendlyError(err) {
  if (err.status === 401) return "No account matches this customer ID. Check it and try again.";
  if (err.status === 422) return "A customer ID has 32 characters: digits and the letters a to f.";
  return "The service is not available right now. Try again in a minute.";
}

export default function LoginPage() {
  const router = useRouter();
  const [customerId, setCustomerId] = useState("");
  const [error, setError] = useState("");
  const [shakeKey, setShakeKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("demo") === "1") session.set("demo", "1");
    if (params.get("demo") === "0") session.remove("demo");
    setDemo(session.get("demo") === "1");
    if (session.get("customer_token")) router.replace("/chat");
  }, [router]);

  async function signIn(id) {
    setError("");
    setBusy(true);
    try {
      const data = await api("/auth/demo-login", {
        method: "POST",
        body: { customer_unique_id: id.trim().toLowerCase() },
      });
      session.set("customer_token", data.access_token);
      session.set("customer_id", data.customer_unique_id);
      router.push("/chat");
    } catch (err) {
      setError(friendlyError(err));
      setShakeKey((k) => k + 1);
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <section className="auth-hero">
        <span className="aurora one" />
        <span className="aurora two" />
        <span className="aurora three" />
        <div className="brand"><span className="logo">SC</span> Support Center</div>

        <div>
          <h1>Help with your orders, from tracking to refunds.</h1>
          <p className="lead">
            Ask our assistant about a delivery, a damaged or wrong item, or a refund.
            When it needs a person, a support advisor takes over the same conversation.
          </p>
          <div className="preview" aria-hidden="true">
            <div className="q">Where is my order?</div>
            <div className="stage">
              <div className="typing"><span /><span /><span /></div>
              <div className="a">
                <p>Your order is on its way.</p>
                <DeliveryTrack step={2} animate delay={2.6} />
                <small>Expected delivery: 13 Aug</small>
              </div>
            </div>
          </div>
        </div>

        <footer>Academic project, EMSI 2026. Order data from the public Olist dataset.</footer>
      </section>

      <main className="auth-main">
        <div className="auth-card">
          <div>
            <h2>Sign in</h2>
            <p className="intro">Use your customer ID to see your orders and chat with us.</p>
          </div>

          <form key={shakeKey} className={shakeKey ? "shake" : ""} onSubmit={(e) => { e.preventDefault(); signIn(customerId); }}>
            {error && <div className="alert" role="alert">{error}</div>}
            <div className="field">
              <label htmlFor="customer-id">Customer ID</label>
              <input
                id="customer-id"
                value={customerId}
                onChange={(e) => setCustomerId(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                autoFocus
              />
            </div>
            <button type="submit" disabled={busy || !customerId.trim()}>
              {busy ? <><span className="spinner" /> Signing in...</> : <>Sign in <ArrowIcon className="btn-icon" /></>}
            </button>
          </form>

          {demo && (
            <div className="demo">
              <span className="small-text">Demo mode: sign in as a sample customer</span>
              {DEMO_CUSTOMERS.map((c) => (
                <button key={c.id} type="button" className="ghost small" disabled={busy} onClick={() => signIn(c.id)}>
                  {c.label}
                </button>
              ))}
            </div>
          )}

          <div className="auth-alt spread">
            <span>Support team?</span>
            <a href="/advisor">Advisor console</a>
          </div>
        </div>
      </main>
    </div>
  );
}

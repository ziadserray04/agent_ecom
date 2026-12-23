"use client";

// Page "Our model" : le modele d'intentions entraine par l'equipe, visible et testable.
// - un testeur : on tape une phrase, on voit les probabilites des 5 intentions et qui repondrait ;
// - comment le modele travaille avec les regles et le LLM pre-entraine (approche hybride) ;
// - ses resultats sur la partie test (exactitude, F1, matrice de confusion, vitesse).
// - la partie 2 (redacteur), la comparaison avec Qwen et l'avis des clients.
// Aucune donnee client ici, et aucun appel au LLM : tout vient de /model/info, /model/predict et /model/feedback.
import { useEffect, useState } from "react";
import { api } from "../../lib/api";

const INTENTS = {
  order_tracking: "Order tracking",
  complaint: "Complaint",
  ticket_status: "Ticket follow-up",
  human_handoff: "Human advisor",
  other: "Other",
};
const DECISIONS = {
  rules: { name: "Rules", tone: "rules" },
  model: { name: "Our trained model", tone: "model" },
  llm: { name: "LLM (Qwen)", tone: "llm" },
};
const EXAMPLES = [
  "thank you so much for the quick help",
  "this is ridiculous, three weeks and still nothing at my door",
  "can I speak with somebody from your team please",
  "where is the stuff I paid for",
  "any news about the claim I opened last week",
];

function niceDay(iso) {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime())
    ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
    : "-";
}

function decimals(value, digits) {
  return value === null || value === undefined ? "-" : Number(value).toFixed(digits);
}

function percent(value, digits = 0) {
  return value === null || value === undefined ? "-" : `${(value * 100).toFixed(digits)}%`;
}

function ProbabilityBars({ probabilities, threshold, predicted }) {
  return (
    <div className="mp-bars" role="list">
      {probabilities.map((p) => (
        <div key={p.intent} className="mp-bar-row" role="listitem"
          title={`${INTENTS[p.intent] || p.intent}: ${percent(p.probability, 1)}`}>
          <span className="mp-bar-label">{INTENTS[p.intent] || p.intent}</span>
          <span className="mp-track">
            <span className={`mp-fill${p.intent === predicted ? " top" : ""}`}
              style={{ width: `${Math.max(p.probability * 100, 0.5)}%` }} />
            {threshold ? <span className="mp-threshold" style={{ left: `${threshold * 100}%` }} aria-hidden="true" /> : null}
          </span>
          <span className="mp-bar-value num">{percent(p.probability)}</span>
        </div>
      ))}
    </div>
  );
}

function CountBars({ counts }) {
  const max = Math.max(...Object.values(counts), 1);
  return (
    <div className="mp-bars" role="list">
      {Object.entries(counts).map(([intent, n]) => (
        <div key={intent} className="mp-bar-row" role="listitem" title={`${INTENTS[intent] || intent}: ${n} tweets`}>
          <span className="mp-bar-label">{INTENTS[intent] || intent}</span>
          <span className="mp-track"><span className="mp-fill" style={{ width: `${(n / max) * 100}%` }} /></span>
          <span className="mp-bar-value num">{n}</span>
        </div>
      ))}
    </div>
  );
}

function ConfusionMatrix({ classes, values }) {
  return (
    <div className="mp-matrix-wrap">
      <table className="mp-matrix">
        <caption className="small-text">Rows: correct intent. Columns: what our model predicted. Darker = more tweets.</caption>
        <thead>
          <tr>
            <th scope="col"><span className="visually-hidden">Correct intent</span></th>
            {classes.map((c) => <th key={c} scope="col">{INTENTS[c] || c}</th>)}
          </tr>
        </thead>
        <tbody>
          {values.map((row, i) => {
            const total = row.reduce((a, b) => a + b, 0) || 1;
            return (
              <tr key={classes[i]}>
                <th scope="row">{INTENTS[classes[i]] || classes[i]}</th>
                {row.map((n, j) => {
                  const share = n / total;
                  const strength = n === 0 ? 0 : Math.round(12 + share * 78);
                  return (
                    <td key={classes[j]}
                      className={`num${i === j ? " diag" : ""}${strength > 60 ? " dark" : ""}`}
                      style={{ "--strength": `${strength}%` }}
                      title={`Correct: ${INTENTS[classes[i]]}, predicted: ${INTENTS[classes[j]]}: ${n} tweets (${percent(share)} of the row)`}>
                      {n}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const WRITER_ROWS = [
  ["notre_redacteur", "Our model (part 2)"],
  ["toujours_la_meme_phrase", "Always the most common sentence"],
  ["phrase_au_hasard", "A random advisor sentence"],
];

function WriterSection({ writer }) {
  const test = writer.test || {};
  const max = Math.max(...WRITER_ROWS.map(([key]) => (test[key] ? test[key].f1_mots : 0)), 0.01);
  return (
    <section className="mp-panel" aria-labelledby="writer-title">
      <h2 id="writer-title">Part 2: writing the reply</h2>
      <div className="mp-results">
        <div className="stack">
          <p className="small-text">
            Trained on {writer.pairs ? `${writer.pairs} ` : ""}pairs &quot;customer message, advisor reply&quot; from the tweets.
            It groups the advisor replies into {writer.types || "a few"} types (KMeans), then learns which type fits
            which message (logistic regression). The chosen sentence is followed by the facts from the database,
            so it cannot invent anything.
          </p>
          {test.notre_redacteur && (
            <>
              <h3>Words in common with the real advisor reply ({writer.test_pairs} test pairs)</h3>
              <div className="mp-bars" role="list">
                {WRITER_ROWS.filter(([key]) => test[key]).map(([key, name]) => (
                  <div key={key} className="mp-bar-row" role="listitem"
                    title={`${name}: word F1 ${decimals(test[key].f1_mots, 3)}, ROUGE-L ${decimals(test[key].rouge_l, 3)}`}>
                    <span className="mp-bar-label">{name}</span>
                    <span className="mp-track">
                      <span className={`mp-fill${key === "notre_redacteur" ? " top" : ""}`} style={{ width: `${(test[key].f1_mots / max) * 100}%` }} />
                    </span>
                    <span className="mp-bar-value num">{decimals(test[key].f1_mots, 2)}</span>
                  </div>
                ))}
              </div>
              <p className="small-text">Word F1 between 0 and 1: higher is closer to what a real advisor wrote.
                {writer.ms ? ` About ${decimals(writer.ms, 1)} ms per reply.` : ""}</p>
            </>
          )}
        </div>
        {writer.type_examples && writer.type_examples.length > 0 && (
          <div className="stack">
            <h3>Some response types learned</h3>
            <ul className="mp-types">
              {writer.type_examples.map((t) => <li key={t}>{t}</li>)}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}

const WRITERS = { trained: "Our trained model", llm: "Qwen (pre-trained)", template: "Template" };
const COMPARE_ROWS = [
  ["agent_ok", "Right agent chosen (Olist questions)", (v) => percent(v)],
  ["redige_par_le_moteur", "Reply written by the model", (v) => percent(v)],
  ["sans_invention", "Replies with no invented facts", (v) => percent(v)],
  ["secondes", "Average time per reply", (v) => `${decimals(v, 1)} s`],
  ["mots", "Average length", (v) => `${decimals(v, 0)} words`],
];

function ComparisonSection({ comparison }) {
  const m = comparison.measures || {};
  if (!m.trained || !m.qwen) return null;
  const examples = (comparison.examples || []).slice(0, 2);
  return (
    <section className="mp-panel" aria-labelledby="comparison-title">
      <h2 id="comparison-title">Our model and Qwen on the same questions</h2>
      <p className="small-text">
        {comparison.questions} questions (Olist scenarios and real tweets), same customers, same database.
        Run on {niceDay(String(comparison.date || "").replace(" ", "T"))} with scripts\comparer_modeles.py.
      </p>
      <table className="mp-table">
        <thead><tr><th scope="col">Measure</th><th scope="col">Our trained model</th><th scope="col">Qwen (pre-trained)</th></tr></thead>
        <tbody>
          {COMPARE_ROWS.map(([key, name, format]) => (
            <tr key={key}><th scope="row">{name}</th><td className="num">{format(m.trained[key])}</td><td className="num">{format(m.qwen[key])}</td></tr>
          ))}
        </tbody>
      </table>
      {examples.map((e) => (
        <div key={e.question} className="stack">
          <p className="small-text">Customer ({e.set}): <b>{e.question}</b></p>
          <div className="compare">
            <div className="compare-col">
              <div className="spread"><b>Our trained model</b><span className="small-text num">{decimals(e.seconds_trained, 1)} s</span></div>
              <p>{e.trained}</p>
            </div>
            <div className="compare-col">
              <div className="spread"><b>Qwen (pre-trained)</b><span className="small-text num">{decimals(e.seconds_qwen, 1)} s</span></div>
              <p>{e.qwen}</p>
            </div>
          </div>
        </div>
      ))}
    </section>
  );
}

function FeedbackSection({ feedback }) {
  if (!feedback) return null;
  const order = ["trained", "llm", "template"];
  const rows = [...(feedback.sources || [])].sort((a, b) => order.indexOf(a.source) - order.indexOf(b.source));
  return (
    <section className="mp-panel" aria-labelledby="feedback-title">
      <h2 id="feedback-title">What customers think</h2>
      {!feedback.available && (
        <p className="small-text">Feedback is not set up yet: run python scripts\init_support_db.py.</p>
      )}
      {feedback.available && rows.length === 0 && (
        <p className="small-text">No feedback yet. Customers can rate each bot reply in the chat (thumbs up or down).</p>
      )}
      {rows.length > 0 && (
        <>
          <div className="mp-bars" role="list">
            {rows.map((r) => (
              <div key={r.source} className="mp-bar-row" role="listitem"
                title={`${WRITERS[r.source] || r.source}: ${r.up} helpful, ${r.down} not helpful`}>
                <span className="mp-bar-label">{WRITERS[r.source] || r.source}</span>
                <span className="mp-track">
                  <span className={`mp-fill${r.source === "trained" ? " top" : ""}`} style={{ width: `${(r.rate || 0) * 100}%` }} />
                </span>
                <span className="mp-bar-value num">{percent(r.rate)}</span>
              </div>
            ))}
          </div>
          <p className="small-text">
            Share of replies rated helpful, by who wrote the reply
            ({rows.map((r) => `${WRITERS[r.source] || r.source}: ${r.total} vote${r.total > 1 ? "s" : ""}`).join(", ")}).
          </p>
        </>
      )}
    </section>
  );
}

export default function ModelPage() {
  const [info, setInfo] = useState(null);
  const [infoError, setInfoError] = useState("");
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    api("/model/info")
      .then(setInfo)
      .catch(() => setInfoError("The API is not reachable. Start the application, then reload this page."));
    api("/model/feedback").then(setFeedback).catch(() => setFeedback(null));
  }, []);

  async function analyze(message) {
    const value = (message ?? text).trim();
    if (!value || busy) return;
    setText(value);
    setBusy(true);
    setError("");
    try {
      setResult(await api("/model/predict", { method: "POST", body: { message: value } }));
    } catch {
      setError("The message could not be analysed. Check that the API is running.");
    } finally {
      setBusy(false);
    }
  }

  const metrics = info && info.metrics;
  const test = metrics && metrics.test_etiquettes_professeur;
  const human = metrics && metrics.test_etiquettes_humaines;
  const decision = result ? DECISIONS[result.decision] : null;

  return (
    <>
      <header className="topbar">
        <div className="brand"><span className="logo">SC</span> Support Center <span className="where">Our model</span></div>
        <div className="row">
          <a className="link-button" href="/?demo=1"><span className="label-text">Customer chat</span><span className="label-short">Chat</span></a>
          <a className="link-button" href="/advisor"><span className="label-text">Advisor console</span><span className="label-short">Console</span></a>
        </div>
      </header>

      <main className="mp">
        <section className="mp-intro">
          <h1>Our trained model</h1>
          <p>
            A model trained by our team on customer tweets. It does the same two jobs as the pre-trained model (Qwen):
            part 1 reads a message and predicts what the customer wants, part 2 chooses how to answer.
            In the chat, the demo mode shows the replies of our model and of Qwen side by side.
          </p>
        </section>

        {infoError && <div className="alert" role="alert">{infoError}</div>}
        {info && !info.available && (
          <div className="mp-panel empty">
            <b>The model is not trained yet</b>
            Run python scripts\entrainer_modele.py, then rebuild the API.
          </div>
        )}

        <div className="mp-grid">
          <section className="mp-panel mp-tester" aria-labelledby="tester-title">
            <h2 id="tester-title">Try it</h2>
            <form className="row" onSubmit={(e) => { e.preventDefault(); analyze(); }}>
              <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
                placeholder="Type a customer message in English..." aria-label="Customer message" />
              <button type="submit" disabled={busy || !text.trim()}>{busy ? "Analysing..." : "Analyse"}</button>
            </form>
            <div className="quick mp-examples" aria-label="Examples">
              {EXAMPLES.map((e) => (
                <button key={e} type="button" className="chip" onClick={() => analyze(e)}>{e}</button>
              ))}
            </div>
            {error && <div className="alert" role="alert">{error}</div>}

            {result && result.available && (
              <div className="mp-result" aria-live="polite">
                <ProbabilityBars probabilities={result.probabilities} threshold={result.threshold} predicted={result.predicted} />
                <p className="small-text">
                  Dashed line: confidence threshold ({percent(result.threshold)}). Above it, our model answers alone.
                  Prediction time: <span className="num">{result.model_ms} ms</span>.
                </p>
              </div>
            )}
            {result && (
              <div className={`mp-decision ${decision.tone}`}>
                <span className="mp-decision-who">In the app, this message is understood by: <b>{decision.name}</b>
                  {result.decision_intent ? ` (${INTENTS[result.decision_intent] || result.decision_intent})` : ""}</span>
                <span className="small-text">{result.reason}</span>
              </div>
            )}
          </section>

          <section className="mp-panel" aria-labelledby="pipeline-title">
            <h2 id="pipeline-title">How our model and the LLM work together</h2>
            <ol className="mp-steps">
              <li><b>Rules</b><span className="small-text">Clear keywords (&quot;where is my order&quot;). Instant.</span></li>
              <li><b>Our trained model</b><span className="small-text">Answers alone when its confidence is above the threshold.
                {metrics && metrics.ms_par_message_modele ? ` About ${decimals(metrics.ms_par_message_modele, 1)} ms.` : ""}</span></li>
              <li><b>LLM (Qwen, pre-trained)</b><span className="small-text">Handles the messages our model is not sure about, and writes
                the replies for these hard cases. For clear cases, part 2 of our model writes the reply instantly.
                {metrics && metrics.s_par_message_llm ? ` About ${decimals(metrics.s_par_message_llm, 1)} s.` : ""}</span></li>
              <li><b>Guard</b><span className="small-text">Every number, date and id in the reply must come from the database.</span></li>
            </ol>
            {metrics && metrics.repartition_intentions && (
              <>
                <h3>Training data ({metrics.exemples_entrainement} tweets)</h3>
                <CountBars counts={metrics.repartition_intentions} />
                <p className="small-text">Labels from the rules and the LLM (the &quot;teacher&quot;). Few customers ask about a ticket, so this intent is the hardest.</p>
              </>
            )}
          </section>
        </div>

        {test && (
          <section className="mp-panel" aria-labelledby="results-title">
            <h2 id="results-title">Part 1, understanding: results on the test set ({test.modele.exemples} tweets never seen in training)</h2>
            <div className="mp-results">
              <div className="stack">
                <table className="mp-table">
                  <thead><tr><th scope="col">Method</th><th scope="col">Accuracy</th><th scope="col">Macro F1</th></tr></thead>
                  <tbody>
                    <tr className="ours"><th scope="row">Our trained model</th><td className="num">{percent(test.modele.exactitude)}</td><td className="num">{decimals(test.modele.f1_macro, 2)}</td></tr>
                    <tr><th scope="row">Rules only (no learning)</th><td className="num">{percent(test.regles_seules.exactitude)}</td><td className="num">{decimals(test.regles_seules.f1_macro, 2)}</td></tr>
                    {human && (
                      <tr><th scope="row">Our model, human labels</th><td className="num">{percent(human.modele.exactitude)}</td><td className="num">{decimals(human.modele.f1_macro, 2)}</td></tr>
                    )}
                  </tbody>
                </table>
                <p className="small-text">
                  When it is confident, our model answers alone for {percent(test.modele_avec_seuil.couverture)} of the
                  messages, with an accuracy of {percent(test.modele_avec_seuil.exactitude)}. The others go to the LLM.
                </p>
                <div className="mp-speed">
                  <div><span className="mp-speed-value num">{decimals(metrics.ms_par_message_modele, 1)} ms</span><span className="small-text">our model, per message</span></div>
                  <div><span className="mp-speed-value num">{decimals(metrics.s_par_message_llm, 1)} s</span><span className="small-text">the LLM, per message</span></div>
                </div>
                <p className="small-text">Test labels come from the teacher (rules + LLM). Trained on {niceDay(info.trained_at)}.</p>
              </div>
              {test.matrice_valeurs && metrics.classes && (
                <ConfusionMatrix classes={metrics.classes} values={test.matrice_valeurs} />
              )}
            </div>
          </section>
        )}

        {info && info.writer && info.writer.available && <WriterSection writer={info.writer} />}
        {info && info.comparison && <ComparisonSection comparison={info.comparison} />}
        <FeedbackSection feedback={feedback} />
        {info && !info.writer && info.available && (
          <div className="mp-panel empty">
            <b>Part 2 (writing) is not trained yet</b>
            Run python scripts\preparer_paires.py then python scripts\entrainer_redacteur.py, then rebuild the API.
          </div>
        )}
      </main>
    </>
  );
}

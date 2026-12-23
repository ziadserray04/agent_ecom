// Barre de suivi de livraison : Ordered -> Paid -> Shipped -> Delivered.
// animate : la barre se remplit et les etapes apparaissent une par une (delay = attente avant de commencer).
import { TRACK_STEPS } from "../lib/labels";

const NBSP = String.fromCharCode(160); // espace insecable : garde la hauteur de la ligne vide

export default function DeliveryTrack({ step, dates, animate = false, compact = false, delay = 0.2 }) {
  const progress = Math.max(0, step) / (TRACK_STEPS.length - 1);
  return (
    <ol
      className={`track${animate ? " animate" : ""}${compact ? " compact" : ""}`}
      style={{ "--p": progress, "--delay": `${delay}s` }}
      aria-label={`Order progress: ${TRACK_STEPS[step]}`}
    >
      {TRACK_STEPS.map((name, i) => (
        <li key={name} className={i <= step ? "done" : ""} style={{ "--n": i }} aria-current={i === step ? "step" : undefined}>
          <span className="stop" />
          <span className="track-label">{name}</span>
          {dates && <span className="track-date">{dates[i] || NBSP}</span>}
        </li>
      ))}
    </ol>
  );
}

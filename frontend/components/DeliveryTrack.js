// Barre de suivi de livraison : Ordered -> Paid -> Shipped -> Delivered.
import { TRACK_STEPS } from "../lib/labels";

export default function DeliveryTrack({ step, dates, animate = false, compact = false }) {
  const progress = Math.max(0, step) / (TRACK_STEPS.length - 1);
  return (
    <ol
      className={`track${animate ? " animate" : ""}${compact ? " compact" : ""}`}
      style={{ "--p": progress }}
      aria-label={`Order progress: ${TRACK_STEPS[step]}`}
    >
      {TRACK_STEPS.map((name, i) => (
        <li key={name} className={i <= step ? "done" : ""} aria-current={i === step ? "step" : undefined}>
          <span className="stop" />
          <span className="track-label">{name}</span>
          {dates && <span className="track-date">{dates[i] || "\u00a0"}</span>}
        </li>
      ))}
    </ol>
  );
}

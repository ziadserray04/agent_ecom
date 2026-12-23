// Textes affiches a l'ecran : jamais les codes techniques bruts de la base.
import { session } from "./api";

export const ORDER_STATUS = {
  created: ["Created", "wait"],
  approved: ["Payment approved", "info"],
  invoiced: ["Invoiced", "info"],
  processing: ["Being prepared", "info"],
  shipped: ["On its way", "info"],
  delivered: ["Delivered", "ok"],
  canceled: ["Canceled", "bad"],
  unavailable: ["Unavailable", "bad"],
};

export const TICKET_STATUS = {
  open: ["New", "wait"],
  waiting_advisor: ["Waiting for an advisor", "wait"],
  in_progress: ["In progress", "info"],
  resolved: ["Resolved", "ok"],
  closed: ["Closed", "neutral"],
};

export const CATEGORY = {
  late_delivery: "Late delivery",
  not_received: "Order not received",
  damaged_product: "Damaged product",
  wrong_item: "Wrong item received",
  refund_request: "Refund request",
  human_request: "Asked for an advisor",
  other: "Other issue",
};

export const REFUND = {
  requested: "Refund requested",
  approved_simulated: "Refund approved (simulation)",
  rejected: "Refund declined",
};

export const PRIORITY = { high: "High priority", normal: "Normal", low: "Low" };

export const AUTHOR = { customer: "Customer", agent: "Assistant", system: "System", advisor: "Advisor" };

// Etapes du suivi de livraison (barre de progression).
export const TRACK_STEPS = ["Ordered", "Paid", "Shipped", "Delivered"];
const STEP_OF_STATUS = { created: 0, approved: 1, invoiced: 1, processing: 1, shipped: 2, delivered: 3 };

export function orderStep(status) {
  return status in STEP_OF_STATUS ? STEP_OF_STATUS[status] : null; // null = annulee / indisponible
}

export function label(table, key) {
  const value = table[key];
  if (!value) return [key, ""];
  return Array.isArray(value) ? value : [value, ""];
}

export function orderRef(id) {
  return id ? `#${id.slice(0, 8).toUpperCase()}` : "";
}

export function customerRef(id) {
  return id ? `Customer ${id.slice(0, 8).toUpperCase()}` : "Customer";
}

export function money(value) {
  return typeof value === "number" ? `R$\u00a0${value.toFixed(2)}` : "-";
}

function toDate(value) {
  if (!value) return null;
  const date = new Date(String(value).replace(" ", "T"));
  return Number.isNaN(date.getTime()) ? null : date;
}

export function niceDate(value) {
  const date = toDate(value);
  return date ? date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "-";
}

export function shortDate(value) {
  const date = toDate(value);
  return date ? date.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "";
}

export function niceDateTime(value) {
  const date = toDate(value);
  if (!date) return "-";
  return date.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

// "2 min ago" : temps relatif, pour la console (mis a jour regulierement par la page).
export function relativeTime(value, now = Date.now()) {
  const date = toDate(value);
  if (!date) return "";
  const seconds = Math.round((now - date.getTime()) / 1000);
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} d ago`;
  return niceDate(value);
}

// Remplace les codes internes (late_delivery, waiting_advisor...) dans les textes de l'historique.
const CODES = {
  ...Object.fromEntries(Object.entries(CATEGORY).map(([k, v]) => [k, v.toLowerCase()])),
  waiting_advisor: "waiting for an advisor",
  in_progress: "in progress",
  approved_simulated: "approved (simulation)",
};

export function humanize(text) {
  return String(text || "")
    .replace(/\b(late_delivery|not_received|damaged_product|wrong_item|refund_request|human_request|waiting_advisor|in_progress|approved_simulated)\b/g, (code) => CODES[code])
    .replace(/^user:/gm, "Customer:")
    .replace(/^assistant:/gm, "Assistant:");
}

// Derniere ligne d'un texte, sans le prefixe "user:" ou "assistant:" (apercu d'un ticket dans la liste).
export function lastLine(text) {
  const lines = String(text || "").split("\n").map((l) => l.trim()).filter(Boolean);
  return lines.length ? lines[lines.length - 1].replace(/^(user|assistant):\s*/, "") : "";
}

// Mode demo (soutenance) : active en ouvrant http://localhost:3000/?demo=1
export function isDemo() {
  return session.get("demo") === "1";
}

"use client";

// Texte d'un message, avec les numeros de commande (32 caracteres) remplaces par une reference courte
// et cliquable. animate : le texte apparait progressivement (affichage seulement, la reponse est deja complete).
import { useEffect, useMemo, useState } from "react";
import { orderRef } from "../lib/labels";

const ORDER_ID = /\b[0-9a-f]{32}\b/gi;

export function tokenize(text) {
  const tokens = [];
  let last = 0;
  for (const match of text.matchAll(ORDER_ID)) {
    if (match.index > last) tokens.push({ type: "text", value: text.slice(last, match.index) });
    const id = match[0].toLowerCase();
    tokens.push({ type: "ref", id, value: orderRef(id) });
    last = match.index + match[0].length;
  }
  if (last < text.length) tokens.push({ type: "text", value: text.slice(last) });
  return tokens;
}

function prefersReducedMotion() {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return false;
  }
}

export default function RevealText({ text, animate = false, onOrderClick, onProgress }) {
  const tokens = useMemo(() => tokenize(text), [text]);
  const total = tokens.reduce((sum, t) => sum + t.value.length, 0);
  const [shown, setShown] = useState(animate ? 0 : total);

  useEffect(() => {
    if (!animate || prefersReducedMotion()) {
      setShown(total);
      return undefined;
    }
    let count = 0;
    const step = Math.max(2, Math.ceil(total / 90)); // au plus ~1,5 s, meme pour une longue reponse
    const timer = setInterval(() => {
      count = Math.min(total, count + step);
      setShown(count);
      if (onProgress) onProgress();
      if (count >= total) clearInterval(timer);
    }, 16);
    return () => clearInterval(timer);
    // onProgress change a chaque rendu : on ne relance pas l'animation pour autant.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [animate, total]);

  const parts = [];
  let left = shown;
  tokens.forEach((t, i) => {
    if (left <= 0) return;
    if (t.type === "ref") {
      parts.push(
        <button key={i} type="button" className="ref" title="Ask about this order"
          aria-label={`Ask about order ${t.value}`} onClick={() => onOrderClick && onOrderClick(t.id)}>
          {t.value}
        </button>,
      );
    } else {
      parts.push(<span key={i}>{t.value.slice(0, left)}</span>);
    }
    left -= t.value.length;
  });

  if (shown >= total) return <>{parts}</>;
  const plain = tokens.map((t) => t.value).join("");
  return (
    <>
      <span className="visually-hidden">{plain}</span>
      <span aria-hidden="true">{parts}<span className="caret" /></span>
    </>
  );
}

"""
Etape 7 - Ce que l'interface ajoute autour des agents :
- aide IA pour le conseiller : ce que NOTRE modele comprend du ticket + un brouillon de reponse ;
- avis des clients (pouce en haut / en bas) sur chaque reponse du robot ;
- statistiques de la console conseiller ;
- resultats de la comparaison "notre modele / Qwen" (fichier ecrit par scripts/comparer_modeles.py).

Tout vient de la base ou de nos fichiers : rien n'est invente, et le brouillon passe le garde-fou.
"""
import json
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.agents import classifier, templates, writer
from app.agents.guard import verifier
from app.agents.llm import classify_confident, complaint_category

CHEMIN_COMPARAISON = Path(__file__).resolve().parents[2] / "models" / "comparison_results.json"
RECLAMATIONS = ("late_delivery", "not_received", "damaged_product", "wrong_item", "refund_request", "other")
SOURCES_AVIS = ("trained", "llm", "template")


# ----------------------------------------------------------------------------- aide au conseiller
def dernier_message_client(ticket: dict) -> str:
    """Le dernier message ecrit par le client sur ce ticket (sinon la description du ticket)."""
    for evenement in reversed(ticket.get("events") or []):
        if evenement.get("author") == "customer" and str(evenement.get("message", "")).strip():
            return str(evenement["message"]).strip()
    return str(ticket.get("description") or "").strip()


def comprendre(message: str) -> dict:
    """Ce que notre modele comprend : regles evidentes, sinon notre classifieur (sans LLM)."""
    regles = classify_confident(message)
    if regles is not None:
        return {"intent": regles.intent, "category": regles.complaint_category, "confidence": None,
                "understood_by": "rules"}
    prediction = classifier.predire(message)
    if prediction is None:
        return {"intent": None, "category": None, "confidence": None, "understood_by": None}
    intention, confiance = prediction
    categorie = (complaint_category(message) or "other") if intention == "complaint" else "none"
    return {"intent": intention, "category": categorie, "confidence": round(confiance, 2),
            "understood_by": "model"}


def _phrase_selon_le_cas(ticket: dict, commande: dict | None) -> str:
    categorie = ticket.get("category")
    montant = ticket.get("refund_amount")
    if categorie in ("late_delivery", "not_received") and commande:
        if commande.get("delivered_at"):
            texte = f"Our records show it was delivered on {templates.readable(templates.day(commande['delivered_at']))}."
            if commande.get("is_late"):
                texte += f" It arrived {commande['days_late']} day(s) after the estimated date."
            return texte
        if commande.get("status") in templates.STOPPED_STATUSES:
            return f"Our records show that this order is {commande['status']}."
        if commande.get("estimated_delivery"):
            texte = (f"The estimated delivery date is "
                     f"{templates.readable(templates.day(commande['estimated_delivery']))}.")
            if commande.get("is_late"):
                texte += f" It is {commande['days_late']} day(s) late."
            return texte
    if categorie == "refund_request" and montant is not None:
        decision = ticket.get("refund_status")
        if decision == "approved_simulated":
            return f"Your simulated refund of R$ {montant:.2f} has been approved."
        if decision == "rejected":
            return "Your refund request was declined after review."
        return f"Your refund request of R$ {montant:.2f} is being reviewed by our team (simulated refund)."
    return {
        "damaged_product": "Could you tell me what is damaged, and if the box was damaged too?",
        "wrong_item": "Could you tell me which item you received instead?",
        "human_request": "How can I help you today?",
    }.get(categorie, "Could you tell me a little more about the problem?")


def _faits(ticket: dict, commande: dict | None) -> dict:
    """Les faits que le brouillon a le droit d'utiliser (pour le garde-fou)."""
    faits = {"ticket_id": ticket.get("ticket_id"), "order_id": ticket.get("order_id"),
             "refund_amount": ticket.get("refund_amount")}
    if commande:
        faits.update({"delivered_date": templates.day(commande.get("delivered_at")),
                      "estimated_delivery_date": templates.day(commande.get("estimated_delivery")),
                      "days_late": commande.get("days_late")})
    return faits


def suggestion(ticket: dict, commande: dict | None) -> dict:
    """Aide IA pour le conseiller : ce que notre modele a compris + un brouillon a relire."""
    message = dernier_message_client(ticket)
    compris = comprendre(message) if message else comprendre("")
    categorie = ticket.get("category") or "other"
    intention = "complaint" if categorie in RECLAMATIONS else "human_handoff"
    faits_redacteur = {}
    if commande:
        faits_redacteur = {"status": commande.get("status"), "is_late": commande.get("is_late"),
                           "delivered_date": templates.day(commande.get("delivered_at"))}
    choix = writer.rediger(message, intention, categorie if intention == "complaint" else "none", faits_redacteur)
    phrase = choix[0] if choix else "Thank you for contacting us."
    reference = f"I am looking at your ticket #{ticket['ticket_id']}"
    if ticket.get("order_id"):
        reference += f" about order {ticket['order_id']}"
    morceaux = [phrase, reference + ".", _phrase_selon_le_cas(ticket, commande), "Thank you for your patience."]
    brouillon = " ".join(morceaux)
    verifie, _ = verifier(brouillon, _faits(ticket, commande))
    return {**compris, "customer_message": message[:500], "draft": brouillon,
            "written_by": "trained" if choix else "template", "checked": verifie}


# ----------------------------------------------------------------------------- avis des clients
SQL_AVIS = """
    INSERT INTO message_feedback (customer_unique_id, conversation_id, source, agent, intent, helpful,
                                  question, reply)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
"""
SQL_RESUME_AVIS = """
    SELECT source, count(*) FILTER (WHERE helpful) AS up, count(*) FILTER (WHERE NOT helpful) AS down
    FROM message_feedback GROUP BY source ORDER BY source
"""


def enregistrer_avis(conn, client: str, avis: dict) -> None:
    with conn.cursor() as cur:
        cur.execute(SQL_AVIS, (client, avis.get("conversation_id"), avis["source"], avis.get("agent"),
                               avis.get("intent"), avis["helpful"], avis.get("question"), avis["reply"]))


def resume_avis(conn) -> list[dict] | None:
    """Avis par auteur de la reponse. None si la table n'existe pas encore (init_support_db.py)."""
    try:
        with conn.transaction():  # point de sauvegarde : une erreur ici ne casse pas la connexion
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(SQL_RESUME_AVIS)
                lignes = cur.fetchall()
    except psycopg.errors.UndefinedTable:
        return None
    return [{"source": l["source"], "up": l["up"], "down": l["down"], "total": l["up"] + l["down"],
             "rate": round(l["up"] / (l["up"] + l["down"]), 2) if l["up"] + l["down"] else None}
            for l in lignes]


# ----------------------------------------------------------------------------- statistiques conseiller
SQL_STATS = """
    SELECT count(*) AS total,
           count(*) FILTER (WHERE status IN ('open', 'waiting_advisor', 'in_progress')) AS open,
           count(*) FILTER (WHERE status = 'waiting_advisor') AS waiting,
           count(*) FILTER (WHERE status IN ('resolved', 'closed')) AS done,
           count(*) FILTER (WHERE escalated) AS escalated,
           count(*) FILTER (WHERE refund_status = 'requested') AS refunds_pending,
           count(*) FILTER (WHERE refund_status = 'approved_simulated') AS refunds_approved,
           count(*) FILTER (WHERE refund_status = 'rejected') AS refunds_rejected,
           coalesce(sum(refund_amount) FILTER (WHERE refund_status = 'approved_simulated'), 0) AS approved_amount,
           coalesce(sum(refund_amount) FILTER (WHERE refund_status = 'requested'), 0) AS pending_amount
    FROM tickets
"""
SQL_PAR_CATEGORIE = "SELECT category, count(*) AS n FROM tickets GROUP BY category ORDER BY n DESC, category"
SQL_PREMIERE_REPONSE = """
    SELECT avg(extract(epoch FROM (r.premiere - t.created_at))) / 60 AS minutes, count(*) AS n
    FROM tickets t
    JOIN LATERAL (
        SELECT min(created_at) AS premiere FROM ticket_events
        WHERE ticket_id = t.ticket_id AND author = 'advisor' AND event_type = 'message'
    ) r ON r.premiere IS NOT NULL
"""


def statistiques(conn) -> dict:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_STATS)
        stats = cur.fetchone()
        cur.execute(SQL_PAR_CATEGORIE)
        categories = {l["category"]: l["n"] for l in cur.fetchall()}
        cur.execute(SQL_PREMIERE_REPONSE)
        reponse = cur.fetchone()
    stats["approved_amount"] = round(float(stats["approved_amount"]), 2)
    stats["pending_amount"] = round(float(stats["pending_amount"]), 2)
    return {
        **stats,
        "by_category": categories,
        "first_reply_minutes": round(float(reponse["minutes"]), 1) if reponse and reponse["minutes"] is not None
        else None,
        "replied_tickets": reponse["n"] if reponse else 0,
        "feedback": resume_avis(conn),
    }


# ----------------------------------------------------------------------------- comparaison
def comparaison(chemin: Path | None = None) -> dict | None:
    """Derniers resultats de scripts/comparer_modeles.py, ou None si la comparaison n'a pas ete lancee."""
    chemin = chemin or CHEMIN_COMPARAISON
    if not chemin.exists():
        return None
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except ValueError:
        return None

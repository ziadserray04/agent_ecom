"""
Reponses modeles (templates), construites UNIQUEMENT avec les faits lus en base.

Elles servent :
- pour les reponses simples (choisir une commande, liste des tickets, transfert...) : instantanees ;
- en secours, quand le LLM est indisponible ou que le garde-fou a rejete sa reponse.
"""
import re

CATEGORY_LABELS = {
    "late_delivery": "late delivery",
    "not_received": "order not received",
    "damaged_product": "damaged product",
    "wrong_item": "wrong item received",
    "refund_request": "refund request",
    "human_request": "request for a human advisor",
    "other": "other issue",
}
TICKET_STATUS_LABELS = {
    "open": "open",
    "waiting_advisor": "waiting for an advisor",
    "in_progress": "in progress",
    "resolved": "resolved",
    "closed": "closed",
}
GREETING = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|salam)\b[\s!.,]*$", re.IGNORECASE)
THANKS = re.compile(r"^\s*(thanks|thank you|thx|ok|okay|great|perfect|bye|goodbye)\b[\w\s!.,']{0,40}$",
                    re.IGNORECASE)


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
# Commande arretee : pas de date de livraison prevue a annoncer.
STOPPED_STATUSES = {"canceled", "unavailable"}


def day(valeur) -> str | None:
    """'2018-08-22 00:00:00' -> '2018-08-22'."""
    return str(valeur)[:10] if valeur else None


def readable(iso: str) -> str:
    """'2018-09-05' -> '5 September 2018' (le garde-fou accepte : jour, mois et annee viennent des faits)."""
    try:
        annee, mois, jour = (int(x) for x in str(iso)[:10].split("-"))
        return f"{jour} {MONTHS[mois - 1]} {annee}"
    except (ValueError, IndexError):
        return str(iso)


def tracking(faits: dict) -> str:
    phrases = [f"Order {faits['order_id']}: {faits['status_message']}"]
    if faits.get("delivered_date"):
        phrases.append(f"It was delivered on {readable(faits['delivered_date'])}.")
        if faits.get("is_late"):
            phrases.append(f"It arrived {faits['days_late']} day(s) after the estimated date "
                           f"({readable(faits['estimated_delivery_date'])}).")
    elif faits.get("estimated_delivery_date") and faits.get("status") not in STOPPED_STATUSES:
        phrases.append(f"The estimated delivery date is {readable(faits['estimated_delivery_date'])}.")
        if faits.get("is_late"):
            phrases.append(f"It is {faits['days_late']} day(s) late.")
    return " ".join(phrases)


def complaint(faits: dict) -> str:
    probleme = faits["problem"]
    if faits["new_ticket"]:
        texte = (f"I'm sorry about this. I have opened ticket #{faits['ticket_id']} ({probleme}) "
                 f"for order {faits['order_id']}.")
    else:
        texte = (f"You already have an open ticket #{faits['ticket_id']} ({probleme}) for order "
                 f"{faits['order_id']}. Its status is: {faits['ticket_status']}.")
    if faits.get("refund_requested_amount") is not None:
        texte += (f" Your refund request of R$ {faits['refund_requested_amount']:.2f} has been recorded "
                  "and will be reviewed by an advisor (simulated refund).")
    return texte + " Our support team will follow up with you here."


def choose_order(commandes: list[dict], maximum: int = 5) -> str:
    lignes = [f"- {c['order_id']} (purchased on {readable(day(c['purchased_at']))}, status: {c['status']})"
              for c in commandes[:maximum]]
    return ("You have several orders. Which one is it about? Please reply with the order id:\n"
            + "\n".join(lignes))


def no_orders() -> str:
    return "I could not find any order in your account."


def order_not_found(order_id: str) -> str:
    return f"I could not find order {order_id} in your account. Please check the order id."


def tickets_list(liste: list[dict], maximum: int = 5) -> str:
    if not liste:
        return "You have no support ticket yet."
    lignes = [f"- Ticket #{t['ticket_id']}: {CATEGORY_LABELS.get(t['category'], t['category'])}, "
              f"status: {TICKET_STATUS_LABELS.get(t['status'], t['status'])}" for t in liste[:maximum]]
    return "Here are your latest tickets:\n" + "\n".join(lignes)


def ticket_detail(ticket: dict) -> str:
    texte = (f"Ticket #{ticket['ticket_id']} ({CATEGORY_LABELS.get(ticket['category'], ticket['category'])}) "
             f"is {TICKET_STATUS_LABELS.get(ticket['status'], ticket['status'])}.")
    # Le client ne voit que ce que le conseiller a fait (message, decision de remboursement) :
    # jamais l'historique technique (creation, codes de categorie, extrait de conversation).
    for evenement in reversed(ticket.get("events") or []):
        if evenement["author"] != "advisor":
            continue
        if evenement["event_type"] == "message":
            return texte + f" Latest message from the advisor: {evenement['message']}"
        if evenement["event_type"] == "refund":
            return texte + f" {evenement['message']}"
    return texte


def ticket_not_found(numero: int) -> str:
    return f"I could not find ticket #{numero} in your account."


def escalation(ticket_id: int) -> str:
    return (f"I am transferring you to a human advisor. Your reference is ticket #{ticket_id}. "
            "An advisor will reply to you here as soon as possible.")


def help_message() -> str:
    return ("I can help you with: tracking an order, a problem with an order (late, not received, "
            "damaged, wrong item, refund), the status of your tickets, or transferring you to a human "
            "advisor. You can include your order id in your message.")


def greeting() -> str:
    return ("Hello! How can I help you today? You can ask about an order, report a problem, "
            "check a ticket, or ask for a human advisor.")


def thanks() -> str:
    return "You're welcome! Is there anything else I can help you with?"


def forwarded(ticket_id: int) -> str:
    return (f"Your message has been forwarded to the advisor handling ticket #{ticket_id}. "
            "Their reply will appear here.")

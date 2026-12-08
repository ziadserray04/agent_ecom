"""
Tickets de reclamation (tables tickets / ticket_events).

Chaque lecture et chaque modification est filtree par customer_unique_id :
un client ne peut ni voir ni modifier le ticket d'un autre client.
"""
from decimal import Decimal

from psycopg.rows import dict_row

OPEN_STATUSES = ("open", "waiting_advisor", "in_progress")

SQL_CREATE = """
    INSERT INTO tickets (customer_unique_id, order_id, category, description,
                         priority, refund_status, refund_amount)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    RETURNING *
"""

SQL_FIND_OPEN = """
    SELECT * FROM tickets
    WHERE customer_unique_id = %s
      AND order_id IS NOT DISTINCT FROM %s
      AND category = %s
      AND status IN ('open', 'waiting_advisor', 'in_progress')
    ORDER BY ticket_id DESC
    LIMIT 1
"""

SQL_ESCALATE = """
    UPDATE tickets
    SET escalated = TRUE, escalation_reason = %s, status = 'waiting_advisor', updated_at = now()
    WHERE ticket_id = %s AND customer_unique_id = %s
    RETURNING *
"""

SQL_LIST = """
    SELECT t.*, e.message AS last_message, e.created_at AS last_event_at
    FROM tickets t
    LEFT JOIN LATERAL (
        SELECT message, created_at FROM ticket_events
        WHERE ticket_id = t.ticket_id
        ORDER BY event_id DESC
        LIMIT 1
    ) e ON true
    WHERE t.customer_unique_id = %s
    ORDER BY t.ticket_id DESC
"""


def _propre(ticket: dict | None) -> dict | None:
    """Convertit les montants Decimal en float (plus simple pour le JSON et le LLM)."""
    if ticket and isinstance(ticket.get("refund_amount"), Decimal):
        ticket["refund_amount"] = round(float(ticket["refund_amount"]), 2)
    return ticket


def add_event(conn, ticket_id: int, author: str, event_type: str, message: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ticket_events (ticket_id, author, event_type, message) VALUES (%s, %s, %s, %s)",
            (ticket_id, author, event_type, message))


def create_ticket(conn, customer_unique_id: str, order_id: str | None, category: str,
                  description: str, priority: str = "normal",
                  refund_amount: float | None = None) -> dict:
    """Cree un ticket. Un montant de remboursement = demande de remboursement SIMULEE."""
    refund_status = "requested" if refund_amount is not None else "none"
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_CREATE, (customer_unique_id, order_id, category, description,
                                 priority, refund_status, refund_amount))
        ticket = cur.fetchone()
    add_event(conn, ticket["ticket_id"], "customer", "message", description)
    add_event(conn, ticket["ticket_id"], "agent", "created",
              f"Ticket created (category: {category}, priority: {priority}).")
    return _propre(ticket)


def find_open_ticket(conn, customer_unique_id: str, order_id: str | None, category: str) -> dict | None:
    """Ticket encore ouvert pour la meme commande et la meme categorie (evite les doublons)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_FIND_OPEN, (customer_unique_id, order_id, category))
        return _propre(cur.fetchone())


def escalate_ticket(conn, customer_unique_id: str, ticket_id: int, reason: str) -> dict | None:
    """Transfere le ticket a un conseiller humain."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_ESCALATE, (reason, ticket_id, customer_unique_id))
        ticket = cur.fetchone()
    if ticket:
        add_event(conn, ticket_id, "system", "escalated", f"Transferred to a human advisor: {reason}")
    return _propre(ticket)


def list_tickets(conn, customer_unique_id: str) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_LIST, (customer_unique_id,))
        return [_propre(ticket) for ticket in cur.fetchall()]


def get_ticket_for_customer(conn, customer_unique_id: str, ticket_id: int) -> dict | None:
    """Ticket + historique SEULEMENT s'il appartient a ce client ; sinon None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM tickets WHERE ticket_id = %s AND customer_unique_id = %s",
                    (ticket_id, customer_unique_id))
        ticket = cur.fetchone()
        if ticket is None:
            return None
        cur.execute("SELECT author, event_type, message, created_at FROM ticket_events "
                    "WHERE ticket_id = %s ORDER BY event_id", (ticket_id,))
        ticket["events"] = cur.fetchall()
    return _propre(ticket)

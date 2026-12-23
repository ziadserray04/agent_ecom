"""
Etape 7 - Tests des corrections avant la soutenance.

- Le client ne voit jamais l'historique technique d'un ticket (codes, extrait de conversation).
- Les montants de remboursement sont ecrits avec la devise (R$).
- La remise a zero de la demo ne supprime que les tickets vises (tests "db", tout est annule).
"""
import pytest

from app import tickets
from app.agents import templates

TICKET = {"ticket_id": 14, "category": "late_delivery", "status": "waiting_advisor"}
EVENEMENTS_TECHNIQUES = [
    {"author": "customer", "event_type": "message", "message": "My order is very late"},
    {"author": "agent", "event_type": "created",
     "message": "Ticket created (category: late_delivery, priority: high)."},
    {"author": "system", "event_type": "escalated", "message": "Transferred to a human advisor: high priority"},
    {"author": "system", "event_type": "conversation",
     "message": "user: Where is my order?\nassistant: It is 9 days late."},
]


def test_ticket_detail_sans_historique_technique():
    texte = templates.ticket_detail({**TICKET, "events": EVENEMENTS_TECHNIQUES})
    assert texte == "Ticket #14 (late delivery) is waiting for an advisor."
    for interdit in ("late_delivery", "priority", "user:", "assistant:", "category"):
        assert interdit not in texte


def test_ticket_detail_montre_le_message_du_conseiller():
    evenements = EVENEMENTS_TECHNIQUES + [
        {"author": "advisor", "event_type": "message", "message": "I am checking your order."},
        {"author": "advisor", "event_type": "status_change", "message": "Status changed to in_progress."},
    ]
    texte = templates.ticket_detail({**TICKET, "status": "in_progress", "events": evenements})
    assert texte.endswith("Latest message from the advisor: I am checking your order.")
    assert "in_progress" not in texte


def test_ticket_detail_montre_la_decision_de_remboursement():
    evenements = EVENEMENTS_TECHNIQUES + [
        {"author": "advisor", "event_type": "refund",
         "message": "Simulated refund of R$ 141.46 approved by an advisor."},
    ]
    texte = templates.ticket_detail({**TICKET, "events": evenements})
    assert "R$ 141.46 approved" in texte


def test_ticket_detail_sans_evenement():
    assert templates.ticket_detail({**TICKET, "events": []}).endswith("is waiting for an advisor.")


def test_montant_du_remboursement_avec_la_devise():
    faits = {"problem": "refund request", "new_ticket": True, "ticket_id": 3,
             "order_id": "a" * 32, "refund_requested_amount": 141.46}
    assert "refund request of R$ 141.46" in templates.complaint(faits)


@pytest.mark.db
def test_remise_a_zero_des_tickets_de_demo(tx, echantillon):
    client = echantillon["client"]
    autre_client = "0" * 32
    order_id = echantillon["commandes"][0][0]
    a_supprimer = tickets.create_ticket(tx, client, order_id, "late_delivery", "[pytest] demo")
    a_garder = tickets.create_ticket(tx, autre_client, None, "human_request", "[pytest] autre client")

    assert tickets.delete_tickets(tx, [client]) >= 1
    assert tickets.get_ticket_for_customer(tx, client, a_supprimer["ticket_id"]) is None
    assert tickets.get_ticket_for_customer(tx, autre_client, a_garder["ticket_id"]) is not None
    with tx.cursor() as cur:
        cur.execute("SELECT count(*) FROM ticket_events WHERE ticket_id = %s", (a_supprimer["ticket_id"],))
        assert cur.fetchone()[0] == 0  # l'historique part avec le ticket (ON DELETE CASCADE)

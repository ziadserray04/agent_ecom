"""Tests des tickets en base (marques "db"). Tout est annule a la fin de chaque test."""
import pytest

from app import tickets

pytestmark = pytest.mark.db
AUTRE_CLIENT = "0" * 32


def nouveau_ticket(tx, echantillon, categorie="late_delivery", **options):
    order_id = echantillon["commandes"][0][0]
    return tickets.create_ticket(tx, echantillon["client"], order_id, categorie,
                                 "[pytest] My order is late", **options)


def test_creation_avec_historique(tx, echantillon):
    ticket = nouveau_ticket(tx, echantillon, priority="high")
    assert ticket["status"] == "open"
    assert ticket["priority"] == "high"
    assert ticket["refund_status"] == "none"
    detail = tickets.get_ticket_for_customer(tx, echantillon["client"], ticket["ticket_id"])
    assert [e["event_type"] for e in detail["events"]] == ["message", "created"]


def test_remboursement_simule(tx, echantillon):
    ticket = nouveau_ticket(tx, echantillon, categorie="refund_request", refund_amount=122.07)
    assert ticket["refund_status"] == "requested"
    assert ticket["refund_amount"] == 122.07


def test_pas_de_doublon(tx, echantillon):
    ticket = nouveau_ticket(tx, echantillon)
    order_id = echantillon["commandes"][0][0]
    trouve = tickets.find_open_ticket(tx, echantillon["client"], order_id, "late_delivery")
    assert trouve["ticket_id"] == ticket["ticket_id"]
    assert tickets.find_open_ticket(tx, echantillon["client"], order_id, "wrong_item") is None


def test_escalade(tx, echantillon):
    ticket = nouveau_ticket(tx, echantillon)
    escalade = tickets.escalate_ticket(tx, echantillon["client"], ticket["ticket_id"], "customer request")
    assert escalade["escalated"] is True
    assert escalade["status"] == "waiting_advisor"
    detail = tickets.get_ticket_for_customer(tx, echantillon["client"], ticket["ticket_id"])
    assert detail["events"][-1]["event_type"] == "escalated"


def test_isolation_entre_clients(tx, echantillon):
    ticket = nouveau_ticket(tx, echantillon)
    assert tickets.get_ticket_for_customer(tx, AUTRE_CLIENT, ticket["ticket_id"]) is None
    assert tickets.escalate_ticket(tx, AUTRE_CLIENT, ticket["ticket_id"], "x") is None
    assert all(t["ticket_id"] != ticket["ticket_id"] for t in tickets.list_tickets(tx, AUTRE_CLIENT))

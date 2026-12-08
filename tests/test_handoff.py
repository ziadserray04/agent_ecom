"""
Tests du transfert a un conseiller humain (marques "db"), avec un faux LLM.
Apres le transfert, les messages du client vont au conseiller ; quand le ticket est
resolu, les agents automatiques reprennent la main. Tout est annule a la fin (tx).
"""
import uuid

import pytest

from app import tickets
from app.agents.graph import run_turn
from faux_llm import FakeLLM

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def client_sans_ticket(tx, echantillon):
    """Dans la transaction de test (annulee a la fin), le client part sans aucun ticket."""
    tx.execute("DELETE FROM tickets WHERE customer_unique_id = %s", (echantillon["client"],))


def dire(tx, client, conversation, message) -> dict:
    return run_turn(tx, FakeLLM(), client, conversation, message)


def test_transfert_copie_la_conversation_pour_le_conseiller(tx, echantillon):
    client, conversation = echantillon["client"], uuid.uuid4().hex
    dire(tx, client, conversation, "Hello!")
    transfert = dire(tx, client, conversation, "I want to talk to a real person")
    detail = tickets.get_ticket(tx, transfert["ticket_id"])
    extraits = [e["message"] for e in detail["events"] if e["event_type"] == "conversation"]
    assert extraits and "I want to talk to a real person" in extraits[0]


def test_apres_transfert_les_messages_vont_au_conseiller(tx, echantillon):
    client, conversation = echantillon["client"], uuid.uuid4().hex
    order_id, _ = echantillon["commandes"][0]
    transfert = dire(tx, client, conversation, "I want to talk to a real person")
    suite = dire(tx, client, conversation, f"Where is my order {order_id}?")
    assert suite["agent"] == "escalation"
    assert suite["intent"] == "handoff"
    assert suite["ticket_id"] == transfert["ticket_id"]
    dernier = tickets.get_ticket(tx, transfert["ticket_id"])["events"][-1]
    assert (dernier["author"], dernier["message"]) == ("customer", f"Where is my order {order_id}?")


def test_reponse_du_conseiller_visible_par_le_client(tx, echantillon):
    client, conversation = echantillon["client"], uuid.uuid4().hex
    transfert = dire(tx, client, conversation, "I want to talk to a real person")
    tickets.advisor_reply(tx, transfert["ticket_id"], "Hello, I am Sara from customer service.")
    vu_par_le_client = tickets.get_ticket_for_customer(tx, client, transfert["ticket_id"])
    assert vu_par_le_client["status"] == "in_progress"
    assert vu_par_le_client["events"][-1]["author"] == "advisor"


def test_ticket_resolu_les_agents_reprennent_la_main(tx, echantillon):
    client, conversation = echantillon["client"], uuid.uuid4().hex
    order_id, _ = echantillon["commandes"][0]
    transfert = dire(tx, client, conversation, "I want to talk to a real person")
    tickets.set_status(tx, transfert["ticket_id"], "resolved")
    suite = dire(tx, client, conversation, f"Where is my order {order_id}?")
    assert suite["agent"] == "tracking"


def test_remboursement_valide_puis_plus_rien_a_valider(tx, echantillon):
    client = echantillon["client"]
    order_id, _ = echantillon["commandes"][0]
    demande = dire(tx, client, uuid.uuid4().hex, f"I want a refund for order {order_id}")
    valide = tickets.decide_refund(tx, demande["ticket_id"], approve=True)
    assert valide["refund_status"] == "approved_simulated"
    assert valide["events"][-1]["event_type"] == "refund"
    assert tickets.decide_refund(tx, demande["ticket_id"], approve=True) is None

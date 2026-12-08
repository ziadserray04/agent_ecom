"""
Tests du graphe des 4 agents (marques "db"), avec un FAUX LLM : rapides et sans Ollama.
Chaque test utilise la connexion "tx", annulee a la fin : aucun ticket ne reste en base.
"""
import uuid

import pytest

from app import tickets
from app.agents.graph import priorite, run_turn
from faux_llm import FakeLLM

pytestmark = pytest.mark.db


def nouvelle_conversation() -> str:
    return uuid.uuid4().hex


def dire(tx, client, conversation, message, llm=None) -> dict:
    return run_turn(tx, llm or FakeLLM(), client, conversation, message)


def proprietaire(tx, order_id: str) -> str:
    return tx.execute(
        "SELECT c.customer_unique_id FROM orders o JOIN customers c ON c.customer_id = o.customer_id "
        "WHERE o.order_id = %s", (order_id,)).fetchone()[0]


@pytest.mark.parametrize("categorie, faits, attendu", [
    ("not_received", {"is_late": True, "days_late": 3}, "high"),
    ("late_delivery", {"is_late": True, "days_late": 10}, "high"),
    ("late_delivery", {"is_late": True, "days_late": 2}, "normal"),
    ("damaged_product", {"is_late": False, "days_late": 0}, "normal"),
    ("other", {}, "low"),
])
def test_priorite(categorie, faits, attendu):
    assert priorite(categorie, faits) == attendu


def test_suivi_avec_numero_de_commande(tx, echantillon):
    order_id, _ = echantillon["commandes"][0]
    reponse = dire(tx, echantillon["client"], nouvelle_conversation(), f"Where is my order {order_id}?")
    assert reponse["agent"] == "tracking"
    assert reponse["intent"] == "order_tracking"
    assert order_id in reponse["reply"]
    assert reponse["source"] == "llm"
    assert reponse["ticket_id"] is None


def test_suivi_sans_numero_demande_laquelle_puis_continue(tx, echantillon):
    client, conversation, llm = echantillon["client"], nouvelle_conversation(), FakeLLM()
    commandes = echantillon["commandes"]
    premiere = dire(tx, client, conversation, "Where is my order?", llm)
    assert sum(order_id in premiere["reply"] for order_id, _ in commandes) == min(len(commandes), 5)
    appels = llm.appels_classify
    choisie = commandes[1][0]
    seconde = dire(tx, client, conversation, choisie, llm)  # le client repond juste avec le numero
    assert seconde["agent"] == "tracking"
    assert choisie in seconde["reply"]
    assert llm.appels_classify == appels  # pas besoin du LLM pour comprendre la reponse


def test_commande_d_un_autre_client_refusee(tx, echantillon):
    autre = echantillon["autre_commande"]
    reponse = dire(tx, echantillon["client"], nouvelle_conversation(), f"Where is my order {autre}?")
    assert reponse["agent"] == "tracking"
    assert "could not find" in reponse["reply"]
    assert reponse["order_id"] is None


def test_reclamation_cree_un_ticket(tx, echantillon):
    client = echantillon["client"]
    order_id, _ = echantillon["commandes"][0]
    reponse = dire(tx, client, nouvelle_conversation(), f"My order {order_id} arrived damaged")
    assert reponse["agent"] == "complaints"
    ticket = tickets.get_ticket_for_customer(tx, client, reponse["ticket_id"])
    assert ticket["category"] == "damaged_product"
    assert ticket["order_id"] == order_id
    assert f"#{reponse['ticket_id']}" in reponse["reply"]


def test_meme_reclamation_pas_de_doublon(tx, echantillon):
    client, conversation = echantillon["client"], nouvelle_conversation()
    order_id, _ = echantillon["commandes"][0]
    premiere = dire(tx, client, conversation, f"My order {order_id} arrived damaged")
    seconde = dire(tx, client, conversation, f"My order {order_id} arrived damaged")
    assert premiere["ticket_id"] == seconde["ticket_id"]


def test_remboursement_simule(tx, echantillon):
    client = echantillon["client"]
    order_id, _ = echantillon["commandes"][0]
    reponse = dire(tx, client, nouvelle_conversation(), f"I want a refund for order {order_id}")
    ticket = tickets.get_ticket_for_customer(tx, client, reponse["ticket_id"])
    assert ticket["category"] == "refund_request"
    assert ticket["refund_status"] == "requested"
    assert ticket["refund_amount"] is not None


def test_demande_d_un_humain(tx, echantillon):
    client = echantillon["client"]
    reponse = dire(tx, client, nouvelle_conversation(), "I want to talk to a real person")
    assert reponse["agent"] == "escalation"
    assert reponse["escalated"] is True
    ticket = tickets.get_ticket_for_customer(tx, client, reponse["ticket_id"])
    assert ticket["escalated"] is True
    assert ticket["status"] == "waiting_advisor"


def test_llm_qui_invente_est_remplace_par_le_modele(tx, echantillon):
    order_id, _ = echantillon["commandes"][0]
    reponse = dire(tx, echantillon["client"], nouvelle_conversation(),
                   f"Where is my order {order_id}?", FakeLLM("invente"))
    assert reponse["source"] == "template"
    assert "999.99" not in reponse["reply"]
    assert order_id in reponse["reply"]


def test_llm_en_panne_le_chatbot_repond_quand_meme(tx, echantillon):
    order_id, _ = echantillon["commandes"][0]
    reponse = dire(tx, echantillon["client"], nouvelle_conversation(),
                   f"Where is my order {order_id}?", FakeLLM("panne"))
    assert reponse["agent"] == "tracking"
    assert reponse["llm_available"] is False
    assert order_id in reponse["reply"]


def test_suivi_des_tickets(tx, echantillon):
    client, conversation = echantillon["client"], nouvelle_conversation()
    order_id, _ = echantillon["commandes"][0]
    reclamation = dire(tx, client, conversation, f"My order {order_id} arrived damaged")
    suivi = dire(tx, client, conversation, "Is there any update on my ticket?")
    assert suivi["agent"] == "complaints"
    assert f"#{reclamation['ticket_id']}" in suivi["reply"]


def test_deux_incomprehensions_transfert_a_un_humain(tx, echantillon):
    client, conversation = echantillon["client"], nouvelle_conversation()
    premiere = dire(tx, client, conversation, "blue banana keyboard")
    assert premiere["agent"] == "triage"
    assert premiere["escalated"] is False
    seconde = dire(tx, client, conversation, "purple elephant guitar")
    assert seconde["agent"] == "escalation"
    assert seconde["escalated"] is True


def test_politesse_ne_compte_pas_comme_incomprehension(tx, echantillon):
    client, conversation = echantillon["client"], nouvelle_conversation()
    dire(tx, client, conversation, "Hello!")
    reponse = dire(tx, client, conversation, "Thanks")
    assert reponse["agent"] == "triage"
    assert reponse["escalated"] is False


def test_memoire_separee_par_client(tx, echantillon):
    conversation = nouvelle_conversation()
    order_id, _ = echantillon["commandes"][0]
    dire(tx, echantillon["client"], conversation, f"Where is my order {order_id}?")
    autre_client = proprietaire(tx, echantillon["autre_commande"])
    reponse = dire(tx, autre_client, conversation, "Where is my order?")  # meme numero de conversation
    assert order_id not in reponse["reply"]


@pytest.fixture(autouse=True)
def client_sans_ticket(tx, echantillon):
    """Dans la transaction de test (annulee a la fin), le client part sans aucun ticket :
    les tickets crees a la main (chat, console) ne faussent pas les tests."""
    tx.execute("DELETE FROM tickets WHERE customer_unique_id = %s", (echantillon["client"],))

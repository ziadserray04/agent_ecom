"""Tests des routes /chat et /me/tickets (marques "db"), avec un faux LLM a la place d'Ollama."""
import pytest

from app.main import app, get_llm
from faux_llm import FakeLLM

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def faux_llm():
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    yield
    app.dependency_overrides.pop(get_llm, None)


@pytest.fixture(scope="module", autouse=True)
def nettoyage(db, schema_support):
    """Les tickets crees via l'API sont enregistres : on supprime ceux des tests a la fin."""
    yield
    db.execute("DELETE FROM tickets WHERE description LIKE '[pytest]%'")


def proprietaire(db, order_id: str) -> str:
    return db.execute(
        "SELECT c.customer_unique_id FROM orders o JOIN customers c ON c.customer_id = o.customer_id "
        "WHERE o.order_id = %s", (order_id,)).fetchone()[0]


def test_chat_sans_jeton(api):
    assert api.post("/chat", json={"message": "hello"}).status_code == 401


def test_chat_suivi_de_commande(api, entetes, echantillon):
    order_id, _ = echantillon["commandes"][0]
    reponse = api.post("/chat", json={"message": f"[pytest] Where is my order {order_id}?"},
                       headers=entetes)
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["agent"] == "tracking"
    assert order_id in corps["reply"]
    assert len(corps["conversation_id"]) == 32


def test_chat_reclamation_puis_tickets(api, entetes, echantillon):
    order_id, _ = echantillon["commandes"][0]
    reponse = api.post("/chat", json={"message": f"[pytest] My order {order_id} arrived damaged"},
                       headers=entetes)
    ticket_id = reponse.json()["ticket_id"]
    assert ticket_id
    liste = api.get("/me/tickets", headers=entetes).json()["tickets"]
    assert ticket_id in [ticket["ticket_id"] for ticket in liste]
    detail = api.get(f"/me/tickets/{ticket_id}", headers=entetes)
    assert detail.status_code == 200
    assert detail.json()["events"]


def test_ticket_d_un_autre_client_invisible(api, entetes, echantillon, db):
    order_id, _ = echantillon["commandes"][0]
    reponse = api.post("/chat", json={"message": f"[pytest] My order {order_id} arrived damaged"},
                       headers=entetes)
    ticket_id = reponse.json()["ticket_id"]
    autre_client = proprietaire(db, echantillon["autre_commande"])
    jeton = api.post("/auth/demo-login", json={"customer_unique_id": autre_client}).json()["access_token"]
    autre = api.get(f"/me/tickets/{ticket_id}", headers={"Authorization": f"Bearer {jeton}"})
    assert autre.status_code == 404


def test_conversation_id_mal_forme(api, entetes):
    reponse = api.post("/chat", json={"message": "hi", "conversation_id": "abc"}, headers=entetes)
    assert reponse.status_code == 422


def test_message_vide_refuse(api, entetes):
    assert api.post("/chat", json={"message": ""}, headers=entetes).status_code == 422

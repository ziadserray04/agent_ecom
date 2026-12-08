"""
Tests de la console conseiller (marques "db"), avec un faux LLM.
Ils utilisent un client dedie (le dernier par ordre alphabetique, que personne n'utilise
a la main) et suppriment a la fin les tickets dont la description commence par [pytest].
"""
import pytest

from app.config import get_settings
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
    yield
    db.execute("DELETE FROM tickets WHERE description LIKE '[pytest]%'")


@pytest.fixture(scope="module")
def client_test(db):
    return db.execute(
        "SELECT c.customer_unique_id, o.order_id FROM orders o "
        "JOIN customers c ON c.customer_id = o.customer_id "
        "ORDER BY c.customer_unique_id DESC LIMIT 1").fetchone()


@pytest.fixture(scope="module")
def entetes_client(api, client_test):
    reponse = api.post("/auth/demo-login", json={"customer_unique_id": client_test[0]})
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


@pytest.fixture(scope="module")
def entetes_conseiller(api):
    code = get_settings().advisor_code
    if len(code) < 8 or code.startswith("change_me"):
        pytest.skip("ADVISOR_CODE absent du .env : ajoute-le (etape 6.4)")
    reponse = api.post("/auth/advisor-login", json={"code": code})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


def test_mauvais_code_conseiller(api):
    assert api.post("/auth/advisor-login", json={"code": "mauvais-code"}).status_code in (401, 503)


def test_client_interdit_dans_la_console(api, entetes_client):
    assert api.get("/advisor/tickets", headers=entetes_client).status_code == 403


def test_conseiller_interdit_cote_client(api, entetes_conseiller):
    assert api.get("/me/orders", headers=entetes_conseiller).status_code == 403


def test_parcours_complet_de_transfert(api, entetes_client, entetes_conseiller):
    # 1. Le client demande un humain
    debut = api.post("/chat", json={"message": "[pytest] I want to talk to a real person"},
                     headers=entetes_client).json()
    ticket_id, conversation = debut["ticket_id"], debut["conversation_id"]
    assert debut["escalated"] is True
    # 2. La console le voit en attente
    attente = api.get("/advisor/tickets", params={"status": "waiting_advisor"},
                      headers=entetes_conseiller).json()["tickets"]
    assert ticket_id in [ticket["ticket_id"] for ticket in attente]
    # 3. Le conseiller lit la conversation et repond
    detail = api.get(f"/advisor/tickets/{ticket_id}", headers=entetes_conseiller).json()
    assert any(event["event_type"] == "conversation" for event in detail["events"])
    api.post(f"/advisor/tickets/{ticket_id}/reply", json={"message": "Hello, I am Sara."},
             headers=entetes_conseiller)
    # 4. Le client voit la reponse du conseiller
    vu = api.get(f"/me/tickets/{ticket_id}", headers=entetes_client).json()
    assert vu["status"] == "in_progress"
    assert vu["events"][-1]["message"] == "Hello, I am Sara."
    # 5. Le message suivant du client va au conseiller, pas aux agents
    suite = api.post("/chat", json={"message": "[pytest] Thank you Sara", "conversation_id": conversation},
                     headers=entetes_client).json()
    assert suite["intent"] == "handoff"
    # 6. Le conseiller resout le ticket
    fin = api.post(f"/advisor/tickets/{ticket_id}/status", json={"status": "resolved"},
                   headers=entetes_conseiller).json()
    assert fin["status"] == "resolved"


def test_remboursement_simule_valide_par_le_conseiller(api, entetes_client, entetes_conseiller, client_test):
    order_id = client_test[1]
    demande = api.post("/chat", json={"message": f"[pytest] I want a refund for order {order_id}"},
                       headers=entetes_client).json()
    ticket_id = demande["ticket_id"]
    detail = api.get(f"/advisor/tickets/{ticket_id}", headers=entetes_conseiller).json()
    assert detail["refund_status"] == "requested"
    assert detail["order"]["order_id"] == order_id
    valide = api.post(f"/advisor/tickets/{ticket_id}/refund", json={"approve": True},
                      headers=entetes_conseiller)
    assert valide.status_code == 200
    assert valide.json()["refund_status"] == "approved_simulated"
    encore = api.post(f"/advisor/tickets/{ticket_id}/refund", json={"approve": True},
                      headers=entetes_conseiller)
    assert encore.status_code == 409


def test_ticket_inexistant(api, entetes_conseiller):
    assert api.get("/advisor/tickets/999999999", headers=entetes_conseiller).status_code == 404


def test_statut_invalide_refuse(api, entetes_conseiller):
    reponse = api.post("/advisor/tickets/1/status", json={"status": "bad"}, headers=entetes_conseiller)
    assert reponse.status_code == 422

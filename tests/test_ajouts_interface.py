"""
Etape 7 - Tests des ajouts de l'interface : aide IA du conseiller, avis des clients, statistiques,
comparaison affichee sur la page "Our model".

Les premiers tests n'ont besoin de rien. Ceux marques "db" utilisent la base PostgreSQL (Docker).
"""
import json
from datetime import datetime

import pytest
from pydantic import ValidationError

from app import assist
from app.agents import classifier, writer
from app.schemas import FeedbackRequest

ID = "e481f51cbdc54678b7cc49136f2d6af7"


def ticket(categorie="late_delivery", message="My order is very late.", **autres):
    return {"ticket_id": 42, "order_id": ID, "category": categorie, "refund_status": "none", "refund_amount": None,
            "description": "description", "events": [
                {"author": "customer", "message": message},
                {"author": "agent", "message": "Ticket created (category: late_delivery, priority: normal)."},
            ], **autres}


COMMANDE = {"status": "delivered", "delivered_at": datetime(2018, 1, 12, 10), "estimated_delivery": datetime(2018, 1, 8),
            "is_late": True, "days_late": 4}


@pytest.fixture
def sans_redacteur(tmp_path, monkeypatch):
    monkeypatch.setattr(writer, "CHEMIN_REDACTEUR", tmp_path / "absent.joblib")


# ----------------------------------------------------------------------------- aide IA du conseiller
def test_dernier_message_du_client():
    t = ticket(message="first message")
    t["events"].append({"author": "customer", "message": "  second message  "})
    assert assist.dernier_message_client(t) == "second message"
    assert assist.dernier_message_client({"description": "only the description", "events": []}) == \
        "only the description"


def test_comprendre_regles_puis_notre_modele(monkeypatch):
    evident = assist.comprendre("My order arrived damaged")
    assert evident["understood_by"] == "rules" and evident["category"] == "damaged_product"
    monkeypatch.setattr(classifier, "predire", lambda message: ("complaint", 0.823))
    devine = assist.comprendre("hmm the thing i bought is not ok at all")
    assert devine == {"intent": "complaint", "category": "other", "confidence": 0.82, "understood_by": "model"}
    monkeypatch.setattr(classifier, "predire", lambda message: None)
    assert assist.comprendre("hmm")["understood_by"] is None


def test_brouillon_avec_les_faits_de_la_base(sans_redacteur):
    s = assist.suggestion(ticket(), COMMANDE)
    assert s["written_by"] == "template" and s["checked"] is True
    assert "#42" in s["draft"] and ID in s["draft"]
    assert "delivered on 12 January 2018" in s["draft"] and "4 day(s) after" in s["draft"]
    assert s["customer_message"] == "My order is very late."


def test_brouillon_remboursement_et_commande_annulee(sans_redacteur):
    remboursement = ticket("refund_request", "I want a refund", refund_status="requested", refund_amount=853.39)
    s = assist.suggestion(remboursement, COMMANDE)
    assert "R$ 853.39 is being reviewed" in s["draft"] and s["checked"] is True
    annulee = {"status": "canceled", "delivered_at": None, "estimated_delivery": datetime(2018, 9, 5),
               "is_late": None, "days_late": None}
    s = assist.suggestion(ticket("not_received"), annulee)
    assert "canceled" in s["draft"] and "estimated" not in s["draft"]


def test_brouillon_sans_commande(sans_redacteur):
    s = assist.suggestion({**ticket("human_request", "I need help"), "order_id": None}, None)
    assert "How can I help you today?" in s["draft"] and "order" not in s["draft"].split("#42")[1]


# ----------------------------------------------------------------------------- avis et comparaison
def test_avis_valide():
    FeedbackRequest(source="trained", helpful=True, reply="Thanks", conversation_id="a" * 32)
    with pytest.raises(ValidationError):
        FeedbackRequest(source="gpt", helpful=True, reply="Thanks")
    with pytest.raises(ValidationError):
        FeedbackRequest(source="llm", helpful=True, reply="Thanks", conversation_id="pas-un-id")


def test_comparaison_lue_depuis_le_fichier(tmp_path):
    chemin = tmp_path / "comparison_results.json"
    assert assist.comparaison(chemin) is None
    chemin.write_text(json.dumps({"questions": 9, "measures": {"trained": {"secondes": 0.2}}}), encoding="utf-8")
    assert assist.comparaison(chemin)["measures"]["trained"]["secondes"] == 0.2
    chemin.write_text("pas du json", encoding="utf-8")
    assert assist.comparaison(chemin) is None


# ----------------------------------------------------------------------------- base de donnees
@pytest.mark.db
def test_avis_enregistre_et_resume(tx):
    assist.enregistrer_avis(tx, "client-test", {"source": "trained", "helpful": True, "reply": "[pytest] ok"})
    assist.enregistrer_avis(tx, "client-test", {"source": "trained", "helpful": False, "reply": "[pytest] ko"})
    ligne = next(l for l in assist.resume_avis(tx) if l["source"] == "trained")
    assert ligne["up"] >= 1 and ligne["down"] >= 1 and ligne["total"] == ligne["up"] + ligne["down"]


@pytest.mark.db
def test_statistiques(tx):
    from app import tickets

    tickets.create_ticket(tx, "client-test", ID, "refund_request", "[pytest] refund", refund_amount=12.5)
    stats = assist.statistiques(tx)
    assert stats["total"] >= 1 and stats["refunds_pending"] >= 1 and stats["pending_amount"] >= 12.5
    assert stats["by_category"]["refund_request"] >= 1
    assert isinstance(stats["feedback"], list)


# ----------------------------------------------------------------------------- API
@pytest.fixture
def faux_llm():
    from app.main import app, get_llm
    from faux_llm import FakeLLM

    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    yield
    app.dependency_overrides.pop(get_llm, None)


@pytest.fixture(scope="module")
def nettoyage_api(db, schema_support):
    yield
    db.execute("DELETE FROM message_feedback WHERE reply LIKE '[pytest]%'")
    db.execute("DELETE FROM tickets WHERE description LIKE '[pytest]%'")


@pytest.fixture(scope="module")
def entetes_conseiller(api):
    from app.config import get_settings

    code = get_settings().advisor_code
    if len(code) < 8 or code.startswith("change_me"):
        pytest.skip("ADVISOR_CODE absent du .env")
    reponse = api.post("/auth/advisor-login", json={"code": code})
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


@pytest.mark.db
def test_api_avis_du_client(api, entetes, nettoyage_api):
    corps = {"source": "llm", "helpful": True, "reply": "[pytest] Your order was delivered.",
             "question": "Where is my order?", "agent": "tracking", "intent": "order_tracking"}
    assert api.post("/chat/feedback", json=corps).status_code == 401  # sans jeton
    assert api.post("/chat/feedback", headers=entetes, json=corps).status_code == 200
    assert api.post("/chat/feedback", headers=entetes, json={**corps, "source": "gpt"}).status_code == 422
    resume = api.get("/model/feedback").json()
    assert resume["available"] is True and any(s["source"] == "llm" for s in resume["sources"])


@pytest.mark.db
def test_api_aide_ia_et_statistiques(api, entetes, entetes_conseiller, echantillon, faux_llm, nettoyage_api):
    commande = echantillon["commandes"][0][0]
    chat = api.post("/chat", headers=entetes, json={"message": f"[pytest] my order {commande} arrived damaged"}).json()
    ticket_id = chat["ticket_id"]
    assert ticket_id
    aide = api.get(f"/advisor/tickets/{ticket_id}/suggestion", headers=entetes_conseiller)
    assert aide.status_code == 200, aide.text
    assert f"#{ticket_id}" in aide.json()["draft"] and aide.json()["checked"] is True
    assert api.get(f"/advisor/tickets/{ticket_id}/suggestion", headers=entetes).status_code == 403  # pas un client
    assert api.get("/advisor/tickets/999999999/suggestion", headers=entetes_conseiller).status_code == 404
    stats = api.get("/advisor/stats", headers=entetes_conseiller)
    assert stats.status_code == 200 and stats.json()["total"] >= 1
    assert api.get("/advisor/stats", headers=entetes).status_code == 403

"""
Etape 7 - Tests de la page "Our model" : /model/info et /model/predict.

Un tout petit modele est entraine dans un dossier temporaire : ni base, ni Ollama, ni vrai modele.
"""
import json

import pytest

from app.agents import classifier
from app.agents.explain import expliquer
from test_modele_intentions import EXEMPLES

pytest.importorskip("sklearn")


def entrainer(chemin, seuil):
    textes = [classifier.preparer(t) for phrases in EXEMPLES.values() for t in phrases]
    etiquettes = [intention for intention, phrases in EXEMPLES.items() for _ in phrases]
    pipeline = classifier.construire_pipeline(c=10.0).fit(textes, etiquettes)
    classifier.sauvegarder(pipeline, seuil, {"exemples": len(textes), "entraine_le": "2026-12-23T17:42:02",
                                             "c": 10.0}, chemin)
    return chemin


@pytest.fixture
def petit_modele(tmp_path, monkeypatch):
    chemin = entrainer(tmp_path / "intent_classifier.joblib", 0.3)
    (tmp_path / "intent_metrics.json").write_text(json.dumps({"ms_par_message_modele": 3.3}), encoding="utf-8")
    monkeypatch.setattr(classifier, "CHEMIN_MODELE", chemin)
    monkeypatch.setenv("INTENT_MODEL_ENABLED", "true")
    return chemin


def test_toutes_les_probabilites(petit_modele):
    analyse = classifier.analyser("where is my package i ordered last week")
    assert analyse["available"] and analyse["threshold"] == 0.3
    assert set(analyse["probabilities"]) == set(classifier.INTENTIONS)
    assert abs(sum(analyse["probabilities"].values()) - 1) < 0.01


def test_les_regles_passent_en_premier(petit_modele):
    resultat = expliquer("Where is my order?")
    assert (resultat["decision"], resultat["decision_intent"]) == ("rules", "order_tracking")
    probabilites = [p["probability"] for p in resultat["probabilities"]]
    assert probabilites == sorted(probabilites, reverse=True)  # du plus probable au moins probable


def test_le_modele_repond_seul_quand_il_est_sur(petit_modele):
    resultat = expliquer("thanks for the quick answer have a nice day")
    assert (resultat["decision"], resultat["decision_intent"]) == ("model", "other")
    assert "confident" in resultat["reason"]


def test_le_modele_hesite_donc_le_llm_decide(tmp_path, monkeypatch):
    monkeypatch.setattr(classifier, "CHEMIN_MODELE", entrainer(tmp_path / "exigeant.joblib", 0.999))
    monkeypatch.setenv("INTENT_MODEL_ENABLED", "true")
    resultat = expliquer("thanks for the quick answer have a nice day")
    assert resultat["decision"] == "llm" and "hesitates" in resultat["reason"]


def test_sans_modele_entraine(tmp_path, monkeypatch):
    monkeypatch.setattr(classifier, "CHEMIN_MODELE", tmp_path / "absent.joblib")
    assert classifier.fiche() == {"available": False}
    resultat = expliquer("thanks for the quick answer have a nice day")
    assert resultat["available"] is False and resultat["decision"] == "llm"


def test_fiche_du_modele(petit_modele):
    fiche = classifier.fiche()
    assert fiche["available"] and fiche["examples"] == 30 and fiche["threshold"] == 0.3
    assert fiche["metrics"] == {"ms_par_message_modele": 3.3}


def test_api_de_la_page(petit_modele):
    pytest.importorskip("fastapi.testclient")
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    reponse = client.post("/model/predict", json={"message": "thanks for the quick answer have a nice day"})
    assert reponse.status_code == 200
    assert reponse.json()["decision"] == "model" and len(reponse.json()["probabilities"]) == 5
    assert client.post("/model/predict", json={"message": ""}).status_code == 422
    info = client.get("/model/info")
    assert info.status_code == 200 and info.json()["available"] is True

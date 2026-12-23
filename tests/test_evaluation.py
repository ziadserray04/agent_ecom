"""Etape 7 - Tests du script d'evaluation (sans Ollama ni Ragas : seulement les parties simples)."""
import gzip
import json

import pytest

from evaluate_ragas import (DOSSIER_TWITTER, agent_correct, est_message_client, moyenne, nettoyer_tweet,
                            phrase_commande, phrase_ticket, rapport_markdown, resume, tweets_clients)


def tweet(texte, inbound="True"):
    return {"inbound": inbound, "text": texte}


def test_nettoyer_tweet_enleve_pseudos_et_liens():
    texte = "@AmazonHelp my order never arrived https://t.co/abc [URL]  please   help"
    assert nettoyer_tweet(texte) == "my order never arrived please help"


@pytest.mark.parametrize("donnees, attendu", [
    (tweet("@shop where is my package? it should have arrived last week"), True),
    (tweet("@115749 Your order has been shipped and will arrive soon", inbound="False"), False),
    (tweet("@shop I love your new advertising campaign, great music"), False),
    (tweet("@shop order?"), False),
    (tweet("@shop ou est mon colis commande depuis deux semaines? \u00e7a \u00e9nerve \u00e0 la fin \u00e9t\u00e9"), False),
])
def test_message_client(donnees, attendu):
    assert est_message_client(donnees) is attendu


def test_tweets_clients_deterministe_et_seulement_clients(tmp_path):
    chemin = tmp_path / "test.jsonl.gz"
    lignes = [tweet(f"@shop my order number {i} has not arrived yet, can you check?") for i in range(20)]
    lignes.append(tweet("@115749 We are sorry, your refund is on its way", inbound="False"))
    with gzip.open(chemin, "wt", encoding="utf-8") as fichier:
        fichier.write("\n".join(json.dumps(l) for l in lignes))
    premier, second = tweets_clients(chemin, 5), tweets_clients(chemin, 5)
    assert premier == second and len(premier) == 5
    assert all("refund is on its way" not in t for t in premier)


@pytest.mark.skipif(not (DOSSIER_TWITTER / "test.jsonl.gz").exists(), reason="donnees Twitter absentes")
def test_vraies_donnees_twitter():
    messages = tweets_clients(DOSSIER_TWITTER / "test.jsonl.gz", 8)
    assert len(messages) == 8
    assert all("@" not in m and 25 <= len(m) <= 280 for m in messages)


def test_agent_correct():
    assert agent_correct("tracking", ("tracking",)) is True
    assert agent_correct("triage", ("complaints", "escalation")) is False
    assert agent_correct("triage", None) is None


def test_moyenne_ignore_les_notes_manquantes():
    assert moyenne([1.0, float("nan"), None, 0.5]) == 0.75
    assert moyenne([None, float("nan")]) is None


def test_resume_et_rapport():
    lignes = [
        {"agent_ok": True, "source": "llm", "sans_invention": True, "secondes": 2.0, "faithfulness": 1.0},
        {"agent_ok": False, "source": "template", "sans_invention": True, "secondes": 4.0, "faithfulness": None},
        {"agent_ok": None, "source": "template", "sans_invention": False, "secondes": 6.0, "faithfulness": 0.5},
    ]
    r = resume(lignes, ["faithfulness"])
    assert r["routage"] == 0.5 and r["temps_moyen"] == 4.0 and r["ragas"]["faithfulness"] == 0.75
    assert r["ragas_non_notes"]["faithfulness"] == 1
    texte = rapport_markdown({"date": "2026-12-11", "modele": "m", "juge": "m", "ragas_version": "0.4.4",
                              "metriques": ["faithfulness"]}, {"Total": r})
    assert "Bon agent choisi | 50 %" in texte
    assert "0.75 (1 non notees)" in texte


def test_faits_en_phrases_lisibles():
    faits = {"order_id": "a" * 32, "status": "shipped", "status_message": "on its way",
             "purchase_date": "2017-11-08", "handed_to_carrier_date": "2017-11-10",
             "estimated_delivery_date": "2017-11-24", "delivered_date": None, "is_late": True,
             "days_late": 327, "number_of_items": 1, "order_total": 89.9}
    texte = phrase_commande(faits, "2018-10-17")
    assert "327 days late" in texte and "not been delivered" in texte and "R$ 89.90" in texte
    assert "{" not in texte  # du texte, pas du JSON
    ticket = phrase_ticket({"ticket_id": 131, "order_id": "a" * 32, "category": "late_delivery",
                            "status": "waiting_advisor", "priority": "high", "refund_status": "none"})
    assert "Ticket #131" in ticket and "late delivery" in ticket and "human advisor" in ticket

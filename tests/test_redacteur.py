"""
Etape 7 - Tests de la partie 2 de notre modele (le redacteur) et de la comparaison avec Qwen.

Les tests entrainent un tout petit redacteur sur des paires d'exemple (dossier temporaire) :
ils ne dependent ni du vrai modele, ni d'Ollama. Seuls les tests de l'API (a la fin) utilisent la base.
"""
import gzip
import json

import pytest

from app.agents import classifier, templates, writer
from app.agents.guard import verifier
from app.agents.trained import TrainedModel

pytest.importorskip("sklearn")

ID = "e481f51cbdc54678b7cc49136f2d6af7"

PAIRES = {
    ("order_tracking", "none"): (
        ["where is my order", "can you track my package", "when will my parcel arrive", "status of my delivery"],
        ["Thanks for reaching out to us!", "Happy to help you with that.", "Thanks for reaching out to us!"],
    ),
    ("complaint", "late_delivery"): (
        ["my order is so late", "my package is delayed again", "delivery late for two weeks", "still waiting, so late"],
        ["Sorry to hear about the delay with your delivery!", "So sorry your order is running late.",
         "Sorry to hear about the delay with your delivery!"],
    ),
    ("complaint", "damaged_product"): (
        ["my order arrived broken", "the item came damaged", "box crushed and item broken", "product is damaged"],
        ["I am really sorry the item arrived in that condition.", "Oh no, that is not the experience we want for you!",
         "I am really sorry the item arrived in that condition."],
    ),
}


def donnees(repetitions: int = 8):
    messages, intentions, categories, reponses = [], [], [], []
    for (intention, categorie), (clients, phrases) in PAIRES.items():
        for n in range(repetitions):
            for i, client in enumerate(clients):
                messages.append(f"{client} {n}")
                intentions.append(intention)
                categories.append(categorie)
                reponses.append(phrases[(i + n) % len(phrases)])
    return messages, intentions, categories, reponses


@pytest.fixture
def redacteur(tmp_path, monkeypatch):
    """Petit redacteur entraine et enregistre dans un dossier temporaire, puis active."""
    modele = writer.entrainer(*donnees(), k=4)
    chemin = tmp_path / "response_writer.joblib"
    writer.sauvegarder(modele, {"essai": True}, chemin)
    monkeypatch.setattr(writer, "CHEMIN_REDACTEUR", chemin)
    monkeypatch.setenv("INTENT_MODEL_ENABLED", "true")
    yield chemin
    writer._charger.cache_clear()


# ----------------------------------------------------------------------------- nettoyage des reponses
@pytest.mark.parametrize("brute, attendue", [
    ("@AmazonHelp Hi Sam, sorry to hear about the delay with your delivery! ^AB",
     "Sorry to hear about the delay with your delivery!"),
    ("@u I apologize for the inconvenience. -KC", "I apologize for the inconvenience."),
])
def test_phrase_propre_garde_une_phrase_generique(brute, attendue):
    assert writer.phrase_propre(brute) == attendue


@pytest.mark.parametrize("brute", [
    "@u Please DM us your order number.",                      # renvoie vers un message prive
    "@u Your order will arrive in 3 days.",                     # chiffre + promesse
    "@u We can refund you, please follow the link.",            # remboursement + lien
    "@u Did you try to restart the app?",                        # question
    "@u Amazon is sorry about this delay, we are looking.",     # nom de marque
    "@u ok",                                                    # trop court
])
def test_phrase_propre_refuse_les_phrases_risquees(brute):
    assert writer.phrase_propre(brute) is None


def test_phrase_de_retard_refusee_si_la_commande_est_a_l_heure():
    phrase = "Sorry to hear about the delay with your delivery!"
    a_l_heure = {"is_late": False, "delivered_date": "2017-10-10"}
    assert not writer.compatible(phrase, "order_tracking", "none", a_l_heure)
    assert writer.compatible(phrase, "order_tracking", "none", {"is_late": True, "delivered_date": None})
    assert not writer.compatible(phrase, "complaint", "damaged_product", {})
    assert writer.compatible(phrase, "complaint", "late_delivery", {})
    livree_a_l_heure = {"status": "delivered", "is_late": False, "delivered_date": "2018-08-07"}
    assert not writer.compatible("I'm sorry for the delay.", "complaint", "not_received", livree_a_l_heure)
    assert writer.compatible("I'm sorry for the delay.", "complaint", "not_received", {"order_status": "shipped"})
    annulee = {"status": "canceled", "is_late": None, "delivered_date": None}
    assert not writer.compatible("I'm sorry for the delay.", "order_tracking", "none", annulee)
    assert writer.compatible("I'm sorry for the trouble.", "order_tracking", "none", annulee)


def test_pas_d_excuses_quand_tout_va_bien():
    excuse = "Sorry to hear about this! That is not the experience we want for you."
    a_l_heure = {"status": "delivered", "is_late": False, "delivered_date": "2017-10-10"}
    assert not writer.compatible(excuse, "order_tracking", "none", a_l_heure)
    assert writer.compatible(excuse, "order_tracking", "none", {"status": "canceled", "is_late": None})
    assert writer.compatible("Thanks for reaching out to us!", "order_tracking", "none", a_l_heure)
    assert writer.compatible(excuse, "complaint", "damaged_product", {})


def test_suivi_commande_annulee_et_dates_lisibles():
    annulee = {"order_id": ID, "status": "canceled", "status_message": "Your order has been canceled.",
               "estimated_delivery_date": "2018-09-05", "delivered_date": None, "is_late": None}
    texte = templates.tracking(annulee)
    assert "estimated" not in texte  # pas de date de livraison pour une commande annulee
    livree = {"order_id": ID, "status": "delivered", "status_message": "Your order has been delivered.",
              "estimated_delivery_date": "2018-09-05", "delivered_date": "2018-09-15", "is_late": True,
              "days_late": 10}
    texte = templates.tracking(livree)
    assert "15 September 2018" in texte and "(5 September 2018)" in texte
    assert verifier(texte, livree) == (True, [])


# ----------------------------------------------------------------------------- entrainement et choix
def test_le_redacteur_choisit_une_phrase_adaptee(redacteur):
    phrase, confiance = writer.rediger("my parcel is broken and damaged", "complaint", "damaged_product")
    assert phrase in PAIRES[("complaint", "damaged_product")][1]
    assert 0 < confiance <= 1
    phrase, _ = writer.rediger("my order is late again", "complaint", "late_delivery")
    assert phrase in PAIRES[("complaint", "late_delivery")][1]


def test_redacteur_absent_ou_desactive(redacteur, tmp_path, monkeypatch):
    assert writer.rediger("where is my order", "order_tracking", chemin=tmp_path / "absent.joblib") is None
    monkeypatch.setenv("INTENT_MODEL_ENABLED", "false")
    assert writer.rediger("where is my order", "order_tracking") is None


def test_mesures_de_comparaison():
    assert writer.f1_mots("sorry for the delay", "sorry for the delay") == 1.0
    assert writer.f1_mots("thanks a lot", "sorry for the delay") == 0.0
    assert 0 < writer.rouge_l("sorry about the delay", "so sorry for the delay") < 1


# ----------------------------------------------------------------------------- preparation des paires
def test_preparer_paires_relie_client_et_conseiller(tmp_path, monkeypatch):
    import preparer_paires

    tweets = [
        {"tweet_id": "1", "inbound": "True", "text": "@Shop my order arrived damaged", "in_response_to_tweet_id": ""},
        {"tweet_id": "2", "inbound": "False", "text": "@u I am really sorry the item arrived in that condition. ^AB",
         "in_response_to_tweet_id": "1.0"},
        {"tweet_id": "3", "inbound": "False", "text": "@u A second answer to the same tweet.",
         "in_response_to_tweet_id": "1"},
        {"tweet_id": "4", "inbound": "True", "text": "@Shop where is my order, it has not arrived", "in_response_to_tweet_id": ""},
        {"tweet_id": "5", "inbound": "False", "text": "@u Please DM us your order number.",
         "in_response_to_tweet_id": "4"},
    ]
    with gzip.open(tmp_path / "train.jsonl.gz", "wt", encoding="utf-8") as fichier:
        for tweet in tweets:
            fichier.write(json.dumps(tweet) + "\n")
    monkeypatch.setattr(preparer_paires, "DOSSIER_TWITTER", tmp_path)
    gardees, stats = preparer_paires.paires("train", 100)
    assert gardees == [{"tweet_id": "1", "client": "my order arrived damaged",
                        "reponse": "I am really sorry the item arrived in that condition."}]
    assert stats["reponses_trouvees"] == 2 and stats["reponses_propres"] == 1


# ----------------------------------------------------------------------------- moteur "notre modele"
def test_notre_moteur_comprend_sans_llm():
    decision = TrainedModel().classify("Where is my order?", [])
    assert decision.intent == "order_tracking"
    assert decision.source == "rules"


def test_notre_moteur_redige_et_passe_le_garde_fou(redacteur):
    faits = {"order_id": ID, "status": "shipped", "status_message": "Your order is on its way.",
             "purchase_date": "2018-07-20", "estimated_delivery_date": "2018-08-13", "delivered_date": None,
             "is_late": True, "days_late": 9, "number_of_items": 1, "order_total": 38.71}
    texte = TrainedModel().write("task", faits, "my order is so late")
    assert texte.endswith(templates.tracking(faits))
    assert verifier(texte, faits) == (True, [])

    plainte = {"order_id": ID, "problem": templates.CATEGORY_LABELS["damaged_product"], "new_ticket": True,
               "ticket_id": 12, "ticket_status": "open", "refund_requested_amount": None}
    texte = TrainedModel().write("task", plainte, "my order arrived damaged")
    assert texte.split(" I have opened")[0] in PAIRES[("complaint", "damaged_product")][1]
    assert verifier(texte, plainte) == (True, [])


def test_notre_moteur_sans_redacteur_rend_la_main_au_template(tmp_path, monkeypatch):
    monkeypatch.setattr(writer, "CHEMIN_REDACTEUR", tmp_path / "absent.joblib")
    texte = TrainedModel().write("task", {"order_id": ID, "status_message": "Your order is on its way."}, "where")
    assert texte == ""
    assert verifier(texte, {})[0] is False  # -> le graphe envoie le template (source "template")


# ----------------------------------------------------------------------------- API (base PostgreSQL)
@pytest.fixture
def faux_moteurs(monkeypatch):
    from app import main
    from faux_llm import FakeLLM

    monkeypatch.setattr(main, "moteur", lambda nom: FakeLLM())


@pytest.mark.db
def test_comparaison_sans_rien_enregistrer(api, entetes, faux_moteurs, compter, echantillon, schema_support):
    commande = echantillon["commandes"][0][0]
    avant = compter("SELECT count(*) FROM tickets")
    reponse = api.post("/chat/compare", headers=entetes,
                       json={"message": f"[pytest] my order {commande} arrived damaged"})
    assert reponse.status_code == 200, reponse.text
    donnees_api = reponse.json()
    for nom in ("trained", "qwen"):
        assert donnees_api[nom]["reply"]
        assert donnees_api[nom]["seconds"] >= 0
    assert compter("SELECT count(*) FROM tickets") == avant  # la comparaison est annulee (rollback)


@pytest.mark.db
def test_comparaison_garde_la_commande_de_la_conversation(api, entetes, faux_moteurs, echantillon):
    commande = echantillon["commandes"][0][0]
    reponse = api.post("/chat/compare", headers=entetes, json={"message": "Where is my order?", "order_id": commande})
    assert reponse.status_code == 200, reponse.text
    assert all(commande in reponse.json()[nom]["reply"] for nom in ("trained", "qwen"))
    mauvais = api.post("/chat/compare", headers=entetes, json={"message": "Where is my order?", "order_id": "pas-un-id"})
    assert mauvais.status_code == 422


@pytest.mark.db
def test_comparaison_sans_jeton(api):
    assert api.post("/chat/compare", json={"message": "Where is my order?"}).status_code == 401


# ----------------------------------------------------------------------------- rapport de comparaison
def test_rapport_de_comparaison_et_notes_humaines(tmp_path, monkeypatch, capsys):
    import comparer_modeles as cm

    def ligne(reponse, source, agent_ok, secondes):
        return {"jeu": "Olist", "question": "Where is my order?", "reponse": reponse, "agent": "tracking",
                "agent_ok": agent_ok, "source": source, "sans_invention": True, "secondes": secondes}

    lignes = {"trained": [ligne("Thanks for reaching out to us! Order delivered.", "trained", True, 0.1)],
              "qwen": [ligne("Your order was delivered.", "llm", True, 12.0)]}
    resultats = {nom: cm.mesures(nom, lignes[nom], []) for nom in lignes}
    assert resultats["trained"]["redige_par_le_moteur"] == 1.0 and resultats["qwen"]["secondes"] == 12.0
    texte = cm.rapport({"date": "2026-12-24", "questions": 1, "qwen": "qwen3.5:4b"}, resultats, [], lignes)
    assert "Notre modele entraine" in texte and "Qwen (pre-entraine)" in texte and "12.0" in texte

    chemin = tmp_path / "comparaison.csv"
    chemin.write_text("jeu;question;reponse_trained;reponse_qwen;secondes_trained;secondes_qwen;note_trained;"
                      "note_qwen\nOlist;q;a;b;0.1;12;4;5\nOlist;q2;a;b;0.1;12;3,5;\n", encoding="utf-8-sig")
    monkeypatch.setattr(cm, "CSV_NOTES", chemin)
    assert cm.lire_notes() == 0
    sortie = capsys.readouterr().out
    assert "3.75 / 5 sur 2" in sortie and "5.00 / 5 sur 1" in sortie


def test_fiche_du_redacteur_pour_la_page_modele(redacteur):
    assert writer.fiche() == {"available": True}  # pas encore de fichier de resultats
    redacteur.with_name("response_writer_metrics.json").write_text(json.dumps({
        "date": "2026-12-24T10:00:00", "k": 4, "paires_entrainement": 96, "paires_test": 12,
        "ms_par_reponse": 0.5, "test": {"notre_redacteur": {"f1_mots": 0.5, "rouge_l": 0.48}},
        "types": ["Thanks for reaching out to us!"], "exemples": [{"client": "a", "conseiller": "b",
                                                                    "notre_redacteur": "c"}]}), encoding="utf-8")
    fiche = writer.fiche()
    assert fiche["types"] == 4 and fiche["pairs"] == 96 and fiche["test"]["notre_redacteur"]["f1_mots"] == 0.5
    assert fiche["type_examples"] == ["Thanks for reaching out to us!"] and len(fiche["examples"]) == 1


def test_phrases_hors_sujet_refusees():
    assert writer.phrase_propre("@u Our Twitter page is visible to public.") is None
    assert writer.phrase_propre("@u Please send us a photo of the item.") is None
    phrase = "Sorry to hear about this! That is not the experience we want for you."
    assert writer.phrase_propre(phrase) == phrase  # une phrase deja propre ne change pas


# ----------------------------------------------------------------------------- chat hybride (base)
class FauxHybride:
    """Comme le chat : 'hybrid' = notre modele ecrit les cas clairs. source = qui a compris le message."""

    hybrid = True

    def __init__(self, source: str) -> None:
        from faux_llm import FakeLLM

        self.source, self.faux = source, FakeLLM()

    def classify(self, message, history):
        from app.agents.llm import TriageDecision

        return TriageDecision(**self.faux.classify(message, history).model_dump(), source=self.source)

    def write(self, task, facts, message):
        return self.faux.write(task, facts, message)


@pytest.mark.db
def test_chat_hybride_notre_modele_ecrit_les_cas_clairs(tx, echantillon, redacteur):
    import uuid

    from app.agents.graph import run_turn

    order_id = echantillon["commandes"][0][0]
    clair = run_turn(tx, FauxHybride("rules"), echantillon["client"], uuid.uuid4().hex,
                     f"Where is my order {order_id}?")
    assert clair["source"] == "trained" and order_id in clair["reply"]
    difficile = run_turn(tx, FauxHybride("llm"), echantillon["client"], uuid.uuid4().hex,
                         f"Where is my order {order_id}?")
    assert difficile["source"] == "llm"  # compris par Qwen : c'est Qwen qui ecrit


@pytest.mark.db
def test_chat_hybride_sans_redacteur_qwen_ecrit(tx, echantillon, tmp_path, monkeypatch):
    import uuid

    from app.agents.graph import run_turn

    monkeypatch.setattr(writer, "CHEMIN_REDACTEUR", tmp_path / "absent.joblib")
    order_id = echantillon["commandes"][0][0]
    r = run_turn(tx, FauxHybride("rules"), echantillon["client"], uuid.uuid4().hex,
                 f"Where is my order {order_id}?")
    assert r["source"] == "llm"

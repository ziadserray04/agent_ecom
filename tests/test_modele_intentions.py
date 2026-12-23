"""
Etape 7 - Tests du modele d'intentions entraine par l'equipe (scikit-learn).

Les tests entrainent un tout petit modele sur des phrases d'exemple (dans un dossier temporaire) :
ils ne dependent ni du vrai modele, ni d'Ollama, ni de la base.
"""
import gzip
import json

import pytest

from app.agents import classifier, llm
from app.agents.llm import TriageDecision, TriageResult

pytest.importorskip("sklearn")

EXEMPLES = {
    "order_tracking": [
        "where is my package i ordered last week", "when will my order arrive at my home",
        "my parcel tracking has not updated for days", "can you tell me the status of my delivery",
        "has my order shipped yet or not", "i want to know when my package will be delivered",
    ],
    "complaint": [
        "my order arrived broken and damaged", "you sent me the wrong item again",
        "the package never arrived and it is very late", "i want my money back this product is defective",
        "the box was crushed and the item is broken", "my delivery is two weeks late this is unacceptable",
    ],
    "ticket_status": [
        "any update on my ticket from yesterday", "what is the status of my complaint ticket",
        "i opened a ticket and nobody answered my ticket", "is there news about my claim ticket",
        "please give me an update on my open ticket", "my complaint ticket has no update yet",
    ],
    "human_handoff": [
        "i want to talk to a real person please", "let me speak to someone from your team",
        "can a person call me i need to talk to someone", "put me through to a real person now",
        "i need to speak with someone not a bot", "please let a real person talk to me",
    ],
    "other": [
        "thank you so much for the great service", "what time do your stores open on sunday",
        "i love your new app design thank you", "do you have this jacket in blue color",
        "thanks for the quick answer have a nice day", "what are your store opening hours on sunday",
    ],
}


@pytest.fixture
def modele(tmp_path, monkeypatch):
    """Entraine un petit modele, l'enregistre dans un dossier temporaire et l'active."""
    textes = [classifier.preparer(t) for phrases in EXEMPLES.values() for t in phrases]
    etiquettes = [intention for intention, phrases in EXEMPLES.items() for _ in phrases]
    pipeline = classifier.construire_pipeline(c=10.0).fit(textes, etiquettes)
    chemin = tmp_path / "intent_classifier.joblib"
    classifier.sauvegarder(pipeline, 0.3, {"exemples": len(textes)}, chemin)
    monkeypatch.setattr(classifier, "CHEMIN_MODELE", chemin)
    monkeypatch.setenv("INTENT_MODEL_ENABLED", "true")
    return chemin


def test_preparation_du_texte():
    texte = "@AmazonHelp my order 53cdb2fc8bc7dce0b6741e2150273451 is 3 days late https://t.co/abc"
    assert classifier.preparer(texte) == "my order orderid is 0 days late"


def test_le_modele_reconnait_les_intentions(modele):
    assert classifier.predire("where is my package, i ordered it last week")[0] == "order_tracking"
    assert classifier.predire("I want to talk to a real person please")[0] == "human_handoff"
    assert classifier.predire("thank you for the quick answer")[0] == "other"


def test_seuil_de_confiance(modele, tmp_path):
    pipeline = classifier._charger(str(modele))["pipeline"]
    exigeant = tmp_path / "exigeant.joblib"
    classifier.sauvegarder(pipeline, 0.999, {}, exigeant)
    assert classifier.predire("where is my package please", exigeant) is not None
    assert classifier.deviner("where is my package please", exigeant) is None  # pas assez sur


def test_message_trop_court_ou_modele_absent(modele, tmp_path, monkeypatch):
    assert classifier.predire("yes") is None  # depend du contexte : on laisse le LLM
    assert classifier.predire("where is my package", tmp_path / "absent.joblib") is None
    monkeypatch.setenv("INTENT_MODEL_ENABLED", "false")
    assert classifier.predire("where is my package please") is None


def test_categorie_de_reclamation(monkeypatch):
    monkeypatch.setattr(classifier, "deviner", lambda message, chemin=None: ("complaint", 0.9))
    decision = llm.deviner_avec_modele("my order arrived damaged")
    assert (decision.intent, decision.complaint_category, decision.source) == ("complaint", "damaged_product", "model")
    # Sans mot-cle de categorie : le LLM choisira ; s'il est en panne, categorie "other".
    assert llm.deviner_avec_modele("this purchase is a disaster") is None
    assert llm.deviner_avec_modele("this purchase is a disaster", exiger_categorie=False).complaint_category == "other"


class FauxClassifieurLLM:
    def __init__(self):
        self.appels = 0

    def invoke(self, messages):
        self.appels += 1
        return TriageResult(intent="other")


def ollama_sans_reseau():
    """OllamaLLM sans connexion : seul le classement est teste."""
    instance = llm.OllamaLLM.__new__(llm.OllamaLLM)
    instance._classifier = FauxClassifieurLLM()
    return instance


def test_ordre_regles_puis_modele_puis_llm(monkeypatch):
    instance = ollama_sans_reseau()
    evident = instance.classify("Where is my order?", [])
    assert isinstance(evident, TriageDecision) and evident.source == "rules"

    monkeypatch.setattr(classifier, "deviner", lambda message, chemin=None: ("order_tracking", 0.93))
    devine = instance.classify("hmm can you check the thing i bought", [])
    assert (devine.intent, devine.source, devine.confidence) == ("order_tracking", "model", 0.93)
    assert instance._classifier.appels == 0  # le LLM n'a pas ete appele

    monkeypatch.setattr(classifier, "deviner", lambda message, chemin=None: None)
    incertain = instance.classify("hmm can you check the thing i bought", [])
    assert incertain.source == "llm" and instance._classifier.appels == 1


def test_selection_des_tweets_de_clients(tmp_path, monkeypatch):
    import annoter_tweets

    dossier = tmp_path / "twitter"
    dossier.mkdir()
    with gzip.open(dossier / "test.jsonl.gz", "wt", encoding="utf-8") as fichier:
        for i in range(300):
            texte = f"@Brand my order number {i} has not arrived yet" if i % 2 else f"@Brand hello there friend {i}"
            fichier.write(json.dumps({"tweet_id": str(i), "inbound": "True" if i % 3 else "False",
                                      "text": texte}) + "\n")
    monkeypatch.setattr(annoter_tweets, "DOSSIER_TWITTER", dossier)
    choix = annoter_tweets.selectionner("test", 20)
    assert len(choix) == 20
    assert all(int(t["tweet_id"]) % 3 for t in choix)  # seulement des messages de clients
    assert all("@" not in t["texte"] for t in choix)
    assert sum("order" in t["texte"] for t in choix) == 14  # 70 % parlent de commande
    assert choix == annoter_tweets.selectionner("test", 20)  # toujours le meme tirage

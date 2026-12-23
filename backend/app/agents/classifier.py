"""
Etape 7 - Classifieur d'intentions ENTRAINE PAR L'EQUIPE (scikit-learn).

Il a appris, sur des tweets de clients (jeu Twitter, partie "train"), a reconnaitre
ce que veut un client : suivi de commande, reclamation, suivi de ticket, demande d'humain, autre.

Dans l'agent Tri, l'ordre est :  regles evidentes  ->  CE MODELE  ->  LLM (Ollama).
Le modele repond en quelques millisecondes ; s'il n'est pas assez sur de lui, on demande au LLM.
Si le fichier du modele n'existe pas (pas encore entraine), tout marche comme avant.

Entrainement :  python scripts/annoter_tweets.py  puis  python scripts/entrainer_modele.py
"""
import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path

CHEMIN_MODELE = Path(__file__).resolve().parents[3] / "models" / "intent_classifier.joblib"
INTENTIONS = ["order_tracking", "complaint", "ticket_status", "human_handoff", "other"]
MOTS_MINIMUM = 3  # message trop court ("yes", "the first one") : il depend du contexte, on laisse le LLM


def preparer(texte: str) -> str:
    """Meme nettoyage a l'entrainement et en production : pseudos, liens, identifiants, chiffres."""
    texte = re.sub(r"@\w+", " ", texte)
    texte = re.sub(r"https?://\S+|\[URL\]", " ", texte)
    texte = re.sub(r"\b[0-9a-f]{32}\b", " orderid ", texte, flags=re.IGNORECASE)
    texte = re.sub(r"\d+", " 0 ", texte)
    return re.sub(r"\s+", " ", texte).strip().lower()


def construire_pipeline(c: float = 1.0):
    """TF-IDF sur les mots (1-2 mots) et sur les lettres (3-5 lettres), puis regression logistique."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    textes = FeatureUnion([
        ("mots", TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("lettres", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
    ])
    modele = LogisticRegression(C=c, max_iter=3000, class_weight="balanced")
    return Pipeline([("textes", textes), ("modele", modele)])


def sauvegarder(pipeline, seuil: float, infos: dict, chemin: Path = CHEMIN_MODELE) -> None:
    import joblib
    import sklearn

    chemin.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipeline, "seuil": seuil, "sklearn": sklearn.__version__, **infos}, chemin)
    _charger.cache_clear()


def actif() -> bool:
    return os.getenv("INTENT_MODEL_ENABLED", "true").strip().lower() not in ("0", "false", "no", "non")


@lru_cache(maxsize=4)
def _charger(chemin: str):
    """Charge le modele une seule fois. Fichier joblib = NOTRE fichier uniquement (jamais un fichier recu)."""
    import joblib

    return joblib.load(chemin)


def predire(message: str, chemin: Path | None = None) -> tuple[str, float] | None:
    """-> (intention, probabilite), ou None si le modele est absent, desactive ou le message trop court."""
    chemin = chemin or CHEMIN_MODELE
    if not actif() or not chemin.exists():
        return None
    texte = preparer(message)
    if len(texte.split()) < MOTS_MINIMUM:
        return None
    try:
        modele = _charger(str(chemin))
        probabilites = modele["pipeline"].predict_proba([texte])[0]
    except Exception:  # scikit-learn absent ou fichier abime : on continue sans le modele
        return None
    meilleur = int(probabilites.argmax())
    return str(modele["pipeline"].classes_[meilleur]), float(probabilites[meilleur])


def deviner(message: str, chemin: Path | None = None) -> tuple[str, float] | None:
    """Comme predire, mais seulement si le modele est assez sur de lui (seuil choisi a l'entrainement)."""
    chemin = chemin or CHEMIN_MODELE
    resultat = predire(message, chemin)
    if resultat is None:
        return None
    seuil = _charger(str(chemin)).get("seuil", 0.6)
    return resultat if resultat[1] >= seuil else None


def analyser(message: str, chemin: Path | None = None) -> dict:
    """Toutes les probabilites, meme sous le seuil (page "Our model" de l'interface)."""
    chemin = chemin or CHEMIN_MODELE
    if not actif() or not chemin.exists():
        return {"available": False}
    texte = preparer(message)
    try:
        modele = _charger(str(chemin))
        depart = time.perf_counter()
        probabilites = modele["pipeline"].predict_proba([texte])[0]
        duree = (time.perf_counter() - depart) * 1000
    except Exception:
        return {"available": False}
    classes = [str(c) for c in modele["pipeline"].classes_]
    return {
        "available": True,
        "probabilities": {c: round(float(p), 4) for c, p in zip(classes, probabilites)},
        "threshold": float(modele.get("seuil", 0.6)),
        "too_short": len(texte.split()) < MOTS_MINIMUM,
        "ms": round(duree, 2),
    }


def fiche(chemin: Path | None = None) -> dict:
    """Description du modele entraine + ses resultats (models/intent_metrics.json, ecrit a l'entrainement)."""
    chemin = chemin or CHEMIN_MODELE
    if not actif() or not chemin.exists():
        return {"available": False}
    try:
        modele = _charger(str(chemin))
    except Exception:
        return {"available": False}
    metriques = chemin.with_name("intent_metrics.json")
    return {
        "available": True,
        "trained_at": modele.get("entraine_le"),
        "examples": modele.get("exemples"),
        "c": modele.get("c"),
        "threshold": modele.get("seuil"),
        "metrics": json.loads(metriques.read_text(encoding="utf-8")) if metriques.exists() else None,
    }

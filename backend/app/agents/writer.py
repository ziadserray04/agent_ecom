"""
Etape 7 - Redacteur ENTRAINE PAR L'EQUIPE (partie 2 de notre modele) : il ecrit la phrase de la reponse.

Il a appris sur des paires Twitter (message d'un client -> reponse d'un vrai conseiller) :
1. les reponses des conseillers sont regroupees en "types de reponse" (KMeans sur TF-IDF) ;
2. une regression logistique apprend a predire le bon type a partir du message du client
   et de son intention (donnee par la partie 1).
Pour repondre : phrase representative du type predit + les FAITS de la base Olist (template).
La phrase ne contient ni chiffre, ni date, ni montant, ni promesse : elle ne peut rien inventer.

Entrainement :  python scripts/preparer_paires.py  puis  python scripts/entrainer_redacteur.py
"""
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from app.agents import classifier

CHEMIN_REDACTEUR = Path(__file__).resolve().parents[3] / "models" / "response_writer.joblib"

# Une phrase de conseiller Twitter n'est gardee que si elle convient a NOTRE chat :
# pas de marque, pas de "DM", pas de lien, pas de chiffre ni de date, pas de promesse, pas de question.
MARQUES = re.compile(
    r"\b(amazon|prime|alexa|kindle|apple|iphone|ipad|mac|ios|android|uber|lyft|spotify|comcast|xfinity|"
    r"delta|american|british|southwest|jetblue|united|virgin|easyjet|ryanair|tesco|sainsbury|asda|morrisons|"
    r"argos|asos|sprint|spectrum|verizon|att|tmobile|vodafone|chipotle|hulu|netflix|xbox|playstation|ps4|"
    r"nintendo|microsoft|google|samsung|dell|ups|usps|fedex|dhl|hermes|royal mail|walmart|target|ebay|"
    r"paypal|airbnb|doordash|grubhub|starbucks|mcdonald|kfc|nike|adidas|boots|o2|sky|bt|ee|app|store)\b",
    re.IGNORECASE)
INTERDITS = re.compile(
    r"\b(dms?|direct message|private message|follow|link|click|url|website|e-?mail|call|phone|number|"
    r"details|address|zip|post ?code|account|password|refund\w*|replace\w*|credit|compensat\w*|voucher|"
    r"discount|free|reimburs\w*|cancel\w*|escalat\w*|today|tomorrow|tonight|hours?|days?|weeks?|months?|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|may|june|"
    r"july|august|september|october|november|december|we'll|we will|i'll|i will|will be|shortly|soon)\b"
    r"|[@#$%&*\d]|https?://|\?",
    re.IGNORECASE)
# Phrases qui parlent d'autre chose que la commande (reseaux sociaux, envoyer quelque chose...).
HORS_SUJET = re.compile(
    r"\b(twitter|tweets?|facebook|instagram|social|page|public|private|visible|profile|posts?|posted|"
    r"screenshots?|photos?|pictures?|images?|send|sent|share|contact|messages?|inbox|chat|info)\b",
    re.IGNORECASE)
SIGNATURE = re.compile(r"\s*(?:[\^~*]|-{1,2})\s*[A-Za-z]{1,4}\s*$")
SALUT = re.compile(r"^(?:hi|hey|hello|hiya|dear)\b[^,.!]{0,25}[,.!]\s*", re.IGNORECASE)


def phrase_propre(reponse: str) -> str | None:
    """Reponse d'un conseiller Twitter -> 1 ou 2 phrases utilisables dans notre chat, ou None."""
    texte = re.sub(r"@\w+", " ", reponse)
    texte = re.sub(r"https?://\S+", " ", texte)
    texte = SIGNATURE.sub("", re.sub(r"\s+", " ", texte).strip())
    texte = SALUT.sub("", texte)
    garder = []
    for phrase in re.split(r"(?<=[.!])\s+", texte):
        phrase = phrase.strip()
        if len(phrase) >= 8 and not (INTERDITS.search(phrase) or MARQUES.search(phrase) or HORS_SUJET.search(phrase)):
            garder.append(phrase)
    if not garder:
        return None
    resultat = " ".join(garder[:2])
    if not 15 <= len(resultat) <= 160 or not all(c.isascii() for c in resultat):
        return None
    resultat = resultat[0].upper() + resultat[1:]
    return resultat if resultat[-1] in ".!" else resultat + "."


def entree(message: str, intention: str, categorie: str = "none") -> str:
    """Ce que voit le modele : l'intention (partie 1), la categorie d'une reclamation et le message nettoye."""
    return f"intent{intention} cat{categorie} {classifier.preparer(message)}"


# Coherence avec les FAITS : une phrase qui parle d'un retard ou d'un colis non recu est refusee
# si la commande est livree a l'heure, ou si la reclamation porte sur autre chose.
RETARD = re.compile(r"\b(delay\w*|late|not (?:yet )?(?:arrived|received|delivered)|n't (?:arrived|received)|"
                    r"never (?:arrived|received|came)|missing|lost|on (?:its|the) way|in transit)\b", re.IGNORECASE)


EXCUSE = re.compile(r"\b(sorry|apologi[sz]e|apologies|not the experience|frustrat\w*|inconvenience)\b", re.IGNORECASE)


def compatible(phrase: str, intention: str, categorie: str, faits: dict) -> bool:
    """La phrase va-t-elle avec les faits ? (pas de "retard" si la commande est a l'heure,
    pas d'excuses quand tout va bien pour la commande)."""
    if intention == "order_tracking" and EXCUSE.search(phrase):
        probleme = bool(faits.get("is_late")) or faits.get("status") in ("canceled", "unavailable")
        if not probleme:
            return False
    if not RETARD.search(phrase):
        return True
    if intention == "complaint":
        if categorie == "late_delivery":
            return True  # le client se plaint d'un retard
        if categorie == "not_received":
            livree = faits.get("delivered_date") or "delivered" in (faits.get("status"), faits.get("order_status"))
            return bool(faits.get("is_late")) or not livree  # livree a l'heure : pas de "retard"
        return False
    if faits.get("status") in ("canceled", "unavailable"):
        return False  # une commande annulee n'est pas "en retard"
    return bool(faits.get("is_late")) or not faits.get("delivered_date")


def entrainer(messages: list[str], intentions: list[str], categories: list[str], reponses: list[str], k: int,
              c: float = 1.0, graine: int = 43) -> dict:
    """1) KMeans sur les reponses -> k types ; 2) regression logistique : (intention, message) -> type."""
    import numpy as np
    from sklearn.cluster import MiniBatchKMeans
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics.pairwise import cosine_similarity
    from sklearn.pipeline import Pipeline

    vecteurs = TfidfVectorizer(ngram_range=(1, 2), min_df=2, stop_words="english", sublinear_tf=True)
    matrice = vecteurs.fit_transform(reponses)
    kmeans = MiniBatchKMeans(n_clusters=k, random_state=graine, n_init=3, batch_size=2048)
    types = kmeans.fit_predict(matrice)
    hasard = np.random.default_rng(graine)
    sacs = [Counter(mots(r)) for r in reponses]
    groupes = {}
    for t in range(k):
        membres = np.where(types == t)[0]
        if len(membres) == 0:
            continue
        # Jusqu'a 200 reponses du groupe, pour mesurer vite "a quoi ressemble ce groupe".
        groupes[t] = membres if len(membres) <= 200 else hasard.choice(membres, 200, replace=False)
    representants = {}
    for t, membres in groupes.items():
        tous = np.where(types == t)[0]
        proches = cosine_similarity(matrice[tous], kmeans.cluster_centers_[t].reshape(1, -1)).ravel()
        candidats = []
        for i in tous[np.argsort(-proches)]:  # les 60 phrases differentes les plus proches du centre
            if reponses[i] not in candidats:
                candidats.append(reponses[i])
            if len(candidats) == 60:
                break
        # Le representant = la phrase qui a le plus de mots en commun, en moyenne, avec les reponses du groupe.
        representants[t] = max(candidats, key=lambda c: _moyenne_f1(Counter(mots(c)), [sacs[i] for i in membres]))
    # proximite[r][t] : mots en commun entre la phrase du type r et les vraies reponses du type t.
    proximite = {r: {t: _moyenne_f1(Counter(mots(phrase)), [sacs[i] for i in membres])
                     for t, membres in groupes.items()}
                 for r, phrase in representants.items()}
    pipeline = Pipeline([
        # 20 000 mots/paires de mots au plus : le fichier du modele reste petit (environ 10 Mo).
        ("textes", TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=20000, sublinear_tf=True)),
        ("modele", LogisticRegression(C=c, max_iter=3000)),
    ])
    pipeline.fit([entree(m, i, g) for m, i, g in zip(messages, intentions, categories)], types)
    return {"pipeline": pipeline, "representants": representants, "proximite": proximite, "k": k, "c": c}


def choisir(modele: dict, message: str, intention: str, categorie: str = "none",
            accepter=lambda phrase: True) -> tuple[str, float]:
    """Phrase acceptee (coherente avec les faits) qui a le plus de chances d'etre proche de la vraie reponse.

    Le modele donne une probabilite a chaque type ; on choisit la phrase dont les mots en commun ATTENDUS
    avec la reponse d'un conseiller sont les plus eleves (somme des probabilites x proximite).
    Quand le modele est sur de lui, c'est simplement la phrase du type le plus probable.
    """
    probabilites = modele["pipeline"].predict_proba([entree(message, intention, categorie)])[0]
    proba = {int(t): float(p) for t, p in zip(modele["pipeline"].classes_, probabilites)}
    proximite = modele.get("proximite")
    if proximite:
        score = {r: sum(p * proximite[r].get(t, 0.0) for t, p in proba.items()) for r in modele["representants"]}
    else:  # ancien fichier de modele : le type le plus probable
        score = dict(proba)
    for r in sorted(score, key=score.get, reverse=True):
        if r in modele["representants"] and accepter(modele["representants"][r]):
            return modele["representants"][r], proba.get(r, 0.0)
    raise ValueError("aucun type de reponse")


def sauvegarder(modele: dict, infos: dict, chemin: Path = CHEMIN_REDACTEUR) -> None:
    import joblib
    import sklearn

    chemin.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({**modele, "sklearn": sklearn.__version__, **infos}, chemin)
    _charger.cache_clear()


@lru_cache(maxsize=4)
def _charger(chemin: str):
    import joblib

    return joblib.load(chemin)  # NOTRE fichier uniquement (un .joblib peut executer du code)


def rediger(message: str, intention: str, categorie: str = "none", faits: dict | None = None,
            chemin: Path | None = None) -> tuple[str, float] | None:
    """Phrase choisie par notre redacteur, ou None s'il n'est pas entraine (le template sera utilise)."""
    chemin = chemin or CHEMIN_REDACTEUR
    if not classifier.actif() or not chemin.exists():
        return None
    try:
        return choisir(_charger(str(chemin)), message, intention, categorie,
                       lambda phrase: phrase_propre(phrase) == phrase and compatible(phrase, intention, categorie,
                                                                                    faits or {}))
    except Exception:
        return None


def fiche(chemin: Path | None = None) -> dict | None:
    """Resume du redacteur pour la page "Our model" (models/response_writer_metrics.json), ou None."""
    chemin = chemin or CHEMIN_REDACTEUR
    if not classifier.actif() or not chemin.exists():
        return None
    fichier = chemin.with_name("response_writer_metrics.json")
    if not fichier.exists():
        return {"available": True}
    try:
        m = json.loads(fichier.read_text(encoding="utf-8"))
    except ValueError:
        return {"available": True}
    return {"available": True, "trained_at": m.get("date"), "pairs": m.get("paires_entrainement"),
            "test_pairs": m.get("paires_test"), "types": m.get("k"), "ms": m.get("ms_par_reponse"),
            "test": m.get("test"), "type_examples": (m.get("types") or [])[:8],
            "examples": (m.get("exemples") or [])[:4]}


# ----------------------------------------------------------------------------- mesures
def mots(texte: str) -> list[str]:
    return re.findall(r"[a-z']+", texte.lower())


def f1_mots(prediction: str, reference: str) -> float:
    """Mots en commun entre deux phrases (0 a 1), comme pour l'evaluation des chatbots."""
    return _f1(Counter(mots(prediction)), Counter(mots(reference)))


def _f1(a: Counter, b: Counter) -> float:
    communs = sum((a & b).values())
    if not communs:
        return 0.0
    precision, rappel = communs / sum(a.values()), communs / sum(b.values())
    return 2 * precision * rappel / (precision + rappel)


def _moyenne_f1(phrase: Counter, references: list[Counter]) -> float:
    return sum(_f1(phrase, r) for r in references) / len(references) if references else 0.0


def rouge_l(prediction: str, reference: str) -> float:
    """ROUGE-L : plus longue suite de mots communs, dans le meme ordre (0 a 1)."""
    a, b = mots(prediction), mots(reference)
    if not a or not b:
        return 0.0
    precedent = [0] * (len(b) + 1)
    for x in a:
        courant = [0]
        for j, y in enumerate(b, 1):
            courant.append(precedent[j - 1] + 1 if x == y else max(precedent[j], courant[j - 1]))
        precedent = courant
    lcs = precedent[-1]
    if not lcs:
        return 0.0
    precision, rappel = lcs / len(a), lcs / len(b)
    return 2 * precision * rappel / (precision + rappel)

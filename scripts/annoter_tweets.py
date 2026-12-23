"""
Etape 7 - Etiquette des tweets de clients pour entrainer NOTRE modele d'intentions.

Usage (depuis la racine du depot, .venv active) :
    python scripts/annoter_tweets.py                      # etiquetage automatique (regles puis Ollama)
    python scripts/annoter_tweets.py --rapide             # petit essai : 300 + 100 + 100 tweets
    python scripts/annoter_tweets.py --manuel --annotateur ziad --debut 0 --nombre 80

1) Automatique : chaque tweet est classe par notre tri actuel (regles evidentes, sinon Ollama).
   C'est le "professeur" ; le modele entraine sera "l'eleve" (beaucoup plus rapide).
   Comptez 1 a 2 h pour 1500 tweets (Ollama doit etre lance). On peut arreter (Ctrl+C)
   et relancer : les tweets deja etiquetes sont gardes.
2) Manuel : un humain etiquette des tweets de la partie "test" (verite terrain pour l'evaluation).
   Chaque membre de l'equipe prend une tranche differente (--debut 0 / 80 / 160).

Lecture seule de data/processed/twitter. Tout est ecrit dans models/annotations/.
"""
import argparse
import csv
import gzip
import json
import os
import random
import re
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))
os.environ["INTENT_MODEL_ENABLED"] = "false"  # le professeur n'utilise jamais le modele qu'il entraine
os.environ["LANGFUSE_ENABLED"] = "false"      # pas de traces pour l'etiquetage

DOSSIER_TWITTER = RACINE / "data" / "processed" / "twitter"
DOSSIER = RACINE / "models" / "annotations"
PARTIES = {"train": 1000, "validation": 250, "test": 250}
PARTIES_RAPIDES = {"train": 300, "validation": 100, "test": 100}
GRAINES = {"train": 431, "validation": 432, "test": 433}
MOTS_SUPPORT = re.compile(
    r"\b(orders?|package|parcel|delivery|delivered|deliver|shipping|shipped|refund|tracking|"
    r"arrived|arrive|damaged|broken|missing|wrong item|ticket|claim|complaint|agent|human)\b",
    re.IGNORECASE)
TOUCHES = {"1": "order_tracking", "2": "complaint", "3": "ticket_status", "4": "human_handoff", "5": "other"}
CHAMPS_LLM = ["tweet_id", "texte", "intent", "categorie", "source", "secondes"]
CHAMPS_HUMAIN = ["tweet_id", "texte", "intent", "annotateur"]


def nettoyer(texte: str) -> str:
    texte = re.sub(r"@\w+", " ", texte)
    texte = re.sub(r"https?://\S+|\[URL\]", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()


def message_client(tweet: dict) -> str | None:
    """Texte d'un tweet ecrit par un CLIENT (pas une marque), en anglais, de taille raisonnable."""
    if str(tweet.get("inbound", "")).lower() != "true":
        return None
    texte = nettoyer(str(tweet.get("text", "")))
    if not 20 <= len(texte) <= 280:
        return None
    if sum(c.isascii() for c in texte) / len(texte) < 0.95:
        return None
    return texte


def selectionner(partie: str, nombre: int) -> list[dict]:
    """Tirage au hasard (toujours le meme) : 70 % de tweets qui parlent de commande, 30 % d'autres.
    Echantillonnage "reservoir" : le fichier est lu ligne par ligne, sans tout garder en memoire."""
    hasard = random.Random(GRAINES[partie])
    tailles = {"support": round(nombre * 0.7), "autre": nombre - round(nombre * 0.7)}
    reservoirs = {"support": [], "autre": []}
    vus = {"support": 0, "autre": 0}
    with gzip.open(DOSSIER_TWITTER / f"{partie}.jsonl.gz", "rt", encoding="utf-8") as fichier:
        for ligne in fichier:
            tweet = json.loads(ligne)
            texte = message_client(tweet)
            if texte is None:
                continue
            groupe = "support" if MOTS_SUPPORT.search(texte) else "autre"
            vus[groupe] += 1
            element = {"tweet_id": str(tweet.get("tweet_id")), "texte": texte}
            if len(reservoirs[groupe]) < tailles[groupe]:
                reservoirs[groupe].append(element)
            else:
                j = hasard.randrange(vus[groupe])
                if j < tailles[groupe]:
                    reservoirs[groupe][j] = element
    choix = reservoirs["support"] + reservoirs["autre"]
    hasard.shuffle(choix)
    return choix


def lire_csv(chemin: Path) -> list[dict]:
    if not chemin.exists():
        return []
    with open(chemin, encoding="utf-8", newline="") as fichier:
        return list(csv.DictReader(fichier))


def ajouter_ligne(chemin: Path, champs: list[str], ligne: dict) -> None:
    nouveau = not chemin.exists()
    with open(chemin, "a", encoding="utf-8", newline="") as fichier:
        ecrivain = csv.DictWriter(fichier, fieldnames=champs)
        if nouveau:
            ecrivain.writeheader()
        ecrivain.writerow(ligne)


def selection(partie: str, nombre: int) -> list[dict]:
    """Liste des tweets choisis pour cette partie (creee une fois, puis relue)."""
    chemin = DOSSIER / f"selection_{partie}.csv"
    deja = lire_csv(chemin)
    if len(deja) >= nombre:
        return deja[:nombre]
    print(f"  Lecture de {partie}.jsonl.gz (1 a 3 min)...")
    choix = selectionner(partie, nombre)
    with open(chemin, "w", encoding="utf-8", newline="") as fichier:
        ecrivain = csv.DictWriter(fichier, fieldnames=["tweet_id", "texte"])
        ecrivain.writeheader()
        ecrivain.writerows(choix)
    return choix


def etiqueter_automatiquement(parties: dict) -> int:
    from app.agents.llm import OllamaLLM

    llm = OllamaLLM()
    # D'abord choisir les tweets des 3 parties : l'etiquetage a la main peut commencer tout de suite.
    choix = {partie: selection(partie, nombre) for partie, nombre in parties.items()}
    for partie, tweets in choix.items():
        chemin = DOSSIER / f"llm_{partie}.csv"
        faits = {ligne["tweet_id"] for ligne in lire_csv(chemin)}
        restants = [t for t in tweets if t["tweet_id"] not in faits]
        print(f"[{partie}] {len(tweets)} tweets, deja faits : {len(faits)}, restants : {len(restants)}")
        debut, erreurs = time.time(), 0
        for numero, tweet in enumerate(restants, start=1):
            depart = time.time()
            try:
                resultat = llm.classify(tweet["texte"], [])
            except Exception as erreur:  # Ollama lent ou arrete : on reessaiera au prochain lancement
                erreurs += 1
                print(f"  [ERREUR] {type(erreur).__name__} : tweet ignore pour l'instant")
                if erreurs >= 5:
                    print("  Ollama ne repond pas. Lance l'application Ollama puis relance ce script.")
                    return 1
                continue
            erreurs = 0
            ajouter_ligne(chemin, CHAMPS_LLM, {
                "tweet_id": tweet["tweet_id"], "texte": tweet["texte"], "intent": resultat.intent,
                "categorie": resultat.complaint_category, "source": getattr(resultat, "source", "llm"),
                "secondes": round(time.time() - depart, 2)})
            if numero % 20 == 0 or numero == len(restants):
                moyenne = (time.time() - debut) / numero
                reste = moyenne * (len(restants) - numero) / 60
                print(f"  {numero}/{len(restants)}  ({moyenne:.1f} s par tweet, encore ~{reste:.0f} min)")
    print("[OK] Etiquetage termine. Etape suivante :  python scripts/entrainer_modele.py")
    return 0


def etiqueter_a_la_main(annotateur: str, debut: int, nombre: int) -> int:
    # Meme tirage sur tous les PC (graine fixe) : chacun peut annoter sur son propre ordinateur.
    tweets = selection("test", PARTIES["test"])
    nom = re.sub(r"[^a-z0-9]", "", annotateur.lower()) or "anonyme"
    chemin = DOSSIER / f"humain_{nom}.csv"
    faits = {ligne["tweet_id"] for ligne in lire_csv(chemin)}
    tranche = [t for t in tweets[debut:debut + nombre] if t["tweet_id"] not in faits]
    print("Touches : 1 = suivi de commande   2 = reclamation (probleme)   3 = suivi d'un ticket")
    print("          4 = veut un humain      5 = autre                   s = passer   q = quitter")
    for numero, tweet in enumerate(tranche, start=1):
        print(f"\n[{numero}/{len(tranche)}] {tweet['texte']}")
        while True:
            touche = input("Intention ? ").strip().lower()
            if touche in TOUCHES or touche in ("s", "q"):
                break
        if touche == "q":
            break
        if touche == "s":
            continue
        ajouter_ligne(chemin, CHAMPS_HUMAIN, {"tweet_id": tweet["tweet_id"], "texte": tweet["texte"],
                                              "intent": TOUCHES[touche], "annotateur": nom})
    print(f"\n[OK] Reponses enregistrees dans {chemin.relative_to(RACINE)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Etiquette des tweets de clients (regles + Ollama, ou a la main).")
    parser.add_argument("--rapide", action="store_true", help="petit essai : 300 + 100 + 100 tweets")
    parser.add_argument("--manuel", action="store_true", help="etiquetage a la main (partie test)")
    parser.add_argument("--annotateur", default="", help="ton prenom (mode manuel)")
    parser.add_argument("--debut", type=int, default=0, help="premier tweet de ta tranche (mode manuel)")
    parser.add_argument("--nombre", type=int, default=80, help="nombre de tweets a etiqueter (mode manuel)")
    args = parser.parse_args()
    if not DOSSIER_TWITTER.exists():
        print(f"Dossier introuvable : {DOSSIER_TWITTER}")
        return 1
    DOSSIER.mkdir(parents=True, exist_ok=True)
    if args.manuel:
        return etiqueter_a_la_main(args.annotateur, args.debut, args.nombre)
    return etiqueter_automatiquement(PARTIES_RAPIDES if args.rapide else PARTIES)


if __name__ == "__main__":
    sys.exit(main())

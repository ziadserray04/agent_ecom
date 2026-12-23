"""
Etape 7 - Prepare les paires "message du client -> reponse du conseiller" (donnees de la partie 2 de notre modele).

Usage (depuis la racine du depot, .venv active) :
    python scripts/preparer_paires.py            # 30 000 paires train, 3 000 validation, 3 000 test
    python scripts/preparer_paires.py --rapide   # petit essai : 5 000 / 1 000 / 1 000

Pour chaque partie (train, validation, test) de data/processed/twitter :
1) on garde les tweets de CLIENTS qui parlent de commande, de livraison ou de remboursement ;
2) on retrouve la reponse du conseiller (in_response_to_tweet_id = tweet du client) ;
3) on nettoie la reponse : pas de marque, de "DM", de lien, de chiffre, de date ni de promesse
   (voir backend/app/agents/writer.py). Les reponses inutilisables sont ecartees.
Lecture seule de data/. Resultat : models/paires/paires_<partie>.jsonl (+ statistiques).
"""
import argparse
import gzip
import json
import random
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))

from annoter_tweets import MOTS_SUPPORT, message_client  # noqa: E402
from app.agents.writer import phrase_propre  # noqa: E402

DOSSIER_TWITTER = RACINE / "data" / "processed" / "twitter"
DOSSIER = RACINE / "models" / "paires"
PARTIES = {"train": 30000, "validation": 3000, "test": 3000}
PARTIES_RAPIDES = {"train": 5000, "validation": 1000, "test": 1000}
GRAINES = {"train": 531, "validation": 532, "test": 533}


def lire(partie: str):
    with gzip.open(DOSSIER_TWITTER / f"{partie}.jsonl.gz", "rt", encoding="utf-8") as fichier:
        for ligne in fichier:
            yield json.loads(ligne)


def paires(partie: str, maximum: int) -> tuple[list[dict], dict]:
    """Deux lectures du fichier : les messages des clients, puis les reponses des conseillers."""
    clients = {}
    for tweet in lire(partie):
        texte = message_client(tweet)
        if texte and MOTS_SUPPORT.search(texte):
            clients[str(tweet.get("tweet_id"))] = texte
    hasard = random.Random(GRAINES[partie])
    gardees, vues, deja = [], 0, set()
    stats = {"messages_clients": len(clients), "reponses_trouvees": 0, "reponses_propres": 0}
    for tweet in lire(partie):
        if str(tweet.get("inbound", "")).lower() == "true":
            continue
        cible = str(tweet.get("in_response_to_tweet_id") or "").split(".")[0]
        if cible not in clients or cible in deja:
            continue
        deja.add(cible)  # une seule reponse par message de client (la premiere)
        stats["reponses_trouvees"] += 1
        reponse = phrase_propre(str(tweet.get("text", "")))
        if reponse is None:
            continue
        stats["reponses_propres"] += 1
        vues += 1
        paire = {"tweet_id": cible, "client": clients[cible], "reponse": reponse}
        if len(gardees) < maximum:  # echantillonnage "reservoir" : memoire limitee
            gardees.append(paire)
        else:
            j = hasard.randrange(vues)
            if j < maximum:
                gardees[j] = paire
    stats["paires_gardees"] = len(gardees)
    return gardees, stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Paires client -> conseiller pour le redacteur.")
    parser.add_argument("--rapide", action="store_true", help="petit essai : 5 000 / 1 000 / 1 000 paires")
    args = parser.parse_args()
    if not DOSSIER_TWITTER.exists():
        print(f"Dossier introuvable : {DOSSIER_TWITTER}")
        return 1
    DOSSIER.mkdir(parents=True, exist_ok=True)
    resume = {}
    for partie, maximum in (PARTIES_RAPIDES if args.rapide else PARTIES).items():
        print(f"[{partie}] lecture de {partie}.jsonl.gz (2 lectures, 2 a 6 min)...")
        gardees, stats = paires(partie, maximum)
        with open(DOSSIER / f"paires_{partie}.jsonl", "w", encoding="utf-8") as fichier:
            for paire in gardees:
                fichier.write(json.dumps(paire, ensure_ascii=True) + "\n")
        resume[partie] = stats
        print(f"  {stats}")
    (DOSSIER / "statistiques.json").write_text(json.dumps(resume, indent=1), encoding="utf-8")
    if resume["train"]["paires_gardees"] < 500:
        print("[ATTENTION] Moins de 500 paires d'entrainement : les reponses sont peut-etre dans une autre partie.")
        return 1
    print("[OK] Paires pretes. Etape suivante :  python scripts/entrainer_redacteur.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())

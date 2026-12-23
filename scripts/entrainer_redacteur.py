"""
Etape 7 - Entraine NOTRE redacteur (partie 2 de notre modele) sur les paires client -> conseiller, puis l'evalue.

Usage (depuis la racine du depot, .venv active) :
    python scripts/preparer_paires.py       # d'abord : les paires (une seule fois)
    python scripts/entrainer_redacteur.py   # puis : l'entrainement (2 a 10 min)

Methode :
- intention de chaque message client : la partie 1 de notre modele (classifieur d'intentions) ;
- KMeans sur les reponses des conseillers -> k "types de reponse" ;
- regression logistique : (intention, categorie, message du client) -> type de reponse ;
- reglage de k sur la partie validation, note finale sur la partie test ;
- mesures : mots en commun (F1) et ROUGE-L avec la vraie reponse du conseiller,
  comparees a deux references sans apprentissage (toujours la meme phrase, phrase au hasard).
Resultats : models/response_writer.joblib, models/response_writer_metrics.json, reports/redacteur/
"""
import json
import random
import statistics
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))

from app.agents import classifier, writer  # noqa: E402
from app.agents.llm import classify_with_rules, complaint_category  # noqa: E402

PAIRES = RACINE / "models" / "paires"
RAPPORTS = RACINE / "reports" / "redacteur"
VALEURS_K = [10, 20, 30, 45]


def lire(partie: str) -> list[dict]:
    chemin = PAIRES / f"paires_{partie}.jsonl"
    if not chemin.exists():
        return []
    with open(chemin, encoding="utf-8") as fichier:
        paires = [json.loads(ligne) for ligne in fichier if ligne.strip()]
    # Nettoyage refait ici : les regles ont pu devenir plus strictes depuis preparer_paires.py.
    return [p for p in paires if writer.phrase_propre(p["reponse"]) == p["reponse"]]


def etiqueter(paires: list[dict]) -> None:
    """Intention (partie 1, sinon regles) et categorie de reclamation de chaque message client."""
    for p in paires:
        prediction = classifier.predire(p["client"])
        p["intent"] = prediction[0] if prediction else classify_with_rules(p["client"]).intent
        p["categorie"] = (complaint_category(p["client"]) or "other") if p["intent"] == "complaint" else "none"


def notes(predictions: list[str], references: list[str]) -> dict:
    return {"f1_mots": round(statistics.mean(writer.f1_mots(a, b) for a, b in zip(predictions, references)), 3),
            "rouge_l": round(statistics.mean(writer.rouge_l(a, b) for a, b in zip(predictions, references)), 3)}


def predire_tout(modele: dict, paires: list[dict]) -> list[str]:
    return [writer.choisir(modele, p["client"], p["intent"], p["categorie"])[0] for p in paires]


def main() -> int:
    try:
        import sklearn  # noqa: F401
    except ImportError:
        print("scikit-learn manque :  python -m pip install -r requirements.txt")
        return 1
    train, validation, test = lire("train"), lire("validation"), lire("test")
    if len(train) < 500 or len(validation) < 50 or len(test) < 50:
        print("Pas assez de paires : lance d'abord  python scripts/preparer_paires.py")
        return 1
    modele_1 = "la partie 1 de notre modele" if classifier.CHEMIN_MODELE.exists() else "les regles (partie 1 absente)"
    print(f"Paires : train {len(train)}, validation {len(validation)}, test {len(test)}")
    print(f"Intentions des messages donnees par {modele_1}...")
    for lot in (train, validation, test):
        etiqueter(lot)
    repartition = Counter(p["intent"] for p in train)
    print(f"Repartition (train) : {dict(repartition)}")

    def colonnes(lot):
        return ([p["client"] for p in lot], [p["intent"] for p in lot],
                [p["categorie"] for p in lot], [p["reponse"] for p in lot])

    # 1) Reglage de k (nombre de types de reponse) sur la validation
    meilleur = None
    for k in VALEURS_K:
        depart = time.time()
        modele = writer.entrainer(*colonnes(train), k=k)
        score = notes(predire_tout(modele, validation), [p["reponse"] for p in validation])
        print(f"  k = {k:<3} {score}  ({time.time() - depart:.0f} s)")
        if meilleur is None or score["f1_mots"] > meilleur[1]["f1_mots"]:
            meilleur = (k, score)
    k = meilleur[0]
    print(f"Choix : k = {k} types de reponse")

    # 2) Modele final sur train + validation, note sur le test
    final = writer.entrainer(*colonnes(train + validation), k=k)
    references = [p["reponse"] for p in test]
    depart = time.perf_counter()
    predictions = predire_tout(final, test)
    ms = round((time.perf_counter() - depart) * 1000 / len(test), 2)
    frequente = Counter(final["representants"][t] for t in final["pipeline"].predict(
        [writer.entree(p["client"], p["intent"], p["categorie"]) for p in train + validation])
        if t in final["representants"]).most_common(1)[0][0]
    hasard = random.Random(43)
    toutes = [p["reponse"] for p in train]
    resultats = {
        "date": datetime.now().isoformat(timespec="seconds"), "k": k, "modele_1": modele_1,
        "paires_entrainement": len(train) + len(validation), "paires_test": len(test),
        "repartition_train": dict(repartition), "ms_par_reponse": ms,
        "test": {
            "notre_redacteur": notes(predictions, references),
            "toujours_la_meme_phrase": notes([frequente] * len(test), references),
            "phrase_au_hasard": notes([hasard.choice(toutes) for _ in test], references),
        },
        "phrase_la_plus_frequente": frequente,
        "exemples": [{"client": p["client"], "conseiller": p["reponse"], "notre_redacteur": r}
                     for p, r in list(zip(test, predictions))[:10]],
        "types": sorted(set(final["representants"].values()))[:40],
    }
    writer.sauvegarder(final, {"entraine_le": resultats["date"], "paires": resultats["paires_entrainement"]})
    writer.CHEMIN_REDACTEUR.with_name("response_writer_metrics.json").write_text(
        json.dumps(resultats, indent=1, ensure_ascii=True), encoding="utf-8")
    ecrire_rapport(resultats)
    for nom, valeurs in resultats["test"].items():
        print(f"test - {nom:<24} {valeurs}")
    print(f"Vitesse : {ms} ms par reponse")
    print(f"[OK] Redacteur enregistre : {writer.CHEMIN_REDACTEUR.relative_to(RACINE)}")
    print(f"[OK] Rapport : {(RAPPORTS / 'resultats.md').relative_to(RACINE)}")
    return 0


def ecrire_rapport(r: dict) -> None:
    RAPPORTS.mkdir(parents=True, exist_ok=True)
    t = r["test"]
    lignes = [
        "# Redacteur entraine par l'equipe (partie 2 de notre modele)", "",
        f"Entraine le {r['date']} sur {r['paires_entrainement']} paires Twitter (message client -> reponse "
        f"conseiller). Intentions donnees par {r['modele_1']}. {r['k']} types de reponse (KMeans), "
        "puis regression logistique (scikit-learn).", "",
        f"Vitesse : {r['ms_par_reponse']} ms par reponse.", "",
        f"## Test ({r['paires_test']} paires jamais vues)", "",
        "| Methode | Mots en commun (F1) | ROUGE-L |", "|---|---|---|",
        f"| Notre redacteur | {t['notre_redacteur']['f1_mots']} | {t['notre_redacteur']['rouge_l']} |",
        f"| Toujours la meme phrase | {t['toujours_la_meme_phrase']['f1_mots']} | "
        f"{t['toujours_la_meme_phrase']['rouge_l']} |",
        f"| Phrase au hasard | {t['phrase_au_hasard']['f1_mots']} | {t['phrase_au_hasard']['rouge_l']} |",
        "", "Comparaison avec la vraie reponse du conseiller : 1 = identique, 0 = aucun mot en commun.",
        "Ces scores sont bas pour toutes les methodes (beaucoup de facons de bien repondre) : on compare",
        "surtout notre redacteur aux deux references.", "", "## Exemples", "",
    ]
    for e in r["exemples"]:
        lignes += [f"- Client : {e['client']}", f"  - Conseiller : {e['conseiller']}",
                   f"  - Notre redacteur : {e['notre_redacteur']}"]
    (RAPPORTS / "resultats.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

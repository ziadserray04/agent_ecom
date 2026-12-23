"""
Etape 7 - Entraine NOTRE modele d'intentions sur les tweets etiquetes, puis l'evalue.

Usage (depuis la racine du depot, .venv active) :
    python scripts/annoter_tweets.py      # d'abord : etiqueter les tweets
    python scripts/entrainer_modele.py    # puis : entrainer (moins d'une minute)

Methode :
- donnees : tweets de clients (Twitter), parties train / validation / test, etiquetes par notre tri
  (regles + Ollama) et, pour une partie du test, a la main par l'equipe (verite terrain) ;
- modele : TF-IDF (mots et lettres) + regression logistique (scikit-learn) ;
- reglage sur la partie validation (parametre C et seuil de confiance), note finale sur la partie test ;
- comparaison avec les regles seules (sans apprentissage) et avec le LLM (vitesse).

Resultats : models/intent_classifier.joblib, models/intent_metrics.json (lu par la page "Our model"
de l'interface) et reports/modele/resultats.md
"""
import csv
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))

from app.agents import classifier  # noqa: E402

ANNOTATIONS = RACINE / "models" / "annotations"
RAPPORTS = RACINE / "reports" / "modele"
VALEURS_C = [0.3, 1.0, 3.0, 10.0]
SEUILS = [0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9]
PRECISION_VISEE = 0.85  # au-dessus du seuil, le modele doit avoir raison au moins 85 % du temps
NOMS = {"order_tracking": "suivi", "complaint": "reclamation", "ticket_status": "suivi ticket",
        "human_handoff": "humain", "other": "autre"}


def lire(chemin: Path) -> list[dict]:
    if not chemin.exists():
        return []
    with open(chemin, encoding="utf-8", newline="") as fichier:
        return [ligne for ligne in csv.DictReader(fichier) if ligne.get("intent") in classifier.INTENTIONS]


def regles(textes: list[str]) -> list[str]:
    from app.agents.llm import classify_with_rules

    return [classify_with_rules(t).intent for t in textes]


def notes(vrais: list[str], predits: list[str]) -> dict:
    from sklearn.metrics import accuracy_score, f1_score

    if not vrais:
        return {"exemples": 0}
    return {"exemples": len(vrais),
            "exactitude": round(accuracy_score(vrais, predits), 3),
            "f1_macro": round(f1_score(vrais, predits, average="macro", zero_division=0), 3)}


def choisir_seuil(probabilites, classes, vrais: list[str]) -> tuple[float, float]:
    """Plus petit seuil ou le modele a raison >= 85 % du temps quand il repond. -> (seuil, couverture)"""
    for seuil in SEUILS:
        gardes = [(classes[p.argmax()], v) for p, v in zip(probabilites, vrais) if p.max() >= seuil]
        if gardes and sum(a == b for a, b in gardes) / len(gardes) >= PRECISION_VISEE:
            return seuil, len(gardes) / len(vrais)
    return SEUILS[-1], 0.0


def avec_seuil(probabilites, classes, vrais: list[str], seuil: float) -> dict:
    gardes = [(classes[p.argmax()], v) for p, v in zip(probabilites, vrais) if p.max() >= seuil]
    if not gardes:
        return {"couverture": 0.0, "exactitude": None}
    return {"couverture": round(len(gardes) / len(vrais), 3),
            "exactitude": round(sum(a == b for a, b in gardes) / len(gardes), 3)}


def valeurs_matrice(vrais: list[str], predits: list[str]) -> list[list[int]]:
    from sklearn.metrics import confusion_matrix

    return confusion_matrix(vrais, predits, labels=classifier.INTENTIONS).tolist()


def matrice(vrais: list[str], predits: list[str]) -> list[str]:
    m = valeurs_matrice(vrais, predits)
    entete = "| vrai \\ predit | " + " | ".join(NOMS[c] for c in classifier.INTENTIONS) + " |"
    lignes = [entete, "|" + "---|" * (len(classifier.INTENTIONS) + 1)]
    for nom, rangee in zip(classifier.INTENTIONS, m):
        lignes.append(f"| {NOMS[nom]} | " + " | ".join(str(x) for x in rangee) + " |")
    return lignes


def main() -> int:
    try:
        import sklearn  # noqa: F401
    except ImportError:
        print("scikit-learn manque :  python -m pip install -r requirements.txt")
        return 1
    train, validation, test = (lire(ANNOTATIONS / f"llm_{p}.csv") for p in ("train", "validation", "test"))
    humain = [l for chemin in sorted(ANNOTATIONS.glob("humain_*.csv")) for l in lire(chemin)]
    if len(train) < 50 or len(validation) < 20:
        print("Pas assez de tweets etiquetes : lance d'abord  python scripts/annoter_tweets.py")
        return 1
    print(f"Tweets etiquetes : train {len(train)}, validation {len(validation)}, test {len(test)}, "
          f"a la main {len(humain)}")
    repartition = {NOMS[c]: sum(l["intent"] == c for l in train) for c in classifier.INTENTIONS}
    print(f"Repartition (train) : {repartition}")

    def x(lignes):
        return [classifier.preparer(l["texte"]) for l in lignes]

    def y(lignes):
        return [l["intent"] for l in lignes]

    # 1) Reglage sur la partie validation
    meilleur = None
    for c in VALEURS_C:
        pipeline = classifier.construire_pipeline(c).fit(x(train), y(train))
        score = notes(y(validation), list(pipeline.predict(x(validation))))["f1_macro"]
        print(f"  C = {c:<5} F1 macro (validation) = {score}")
        if meilleur is None or score > meilleur[1]:
            meilleur = (c, score, pipeline)
    c, _, pipeline = meilleur
    seuil, couverture_validation = choisir_seuil(
        pipeline.predict_proba(x(validation)), pipeline.classes_, y(validation))
    print(f"Choix : C = {c}, seuil de confiance = {seuil} (le modele repond seul pour "
          f"{couverture_validation:.0%} des messages de validation)")

    # 2) Modele final : train + validation
    final = classifier.construire_pipeline(c).fit(x(train + validation), y(train + validation))

    # 3) Evaluation sur la partie test (jamais vue pendant l'entrainement)
    resultats = {"date": datetime.now().isoformat(timespec="seconds"), "c": c, "seuil": seuil,
                 "exemples_entrainement": len(train) + len(validation), "repartition_train": repartition,
                 "repartition_intentions": {c: sum(l["intent"] == c for l in train) for c in classifier.INTENTIONS},
                 "classes": classifier.INTENTIONS}
    for nom, lignes in (("test_etiquettes_professeur", test), ("test_etiquettes_humaines", humain)):
        if not lignes:
            continue
        vrais = y(lignes)
        predits = list(final.predict(x(lignes)))
        resultats[nom] = {
            "modele": notes(vrais, predits),
            "modele_avec_seuil": avec_seuil(final.predict_proba(x(lignes)), final.classes_, vrais, seuil),
            "regles_seules": notes(vrais, regles([l["texte"] for l in lignes])),
            "matrice": matrice(vrais, predits),
            "matrice_valeurs": valeurs_matrice(vrais, predits),
        }
    if humain and test:
        professeur = {l["tweet_id"]: l["intent"] for l in test}
        communs = [l for l in humain if l["tweet_id"] in professeur]
        if communs:
            resultats["test_etiquettes_humaines"]["professeur_llm"] = notes(
                y(communs), [professeur[l["tweet_id"]] for l in communs])

    # 4) Vitesse : modele vs LLM
    echantillon = x(test or validation)[:200]
    depart = time.perf_counter()
    for texte in echantillon:
        final.predict_proba([texte])
    resultats["ms_par_message_modele"] = round((time.perf_counter() - depart) * 1000 / len(echantillon), 2)
    secondes_llm = [float(l["secondes"]) for l in train + validation + test if l.get("source") == "llm"]
    resultats["s_par_message_llm"] = round(statistics.mean(secondes_llm), 2) if secondes_llm else None

    classifier.sauvegarder(final, seuil, {"c": c, "entraine_le": resultats["date"],
                                          "exemples": resultats["exemples_entrainement"]})
    ecrire_rapport(resultats)
    # Copie a cote du modele : elle part dans l'image Docker et la page "Our model" l'affiche.
    classifier.CHEMIN_MODELE.with_name("intent_metrics.json").write_text(
        json.dumps(resultats, indent=1, ensure_ascii=True), encoding="utf-8")
    print(json.dumps({k: v for k, v in resultats.items() if not isinstance(v, dict) or "modele" not in v},
                     indent=1, ensure_ascii=True))
    for nom in ("test_etiquettes_professeur", "test_etiquettes_humaines"):
        if nom in resultats:
            r = resultats[nom]
            print(f"{nom} : modele {r['modele']} | regles seules {r['regles_seules']} | "
                  f"avec seuil {r['modele_avec_seuil']}")
    print(f"[OK] Modele enregistre : {classifier.CHEMIN_MODELE.relative_to(RACINE)} (+ intent_metrics.json)")
    print(f"[OK] Rapport : {(RAPPORTS / 'resultats.md').relative_to(RACINE)}")
    return 0


def ecrire_rapport(r: dict) -> None:
    RAPPORTS.mkdir(parents=True, exist_ok=True)
    (RAPPORTS / "resultats.json").write_text(json.dumps(r, indent=1, ensure_ascii=True), encoding="utf-8")
    lignes = [
        "# Modele d'intentions entraine par l'equipe",
        "",
        f"Entraine le {r['date']} sur {r['exemples_entrainement']} tweets de clients (Twitter, train + validation).",
        "Modele : TF-IDF (mots 1-2, lettres 3-5) + regression logistique (scikit-learn), "
        f"C = {r['c']}, seuil de confiance = {r['seuil']}.",
        "",
        f"Vitesse : {r['ms_par_message_modele']} ms par message pour le modele, "
        f"{r['s_par_message_llm']} s par message pour le LLM (Ollama).",
        "",
    ]
    for nom, titre in (("test_etiquettes_professeur", "Test : etiquettes du professeur (regles + LLM)"),
                       ("test_etiquettes_humaines", "Test : etiquettes humaines (verite terrain)")):
        if nom not in r:
            continue
        x = r[nom]
        lignes += [f"## {titre}", "",
                   "| Methode | Exemples | Exactitude | F1 macro |", "|---|---|---|---|",
                   f"| Notre modele | {x['modele']['exemples']} | {x['modele'].get('exactitude')} | "
                   f"{x['modele'].get('f1_macro')} |",
                   f"| Regles seules (sans apprentissage) | {x['regles_seules']['exemples']} | "
                   f"{x['regles_seules'].get('exactitude')} | {x['regles_seules'].get('f1_macro')} |"]
        if "professeur_llm" in x:
            p = x["professeur_llm"]
            lignes.append(f"| Professeur (regles + LLM) | {p['exemples']} | {p.get('exactitude')} | "
                          f"{p.get('f1_macro')} |")
        s = x["modele_avec_seuil"]
        lignes += ["", f"Avec le seuil : le modele repond seul pour {s['couverture']:.0%} des messages, "
                   f"avec une exactitude de {s['exactitude']}. Les autres vont au LLM.", "",
                   "Matrice de confusion (notre modele) :", ""] + x["matrice"] + [""]
    (RAPPORTS / "resultats.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

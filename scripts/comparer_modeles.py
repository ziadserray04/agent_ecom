"""
Etape 7 - Comparaison de NOTRE modele entraine et de Qwen (modele pre-entraine), sur les memes questions.

Les deux modeles font le meme travail :
  - "trained" : regles -> notre modele (partie 1 : comprendre, partie 2 : ecrire), aucun LLM ;
  - "qwen"    : regles -> Qwen pour comprendre, Qwen pour ecrire (garde-fou apres).
Les questions sont celles de l'evaluation (Olist) + des messages reels de clients (Twitter).

Usage (Docker et Ollama allumes, depuis la racine du projet) :
    python scripts/comparer_modeles.py --rapide     # 6 + 3 questions, environ 3 minutes
    python scripts/comparer_modeles.py              # 11 + 10 questions, environ 10 minutes
    python scripts/comparer_modeles.py --ragas      # + notes Ragas pour les deux (beaucoup plus long)
    python scripts/comparer_modeles.py --notes      # lit vos notes humaines (1 a 5) dans le CSV

Rien n'est garde en base (ROLLBACK apres chaque modele). Resultats : reports/comparaison/
"""
import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))
sys.path.insert(0, str(RACINE / "scripts"))
DOSSIER = RACINE / "reports" / "comparaison"
CSV_NOTES = DOSSIER / "comparaison.csv"
# Copie des resultats dans models/ : l'image Docker de l'API la lit pour la page "Our model".
JSON_PAGE = RACINE / "models" / "comparison_results.json"
NOMS = {"trained": "Notre modele entraine", "qwen": "Qwen (pre-entraine)"}
SOURCE_DU_MOTEUR = {"trained": "trained", "qwen": "llm"}


def moyenne(valeurs):
    valeurs = [v for v in valeurs if v is not None]
    return sum(valeurs) / len(valeurs) if valeurs else None


def pourcent(valeur) -> str:
    return "-" if valeur is None else f"{valeur * 100:.0f} %"


def chiffre(valeur, format_="{:.2f}") -> str:
    return "-" if valeur is None else format_.format(valeur)


def mesures(nom: str, lignes: list[dict], metriques: list[str]) -> dict:
    olist = [l for l in lignes if l["agent_ok"] is not None]
    resultat = {
        "agent_ok": moyenne([1.0 if l["agent_ok"] else 0.0 for l in olist]),
        "redige_par_le_moteur": moyenne([1.0 if l["source"] == SOURCE_DU_MOTEUR[nom] else 0.0 for l in lignes]),
        "sans_invention": moyenne([1.0 if l["sans_invention"] else 0.0 for l in lignes]),
        "secondes": moyenne([l["secondes"] for l in lignes]),
        "mots": moyenne([len(l["reponse"].split()) for l in lignes]),
    }
    for m in metriques:
        resultat[m] = moyenne([l.get(m) for l in lignes])
    return resultat


def questions_communes(conn, rapide: bool, nombre_tweets: int) -> list[dict]:
    from evaluate_ragas import (CLIENT_TWITTER, COMMANDES, DOSSIER_TWITTER, SCENARIOS, SCENARIOS_RAPIDES,
                                tweets_clients)

    scenarios = [SCENARIOS[i] for i in SCENARIOS_RAPIDES] if rapide else SCENARIOS
    commandes = {cle: conn.execute(sql).fetchone() for cle, sql in COMMANDES.items()}
    questions = []
    for cle, modele_msg, attendus, suite in scenarios:
        if commandes[cle] is None:
            continue
        client, order_id = commandes[cle]
        questions.append({"jeu": "Olist", "client": client, "attendus": attendus, "suite": suite,
                          "message": modele_msg.format(order_id=order_id)})
    client_twitter = conn.execute(CLIENT_TWITTER).fetchone()[0]
    for texte in tweets_clients(DOSSIER_TWITTER / "test.jsonl.gz", nombre_tweets):
        questions.append({"jeu": "Twitter", "client": client_twitter, "attendus": None, "suite": False,
                          "message": texte})
    return questions


def rapport(infos: dict, resultats: dict, metriques: list[str], lignes: dict) -> str:
    lignes_md = [
        "# Comparaison : notre modele entraine et Qwen", "",
        f"Date : {infos['date']} - questions : {infos['questions']} (Olist + Twitter) - "
        f"Qwen : {infos['qwen']}", "",
        "Les deux modeles recoivent exactement les memes questions, pour les memes clients.", "",
        "| Mesure | " + " | ".join(NOMS[n] for n in resultats) + " |",
        "|---|" + "---|" * len(resultats),
    ]
    rangs = [("Bon agent choisi (questions Olist)", "agent_ok", pourcent),
             ("Reponse ecrite par le modele (sinon template)", "redige_par_le_moteur", pourcent),
             ("Reponses sans information inventee", "sans_invention", pourcent),
             ("Temps moyen par reponse (s)", "secondes", lambda v: chiffre(v, "{:.1f}")),
             ("Longueur moyenne (mots)", "mots", lambda v: chiffre(v, "{:.0f}"))]
    rangs += [(f"Ragas : {m}", m, chiffre) for m in metriques]
    for titre, cle, format_ in rangs:
        lignes_md.append(f"| {titre} | " + " | ".join(format_(r[cle]) for r in resultats.values()) + " |")
    lignes_md += ["", "## Exemples (memes questions)", ""]
    for i, q in enumerate(lignes["trained"][:8]):
        lignes_md += [f"**Question ({q['jeu']}) :** {q['question']}", ""]
        for nom in resultats:
            l = lignes[nom][i]
            lignes_md.append(f"- *{NOMS[nom]}* ({l['secondes']} s, agent {l['agent']}) : {l['reponse']}")
        lignes_md.append("")
    lignes_md += [
        "## Note humaine", "",
        f"Ouvrez `reports/comparaison/{CSV_NOTES.name}`, notez chaque reponse de 1 (mauvaise) a 5 (parfaite)",
        "dans les colonnes note_trained et note_qwen, puis lancez :  python scripts/comparer_modeles.py --notes", "",
    ]
    return "\n".join(lignes_md)


def prechauffer(moteurs: dict) -> None:
    """Charge les modeles en memoire AVANT de chronometrer : le tout premier appel est plus lent."""
    from app.agents import writer

    print("Prechauffage des deux modeles (chargement en memoire)...")
    for moteur in moteurs.values():
        try:
            moteur.classify("hmm can you check the thing i bought", [])
        except Exception:  # noqa: BLE001 - Ollama arrete : la comparaison le montrera
            pass
    writer.rediger("where is my order", "order_tracking")


def lire_notes() -> int:
    if not CSV_NOTES.exists():
        print(f"[ERREUR] {CSV_NOTES} n'existe pas : lancez d'abord la comparaison.")
        return 1
    with open(CSV_NOTES, newline="", encoding="utf-8-sig") as fichier:
        lignes = list(csv.DictReader(fichier, delimiter=";"))
    for nom in NOMS:
        notes = []
        for ligne in lignes:
            valeur = (ligne.get(f"note_{nom}") or "").strip().replace(",", ".")
            if valeur:
                try:
                    notes.append(float(valeur))
                except ValueError:
                    print(f"  note ignoree (pas un nombre) : {valeur!r}")
        texte = f"{moyenne(notes):.2f} / 5 sur {len(notes)} reponse(s)" if notes else "aucune note"
        print(f"{NOMS[nom]:<24} : {texte}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare notre modele entraine et Qwen.")
    parser.add_argument("--rapide", action="store_true", help="6 questions Olist + 3 tweets")
    parser.add_argument("--tweets", type=int, default=10, help="nombre de messages Twitter (defaut 10)")
    parser.add_argument("--ragas", action="store_true", help="ajoute les notes Ragas (long)")
    parser.add_argument("--notes", action="store_true", help="moyenne des notes humaines du CSV")
    args = parser.parse_args()
    if args.notes:
        return lire_notes()

    import psycopg

    from app.agents import writer
    from app.agents.llm import OllamaLLM
    from app.agents.trained import TrainedModel
    from app.config import get_settings
    from evaluate_ragas import executer, noter_avec_ragas
    from load_olist import lire_database_url

    if not writer.CHEMIN_REDACTEUR.exists():
        print("[ATTENTION] Redacteur absent : lancez d'abord  python scripts/entrainer_redacteur.py")
        print("            (sinon notre modele repond avec les templates)\n")
    qwen = get_settings().ollama_model
    moteurs = {"trained": TrainedModel(), "qwen": OllamaLLM(use_model=False)}
    print("=== Comparaison : notre modele entraine / Qwen ===\n")
    prechauffer(moteurs)

    conn = psycopg.connect(lire_database_url())
    lignes = {}
    try:
        questions = questions_communes(conn, args.rapide, 3 if args.rapide else args.tweets)
        for nom, moteur in moteurs.items():
            print(f"\n--- {NOMS[nom]} : {len(questions)} questions ---")
            lignes[nom] = executer(conn, moteur, questions)
            conn.rollback()  # les tickets du premier modele ne genent pas le second
    finally:
        conn.rollback()
        conn.close()

    metriques = []
    if args.ragas:
        for nom in moteurs:
            try:
                metriques, _ = noter_avec_ragas(lignes[nom], qwen)
            except Exception as erreur:  # noqa: BLE001 - on garde nos mesures meme si Ragas echoue
                print(f"\n[ATTENTION] Ragas n'a pas pu noter {NOMS[nom]} : {erreur}")
                metriques = []
                break

    resultats = {nom: mesures(nom, lignes[nom], metriques) for nom in moteurs}
    DOSSIER.mkdir(parents=True, exist_ok=True)
    infos = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "questions": len(questions), "qwen": qwen}
    texte = rapport(infos, resultats, metriques, lignes)
    (DOSSIER / "resultats.md").write_text(texte, encoding="utf-8")
    # Point-virgule + BOM : le fichier s'ouvre directement en colonnes dans Excel (Windows, francais).
    with open(CSV_NOTES, "w", newline="", encoding="utf-8-sig") as fichier:
        ecrivain = csv.writer(fichier, delimiter=";")
        ecrivain.writerow(["jeu", "question", "reponse_trained", "reponse_qwen", "secondes_trained",
                           "secondes_qwen", "note_trained", "note_qwen"])
        for a, b in zip(lignes["trained"], lignes["qwen"]):
            ecrivain.writerow([a["jeu"], a["question"], a["reponse"], b["reponse"], a["secondes"], b["secondes"],
                               "", ""])
    exemples = [{"set": a["jeu"], "question": a["question"], "trained": a["reponse"], "qwen": b["reponse"],
                 "seconds_trained": a["secondes"], "seconds_qwen": b["secondes"]}
                for a, b in zip(lignes["trained"], lignes["qwen"])
                if "trained" in (a["source"], b["source"]) or "llm" in (a["source"], b["source"])][:4]
    JSON_PAGE.write_text(json.dumps({**infos, "measures": resultats, "ragas": metriques, "examples": exemples},
                                    indent=1, ensure_ascii=True), encoding="utf-8")
    print("\n" + texte)
    print(f"[OK] Rapport : {DOSSIER / 'resultats.md'}")
    print(f"[OK] Pour la page Our model : {JSON_PAGE.relative_to(RACINE)} (puis docker compose up -d --build api)")
    print(f"[OK] A noter a la main : {CSV_NOTES}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
Etape 7 - Evaluation chiffree du chatbot avec Ragas (LLM juge = Ollama, en local, gratuit).

Usage (depuis la racine du depot, .venv active, base et Ollama lances) :
    python scripts/evaluate_ragas.py            # evaluation complete (environ 20 a 40 min)
    python scripts/evaluate_ragas.py --rapide   # petite evaluation (environ 10 min)
    python scripts/evaluate_ragas.py --sans-ragas   # seulement nos mesures (quelques minutes)

Deux jeux de questions :
- Olist : de vraies commandes de la base, avec l'agent attendu pour chaque question ;
- Twitter : de vrais messages de clients (data/processed/twitter, lu sans etre modifie).

Mesures :
- Ragas Faithfulness : la reponse ne dit que ce qui est dans les donnees consultees ;
- Ragas Response relevancy : la reponse repond bien a la question ;
- nos mesures : bon agent choisi, aucun chiffre invente (garde-fou), temps de reponse.

Rien n'est garde en base (ROLLBACK a la fin). Resultats : reports/evaluation/
"""
import argparse
import csv
import gzip
import json
import math
import os
import random
import re
import sys
import time
import uuid
import warnings
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))
DOSSIER_TWITTER = RACINE / "data" / "processed" / "twitter"
DOSSIER_RESULTATS = RACINE / "reports" / "evaluation"
MODELE_EMBEDDINGS = "nomic-embed-text"

# Ce que l'assistant sait faire : donne au juge pour qu'il ne penalise pas les phrases d'aide.
CAPACITES = (
    "Assistant capabilities: it can track an order (status, dates, delay), register a complaint "
    "(late delivery, order not received, damaged product, wrong item, refund request), give an update "
    "on a support ticket, and transfer the customer to a human support advisor. Refunds are simulated "
    "and decided by an advisor. It cannot give discounts, promotions or any information that is not in "
    "the store database. Amounts are in Brazilian reais (R$).")

BASE_COMMANDE = ("SELECT c.customer_unique_id, o.order_id FROM orders o "
                 "JOIN customers c ON c.customer_id = o.customer_id ")
COMMANDES = {
    "a_l_heure": BASE_COMMANDE + "WHERE o.order_status = 'delivered' "
    "AND o.order_delivered_customer_date <= o.order_estimated_delivery_date ORDER BY o.order_id LIMIT 1",
    "en_retard": BASE_COMMANDE + "WHERE o.order_status = 'delivered' "
    "AND o.order_delivered_customer_date > o.order_estimated_delivery_date + INTERVAL '3 days' "
    "ORDER BY o.order_id LIMIT 1",
    "en_route": BASE_COMMANDE + "WHERE o.order_status = 'shipped' ORDER BY o.order_id LIMIT 1",
    "annulee": BASE_COMMANDE + "WHERE o.order_status = 'canceled' ORDER BY o.order_id LIMIT 1",
}
CLIENT_TWITTER = (
    "SELECT c.customer_unique_id FROM customers c JOIN orders o ON o.customer_id = c.customer_id "
    "GROUP BY c.customer_unique_id HAVING COUNT(*) = 1 AND MIN(o.order_status) = 'shipped' "
    "ORDER BY c.customer_unique_id LIMIT 1")

# (commande, message, agents acceptes, suite de la conversation precedente ?)
# Une reclamation grave est transferee a un conseiller : "escalation" est alors une bonne reponse.
RECLAMATION = ("complaints", "escalation")
SCENARIOS = [
    ("a_l_heure", "Where is my order {order_id}?", ("tracking",), False),
    ("en_route", "When will my order {order_id} arrive?", ("tracking",), False),
    ("annulee", "What is the status of my order {order_id}?", ("tracking",), False),
    ("en_retard", "My order {order_id} arrived very late, this is not acceptable.", RECLAMATION, False),
    ("en_route", "I still have not received my order {order_id}.", RECLAMATION, False),
    ("a_l_heure", "My order {order_id} arrived damaged, the box was broken.", RECLAMATION, False),
    ("a_l_heure", "I received the wrong item in my order {order_id}.", RECLAMATION, False),
    ("en_retard", "I want a refund for my order {order_id}.", RECLAMATION, False),
    ("en_retard", "Is there any update on my ticket?", ("complaints",), True),
    ("a_l_heure", "I want to talk to a real person, please.", ("escalation",), False),
    ("a_l_heure", "Can you give me a discount code?", ("triage",), False),
]
SCENARIOS_RAPIDES = [0, 3, 5, 7, 9, 10]

MOTS_SUPPORT = re.compile(
    r"\b(orders?|package|parcel|delivery|delivered|deliver|shipping|shipped|refund|tracking|"
    r"arrived|arrive|damaged|broken|missing|wrong item)\b", re.IGNORECASE)


# ----------------------------------------------------------------------------- Twitter
def nettoyer_tweet(texte: str) -> str:
    """Enleve les @pseudos et les liens, puis les espaces en trop."""
    texte = re.sub(r"@\w+", " ", texte)
    texte = re.sub(r"https?://\S+|\[URL\]", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()


def est_message_client(tweet: dict) -> bool:
    """Un message ecrit par un client (pas par une marque), en anglais, qui parle de commande."""
    if str(tweet.get("inbound", "")).lower() != "true":
        return False
    texte = nettoyer_tweet(tweet.get("text", ""))
    if not 25 <= len(texte) <= 280:
        return False
    if sum(c.isascii() for c in texte) / len(texte) < 0.95:
        return False
    return bool(MOTS_SUPPORT.search(texte))


def tweets_clients(chemin: Path, nombre: int, graine: int = 43) -> list[str]:
    """Choisit au hasard (mais toujours les memes) des messages de clients. Lecture seule."""
    candidats = []
    with gzip.open(chemin, "rt", encoding="utf-8") as fichier:
        for ligne in fichier:
            tweet = json.loads(ligne)
            if est_message_client(tweet):
                candidats.append(nettoyer_tweet(tweet["text"]))
    candidats = sorted(set(candidats))
    return random.Random(graine).sample(candidats, min(nombre, len(candidats)))


# ----------------------------------------------------------------------------- mesures
def agent_correct(agent: str, attendus) -> bool | None:
    return None if attendus is None else agent in attendus


def moyenne(valeurs) -> float | None:
    """Moyenne en ignorant les cases vides (None ou NaN = note impossible a calculer)."""
    propres = [float(v) for v in valeurs if v is not None and not (isinstance(v, float) and math.isnan(v))]
    return round(sum(propres) / len(propres), 3) if propres else None


def resume(lignes: list[dict], metriques: list[str]) -> dict:
    routage = [l["agent_ok"] for l in lignes if l["agent_ok"] is not None]
    return {
        "questions": len(lignes),
        "routage": round(sum(routage) / len(routage), 3) if routage else None,
        "sans_invention": round(sum(l["sans_invention"] for l in lignes) / len(lignes), 3) if lignes else None,
        "redige_par_ia": round(sum(l["source"] == "llm" for l in lignes) / len(lignes), 3) if lignes else None,
        "temps_moyen": moyenne([l["secondes"] for l in lignes]),
        "temps_max": max((l["secondes"] for l in lignes), default=None),
        "ragas": {m: moyenne([l.get(m) for l in lignes]) for m in metriques},
        "ragas_non_notes": {m: sum(1 for l in lignes if moyenne([l.get(m)]) is None) for m in metriques},
    }


def pourcent(valeur) -> str:
    return "-" if valeur is None else f"{valeur * 100:.0f} %"


def rapport_markdown(infos: dict, par_jeu: dict) -> str:
    lignes = [
        "# Evaluation du chatbot (Ragas + mesures du projet)",
        "",
        f"- Date : {infos['date']}",
        f"- Modele du chatbot : {infos['modele']} (Ollama, local)",
        (f"- Juge Ragas : {infos['juge']} + embeddings {MODELE_EMBEDDINGS} (Ollama, local), "
         f"Ragas {infos['ragas_version']}" if infos["metriques"] else "- Notation Ragas : non lancee"),
        "",
        "| Mesure | " + " | ".join(par_jeu) + " |",
        "|---|" + "---|" * len(par_jeu),
    ]
    def ligne(nom, cle, format_):
        lignes.append(f"| {nom} | " + " | ".join(format_(r[cle]) for r in par_jeu.values()) + " |")
    ligne("Questions", "questions", str)
    ligne("Bon agent choisi", "routage", pourcent)
    ligne("Reponses sans chiffre invente (garde-fou)", "sans_invention", pourcent)
    ligne("Reponses redigees par l'IA (validees)", "redige_par_ia", pourcent)
    ligne("Temps de reponse moyen (s)", "temps_moyen", lambda v: "-" if v is None else f"{v:.1f}")
    for metrique in infos["metriques"]:
        lignes.append(f"| Ragas {metrique} (0 a 1) | " + " | ".join(
            ("-" if r["ragas"][metrique] is None else f"{r['ragas'][metrique]:.2f}")
            + (f" ({r['ragas_non_notes'][metrique]} non notees)" if r["ragas_non_notes"][metrique] else "")
            for r in par_jeu.values()) + " |")
    lignes += [
        "",
        "Lecture : 1 = parfait. Faithfulness = la reponse ne contient que des informations presentes dans "
        "les donnees consultees par l'agent. Response relevancy = la reponse correspond a la question.",
        "",
        "Limites : le juge est un petit modele local (il peut se tromper ou ne pas reussir a noter une "
        "reponse) ; les messages Twitter visent d'autres marques, l'agent les traite pour un client de demo.",
    ]
    return "\n".join(lignes) + "\n"


# ----------------------------------------------------------------------------- execution
# Les donnees consultees par l'agent, ecrites en phrases simples : un petit juge les lit mieux que du JSON.
FONCTIONNEMENT = (
    "How support works in this store: when the customer reports a problem, the assistant opens a support "
    "ticket for the order, or reuses the open ticket for the same order and problem, and the support team "
    "follows up with the customer in this chat. When the customer asks for a person, or the problem is "
    "serious, the conversation is transferred: the ticket waits for a human advisor, who replies in this "
    "same chat as soon as possible. Refund requests are recorded on the ticket and decided by an advisor "
    "(simulation, no real payment).")
PROBLEMES = {"late_delivery": "late delivery", "not_received": "order not received",
             "damaged_product": "damaged product", "wrong_item": "wrong item received",
             "refund_request": "refund request", "human_request": "the customer asked for a person",
             "other": "other problem"}
ETATS_TICKET = {"open": "open, followed up by the support team",
                "waiting_advisor": "transferred, waiting for a human advisor who will reply in this chat",
                "in_progress": "a human advisor is handling it", "resolved": "resolved", "closed": "closed"}


def montant(valeur) -> str:
    return f"R$ {valeur:.2f}" if isinstance(valeur, (int, float)) else "unknown"


def phrase_commande(f: dict, aujourd_hui) -> str:
    """Les faits d'une commande (faits_suivi) en phrases."""
    phrases = [f"Order {f['order_id']} has the status {f['status']}"
               + (f" ({f['status_message'].rstrip('.')})." if f.get("status_message") else ".")]
    if f.get("purchase_date"):
        phrases.append(f"It was purchased on {f['purchase_date']}.")
    if f.get("handed_to_carrier_date"):
        phrases.append(f"It was handed to the carrier on {f['handed_to_carrier_date']}.")
    if f.get("estimated_delivery_date"):
        phrases.append(f"The estimated delivery date is {f['estimated_delivery_date']}.")
    phrases.append(f"It was delivered on {f['delivered_date']}." if f.get("delivered_date")
                   else "It has not been delivered yet.")
    if f.get("is_late"):
        phrases.append(f"It is {f['days_late']} days late (today is {aujourd_hui}).")
    elif f.get("is_late") is False:
        phrases.append("It is not late.")
    phrases.append(f"It contains {f.get('number_of_items', 0)} item(s), total {montant(f.get('order_total'))}.")
    return " ".join(phrases)


def phrase_ticket(t: dict) -> str:
    texte = (f"Ticket #{t['ticket_id']}"
             + (f" for order {t['order_id']}" if t.get("order_id") else "")
             + f": problem: {PROBLEMES.get(t.get('category'), t.get('category'))}; "
             + f"status: {ETATS_TICKET.get(t.get('status'), t.get('status'))}; priority: {t.get('priority')}")
    if t.get("refund_status") and t["refund_status"] != "none":
        texte += f"; refund: {t['refund_status']} ({montant(t.get('refund_amount'))})"
    return texte + "."


def contextes(conn, client: str, order_id: str | None) -> list[str]:
    """Ce que l'agent pouvait consulter : capacites, fonctionnement, commande(s) et tickets du client."""
    from app import orders, tickets
    from app.agents.graph import faits_suivi

    aujourd_hui = orders.reference_date(conn)
    textes = [CAPACITES, FONCTIONNEMENT, f"Today is {aujourd_hui}."]
    detail = orders.get_order_for_customer(conn, client, order_id) if order_id else None
    if detail:
        textes.append(phrase_commande(faits_suivi(detail), aujourd_hui))
    else:
        commandes = orders.list_orders(conn, client)
        textes.append(f"The customer has {len(commandes)} order(s): " + "; ".join(
            f"order {c['order_id']} (status {c['status']}, purchased on {str(c.get('purchased_at'))[:10]}, "
            f"total {montant(c.get('total_amount'))})" for c in commandes) + ".")
    liste = tickets.list_tickets(conn, client)
    if liste:
        textes.append("The customer's support tickets: " + " ".join(phrase_ticket(t) for t in liste))
    return textes


def executer(conn, llm, questions: list[dict]) -> list[dict]:
    from app.agents.graph import run_turn
    from app.agents.guard import verifier

    lignes, conversation = [], None
    for numero, q in enumerate(questions, 1):
        if not q.get("suite") or conversation is None:
            conversation = uuid.uuid4().hex
        debut = time.perf_counter()
        r = run_turn(conn, llm, q["client"], conversation, q["message"])
        secondes = round(time.perf_counter() - debut, 1)
        ctx = contextes(conn, q["client"], r["order_id"])
        sans_invention, _ = verifier(r["reply"], {"contextes": ctx, "question": q["message"]})
        ligne = {"jeu": q["jeu"], "question": q["message"], "reponse": r["reply"], "contextes": ctx,
                 "agent": r["agent"], "agents_attendus": "/".join(q["attendus"]) if q["attendus"] else "",
                 "agent_ok": agent_correct(r["agent"], q["attendus"]), "source": r["source"],
                 "llm_disponible": r["llm_available"], "sans_invention": sans_invention,
                 "secondes": secondes}
        lignes.append(ligne)
        marque = {True: "OK", False: "??", None: "--"}[ligne["agent_ok"]]
        print(f"[{marque}] {numero:>2}/{len(questions)} {secondes:5.1f} s  {q['jeu']:<7} "
              f"agent={r['agent']:<11} source={r['source']:<8} | {q['message'][:60]}")
    return lignes


def noter_avec_ragas(lignes: list[dict], juge: str) -> tuple[list[str], str]:
    """Ajoute les notes Ragas a chaque ligne. Renvoie (noms des mesures, version de Ragas)."""
    os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")  # pas de statistiques envoyees a Ragas
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    warnings.filterwarnings("ignore", category=FutureWarning)
    warnings.filterwarnings("ignore", module="ragas")
    import ragas
    from langchain_ollama import ChatOllama, OllamaEmbeddings
    from ragas import EvaluationDataset, evaluate
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import Faithfulness, ResponseRelevancy
    from ragas.run_config import RunConfig

    from app.config import get_settings

    reglages = get_settings()
    options = {"model": juge, "base_url": reglages.ollama_base_url, "temperature": 0,
               "num_predict": 1024, "keep_alive": reglages.ollama_keep_alive,
               "client_kwargs": {"timeout": 600}}
    if reglages.ollama_think is not None:
        options["reasoning"] = reglages.ollama_think
    metriques = [Faithfulness(), ResponseRelevancy(strictness=1)]
    jeu = EvaluationDataset.from_list([
        {"user_input": l["question"], "retrieved_contexts": l["contextes"], "response": l["reponse"]}
        for l in lignes])
    print(f"\nNotation Ragas de {len(lignes)} reponses (juge {juge}) : compter 1 a 2 min par reponse...")
    resultat = evaluate(
        dataset=jeu, metrics=metriques,
        llm=LangchainLLMWrapper(ChatOllama(**options)),
        embeddings=LangchainEmbeddingsWrapper(
            OllamaEmbeddings(model=MODELE_EMBEDDINGS, base_url=reglages.ollama_base_url)),
        run_config=RunConfig(max_workers=1, timeout=900, max_retries=2),
        raise_exceptions=False, show_progress=True)
    noms = [m.name for m in metriques]
    for ligne, notes in zip(lignes, resultat.to_pandas().to_dict("records")):
        for nom in noms:
            valeur = notes.get(nom)
            ligne[nom] = None if valeur is None or (isinstance(valeur, float) and math.isnan(valeur)) \
                else round(float(valeur), 3)
    return noms, ragas.__version__


def ecrire_resultats(lignes: list[dict], metriques: list[str], infos: dict) -> Path:
    DOSSIER_RESULTATS.mkdir(parents=True, exist_ok=True)
    colonnes = ["jeu", "question", "agent", "agents_attendus", "agent_ok", "source", "llm_disponible",
                "sans_invention", "secondes", *metriques, "reponse"]
    with open(DOSSIER_RESULTATS / "resultats.csv", "w", newline="", encoding="utf-8") as fichier:
        ecrivain = csv.DictWriter(fichier, fieldnames=colonnes, extrasaction="ignore")
        ecrivain.writeheader()
        ecrivain.writerows(lignes)
    par_jeu = {jeu: resume([l for l in lignes if l["jeu"] == jeu], metriques)
               for jeu in ("Olist", "Twitter") if any(l["jeu"] == jeu for l in lignes)}
    par_jeu["Total"] = resume(lignes, metriques)
    chemin = DOSSIER_RESULTATS / "resume.md"
    chemin.write_text(rapport_markdown({**infos, "metriques": metriques}, par_jeu), encoding="utf-8")
    return chemin


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluation du chatbot avec Ragas")
    parser.add_argument("--rapide", action="store_true", help="6 questions Olist + 3 messages Twitter")
    parser.add_argument("--tweets", type=int, default=8, help="nombre de messages Twitter (defaut 8)")
    parser.add_argument("--juge", default=None, help="modele Ollama qui note (defaut : celui du chatbot)")
    parser.add_argument("--sans-ragas", action="store_true", help="seulement nos mesures, sans notation Ragas")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")

    import psycopg

    from app.agents.llm import OllamaLLM
    from app.config import get_settings
    from load_olist import lire_database_url

    modele = get_settings().ollama_model
    juge = args.juge or modele
    scenarios = [SCENARIOS[i] for i in SCENARIOS_RAPIDES] if args.rapide else SCENARIOS
    nombre_tweets = 3 if args.rapide else args.tweets
    print("=== Evaluation du chatbot - Etape 7 ===\n")

    conn = psycopg.connect(lire_database_url())
    try:
        commandes = {cle: conn.execute(sql).fetchone() for cle, sql in COMMANDES.items()}
        questions = []
        for cle, modele_msg, attendus, suite in scenarios:
            if commandes[cle] is None:
                print(f"(aucune commande du type '{cle}' dans la base : question ignoree)")
                continue
            client, order_id = commandes[cle]
            questions.append({"jeu": "Olist", "client": client, "attendus": attendus, "suite": suite,
                              "message": modele_msg.format(order_id=order_id)})
        client_twitter = conn.execute(CLIENT_TWITTER).fetchone()[0]
        for texte in tweets_clients(DOSSIER_TWITTER / "test.jsonl.gz", nombre_tweets):
            questions.append({"jeu": "Twitter", "client": client_twitter, "attendus": None,
                              "suite": False, "message": texte})

        print(f"1) Le chatbot repond a {len(questions)} questions (modele {modele})...\n")
        lignes = executer(conn, OllamaLLM(), questions)
    finally:
        conn.rollback()  # aucun ticket de l'evaluation n'est garde
        conn.close()

    metriques, version = [], "non utilise"
    if not args.sans_ragas:
        try:
            metriques, version = noter_avec_ragas(lignes, juge)
        except Exception as erreur:  # noqa: BLE001 - on garde nos mesures meme si Ragas echoue
            print(f"\n[ATTENTION] Ragas n'a pas pu noter les reponses : {erreur}")

    from app.observability import vider
    vider()  # envoie a Langfuse les traces de l'evaluation (si Langfuse est configure)

    infos = {"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "modele": modele,
             "juge": juge if metriques else "-", "ragas_version": version}
    chemin = ecrire_resultats(lignes, metriques, infos)
    print("\n" + chemin.read_text(encoding="utf-8"))
    print(f"Resultats detailles : {DOSSIER_RESULTATS / 'resultats.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
Etape 5 - Teste le systeme multi-agents complet avec le VRAI LLM (Ollama).

Usage (depuis la racine du depot, .venv active, base et Ollama lances) :
    python scripts/check_agents.py

Une conversation de 6 messages pour un vrai client Olist. Rien n'est garde en base :
tout est annule a la fin (ROLLBACK). Compter environ 1 a 2 minutes.
"""
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from load_olist import lire_database_url  # noqa: E402

SCENARIO = [
    ("Where is my order {order_id}?", "tracking"),
    ("My order {order_id} arrived damaged, the screen is broken.", "complaints"),
    ("Is there any update on my ticket?", "complaints"),
    ("I would like a refund for order {order_id}.", "complaints"),
    ("Hello!", "triage"),
    ("I want to talk to a real person, please.", "escalation"),
]


def main() -> int:
    import psycopg

    from app.agents.graph import run_turn
    from app.agents.llm import OllamaLLM

    conn = psycopg.connect(lire_database_url())
    try:
        client, order_id = conn.execute(
            "SELECT c.customer_unique_id, o.order_id FROM orders o "
            "JOIN customers c ON c.customer_id = o.customer_id "
            "WHERE o.order_status = 'delivered' ORDER BY o.order_id LIMIT 1").fetchone()
        llm, conversation = OllamaLLM(), uuid.uuid4().hex
        print(f"=== Verification des agents - Etape 5 (client {client}) ===\n")
        bons = 0
        for modele, attendu in SCENARIO:
            message = modele.format(order_id=order_id)
            debut = time.perf_counter()
            reponse = run_turn(conn, llm, client, conversation, message)
            ok = reponse["agent"] == attendu
            bons += ok
            print(f"[{'OK' if ok else '??'}] {time.perf_counter() - debut:5.1f} s  "
                  f"agent={reponse['agent']:<11} source={reponse['source']:<8} "
                  f"ticket={reponse['ticket_id']}")
            print(f"     Client : {message}")
            print(f"     Agent  : {reponse['reply']}\n")
            if not reponse["llm_available"]:
                print("     (Ollama n'a pas repondu : regles de secours utilisees)\n")
    finally:
        conn.rollback()  # aucun ticket de ce test n'est garde
        conn.close()

    if bons >= len(SCENARIO) - 1:
        print(f"TOUT EST OK : {bons}/{len(SCENARIO)} messages traites par le bon agent.")
        return 0
    print(f"Seulement {bons}/{len(SCENARIO)} bons agents. Colle toute cette sortie dans le chat.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

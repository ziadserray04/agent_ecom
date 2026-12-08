"""
Etape 5 - Discute avec l'assistant dans le terminal (vrai LLM Ollama, vraie base).

Usage (depuis la racine du depot, .venv active, base et Ollama lances) :
    python scripts/chat_cli.py                      (client choisi automatiquement)
    python scripts/chat_cli.py <customer_unique_id>

Tape "quit" pour sortir. Attention : les tickets crees ici sont REELLEMENT enregistres.
"""
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from load_olist import lire_database_url  # noqa: E402


def main() -> int:
    import psycopg

    from app.agents.graph import run_turn
    from app.agents.llm import OllamaLLM

    url = lire_database_url()
    with psycopg.connect(url) as conn:
        if len(sys.argv) > 1:
            client = sys.argv[1]
        else:
            client = conn.execute(
                "SELECT c.customer_unique_id FROM customers c "
                "JOIN orders o ON o.customer_id = c.customer_id "
                "GROUP BY c.customer_unique_id HAVING count(*) >= 2 "
                "ORDER BY c.customer_unique_id LIMIT 1").fetchone()[0]
        commandes = conn.execute(
            "SELECT o.order_id, o.order_status FROM orders o "
            "JOIN customers c ON c.customer_id = o.customer_id "
            "WHERE c.customer_unique_id = %s ORDER BY o.order_purchase_timestamp DESC",
            (client,)).fetchall()
    if not commandes:
        print(f"Client inconnu : {client}")
        return 1

    print(f"Client : {client}")
    for order_id, statut in commandes:
        print(f"  commande {order_id} ({statut})")
    print('Ecris en anglais. Tape "quit" pour sortir.\n')

    llm, conversation = OllamaLLM(), uuid.uuid4().hex
    while True:
        try:
            message = input("You   : ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if message.lower() in ("quit", "exit"):
            break
        if not message:
            continue
        debut = time.perf_counter()
        with psycopg.connect(url) as conn:  # une transaction par message (validee a la fin)
            reponse = run_turn(conn, llm, client, conversation, message)
        print(f"Agent : {reponse['reply']}")
        print(f"        [{reponse['agent']} | {reponse['source']} | ticket {reponse['ticket_id']} | "
              f"{time.perf_counter() - debut:.1f} s]\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

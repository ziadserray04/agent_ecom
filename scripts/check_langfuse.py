"""
Etape 7 - Verifie la connexion a Langfuse et envoie UNE trace de test.

Usage (depuis la racine du depot, .venv active, base et Ollama lances) :
    python scripts/check_langfuse.py

Les cles ne sont jamais affichees. La question de test est posee dans une transaction
annulee : rien n'est garde en base.
"""
import os
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))
load_dotenv(RACINE / ".env")
CLIENT_DEMO = "00172711b30d52eea8b313a7f2cced02"


def ligne(bon: bool, texte: str) -> bool:
    print(("[OK]     " if bon else "[ERREUR] ") + texte)
    return bon


def main() -> int:
    print("=== Verification de Langfuse - Etape 7 ===\n")
    from app.observability import langfuse_active, vider

    publique = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secrete = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    adresse = os.getenv("LANGFUSE_BASE_URL", "").strip() or "(absente)"
    bon = ligne(publique.startswith("pk-lf-"), "LANGFUSE_PUBLIC_KEY presente (commence par pk-lf-)")
    bon &= ligne(secrete.startswith("sk-lf-"), "LANGFUSE_SECRET_KEY presente (commence par sk-lf-)")
    bon &= ligne(adresse.startswith("https://"), f"LANGFUSE_BASE_URL = {adresse}")
    bon &= ligne(langfuse_active(), "Langfuse active (LANGFUSE_ENABLED n'est pas a false)")
    if not bon:
        print("\nCorrige le fichier .env, puis relance ce script.")
        return 1

    from langfuse import get_client

    try:
        connecte = bool(get_client().auth_check())
    except Exception as erreur:  # noqa: BLE001 - on affiche simplement la cause
        print(f"         {erreur}")
        connecte = False
    if not ligne(connecte, "Connexion au projet Langfuse (cles acceptees)"):
        print("\nVerifie les cles, et la region : Europe = https://cloud.langfuse.com")
        return 1

    import psycopg

    from app.agents.graph import run_turn
    from app.agents.llm import OllamaLLM
    from load_olist import lire_database_url

    conversation = "check-langfuse-" + uuid.uuid4().hex[:8]
    conn = psycopg.connect(lire_database_url())
    try:
        reponse = run_turn(conn, OllamaLLM(), CLIENT_DEMO, conversation, "Where is my order?")
    finally:
        conn.rollback()
        conn.close()
    ligne(True, f"Question posee au chatbot (agent={reponse['agent']})")
    vider()
    ligne(True, "Trace envoyee a Langfuse")
    print(f"\nOuvre Langfuse > Tracing : une trace 'support-chat' doit apparaitre (session {conversation}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

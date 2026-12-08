"""
Etape 5 - Verifie que le LLM local (Ollama) repond et comprend les demandes des clients.

Usage (depuis la racine du depot, avec le .venv active, Ollama lance) :
    python scripts/check_llm.py

Le 1er appel est lent : Ollama charge le modele en memoire (jusqu'a 1 minute).
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.agents.guard import verifier  # noqa: E402
from app.agents.llm import OllamaLLM  # noqa: E402
from app.config import get_settings  # noqa: E402

CAS = [
    ("Where is my order? I ordered it two weeks ago.", "order_tracking"),
    ("My package arrived damaged, the screen is broken.", "complaint"),
    ("I want to talk to a real person, please.", "human_handoff"),
    ("Is there any update on my ticket?", "ticket_status"),
    ("I would like a refund for my last order.", "complaint"),
    ("Hi! What's the weather like today?", "other"),
]

FAITS_EXEMPLE = {
    "order_id": "bb874c45df1a3c97842d52f31efee99a",
    "status": "shipped",
    "status_message": "Your order has been handed to the carrier and is on its way.",
    "estimated_delivery": "2018-08-22",
    "is_late": True,
    "days_late": 5,
}


def main() -> int:
    settings = get_settings()
    print(f"=== Verification du LLM local - Etape 5 ({settings.ollama_model} sur {settings.ollama_base_url}) ===")
    llm = OllamaLLM()

    bons = 0
    for message, attendu in CAS:
        debut = time.perf_counter()
        try:
            resultat = llm.classify(message, [])
        except Exception as exc:  # Ollama arrete, modele absent, delai depasse...
            print(f"\nERREUR : Ollama ne repond pas ({type(exc).__name__} : {exc})")
            print(f"-> Verifie qu'Ollama est lance, puis :  ollama pull {settings.ollama_model}")
            return 1
        ok = resultat.intent == attendu
        bons += ok
        print(f"[{'OK' if ok else '??'}] {time.perf_counter() - debut:5.1f} s  "
              f"{resultat.intent:<15} {resultat.complaint_category:<16} <- {message}")

    debut = time.perf_counter()
    reponse = llm.write("Tell the customer the current status of the order.", FAITS_EXEMPLE,
                        "Where is my order?")
    fidele, inventes = verifier(reponse, FAITS_EXEMPLE)
    print(f"\nReponse redigee en {time.perf_counter() - debut:.1f} s :\n   {reponse}")
    print("Garde-fou : " + ("reponse fidele aux faits" if fidele
                            else f"elements inventes {inventes} -> le template serait utilise"))

    print()
    if bons >= len(CAS) - 1:
        print(f"TOUT EST OK : le LLM comprend {bons}/{len(CAS)} demandes.")
        return 0
    print(f"Seulement {bons}/{len(CAS)} demandes comprises. Colle toute cette sortie dans le chat.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

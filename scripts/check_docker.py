"""
Etape 7 - Verifie l'application lancee dans Docker (docker compose up -d --build).

Usage (depuis la racine du depot, .venv active) :
    python scripts/check_docker.py

Verifie que : l'API du projet repond, le site peut l'appeler (CORS), un client se connecte,
le chatbot repond en joignant Ollama depuis Docker, la console conseiller s'ouvre,
et le site web est servi. Aucun ticket n'est cree.
"""
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent
load_dotenv(RACINE / ".env")

API = "http://127.0.0.1:8000"
SITE = "http://127.0.0.1:3000"
ORIGINE_SITE = "http://localhost:3000"
CLIENT_DEMO = "00172711b30d52eea8b313a7f2cced02"


def main() -> int:
    print("=== Verification de l'application dans Docker - Etape 7 ===\n")
    http = httpx.Client(timeout=180)
    jeton = {}

    def api_du_projet():
        reponse = http.get(f"{API}/health")
        reponse.raise_for_status()
        if reponse.json().get("database") != "ok":
            raise RuntimeError("ce n'est pas l'API du projet (un autre programme utilise le port 8000 ?)")
        return "API du projet, base de donnees joignable"

    def cors():
        reponse = http.options(f"{API}/chat", headers={
            "Origin": ORIGINE_SITE, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type"})
        if reponse.headers.get("access-control-allow-origin") != ORIGINE_SITE:
            raise RuntimeError(f"le site {ORIGINE_SITE} n'est pas autorise : verifie FRONTEND_ORIGINS dans .env")
        return f"le site {ORIGINE_SITE} a le droit d'appeler l'API"

    def connexion_client():
        reponse = http.post(f"{API}/auth/demo-login", json={"customer_unique_id": CLIENT_DEMO})
        reponse.raise_for_status()
        jeton["client"] = {"Authorization": f"Bearer {reponse.json()['access_token']}"}
        reponse = http.get(f"{API}/me/orders", headers=jeton["client"])
        reponse.raise_for_status()
        return f"{len(reponse.json()['orders'])} commande(s) pour le client de demo"

    def chatbot_et_ollama():
        debut = time.perf_counter()
        reponse = http.post(f"{API}/chat", headers=jeton["client"],
                            json={"message": "I have a question about my last purchase."})
        reponse.raise_for_status()
        donnees = reponse.json()
        if not donnees["llm_available"]:
            raise RuntimeError("l'API ne joint pas Ollama depuis Docker (Ollama est-il lance ? "
                               "voir OLLAMA_HOST dans les erreurs frequentes)")
        return f"agent={donnees['agent']}, {time.perf_counter() - debut:.1f} s"

    def console_conseiller():
        code = os.getenv("ADVISOR_CODE", "").strip()
        if not code:
            raise RuntimeError("ADVISOR_CODE absent du .env")
        reponse = http.post(f"{API}/auth/advisor-login", json={"code": code})
        reponse.raise_for_status()
        entete = {"Authorization": f"Bearer {reponse.json()['access_token']}"}
        reponse = http.get(f"{API}/advisor/tickets", headers=entete)
        reponse.raise_for_status()
        return f"{len(reponse.json()['tickets'])} ticket(s) dans la console"

    def site_web():
        reponse = http.get(SITE, follow_redirects=True)
        reponse.raise_for_status()
        if "Support Center" not in reponse.text:
            raise RuntimeError("la page recue n'est pas celle du projet")
        return "page de connexion servie"

    verifications = [
        ("API", api_du_projet),
        ("CORS", cors),
        ("Connexion client", connexion_client),
        ("Chatbot + Ollama", chatbot_et_ollama),
        ("Console conseiller", console_conseiller),
        ("Site web", site_web),
    ]
    bons = 0
    for nom, verification in verifications:
        try:
            detail = verification()
            bons += 1
            print(f"[OK]     {nom:<20} {detail}")
        except (httpx.HTTPError, RuntimeError, KeyError) as erreur:
            print(f"[ERREUR] {nom:<20} {erreur}")
    print(f"\n{bons}/{len(verifications)} verifications reussies.")
    return 0 if bons == len(verifications) else 1


if __name__ == "__main__":
    sys.exit(main())

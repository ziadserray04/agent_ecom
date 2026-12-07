"""
Etape 3 - Verifie l'API en conditions reelles (uvicorn doit tourner dans une autre fenetre).

Usage (depuis la racine du depot, avec le .venv active) :
    python scripts/check_api.py

Le script choisit dans la base un client qui a plusieurs commandes et une commande
d'un AUTRE client, puis verifie : connexion, liste, detail, et surtout qu'un client
ne peut jamais voir les commandes des autres. Code retour 0 si tout est OK, 1 sinon.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

from load_olist import lire_database_url

BASE = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
# Pas de proxy pour parler a l'API locale (utile sur un PC d'entreprise).
OUVREUR = urllib.request.build_opener(urllib.request.ProxyHandler({}))
echecs = 0


def resultat(ok: bool, nom: str, detail: str) -> None:
    global echecs
    etiquette = "[OK]    " if ok else "[ERREUR]"
    print(f"{etiquette} {nom:<30} {detail}")
    if not ok:
        echecs += 1


def lire_json(brut: bytes):
    try:
        return json.loads(brut or b"null")
    except ValueError:
        return brut.decode("utf-8", errors="replace")


def appel(methode: str, chemin: str, corps: dict | None = None, jeton: str | None = None):
    """Envoie une requete HTTP a l'API et renvoie (code HTTP, reponse JSON)."""
    donnees = None if corps is None else json.dumps(corps).encode("utf-8")
    requete = urllib.request.Request(BASE + chemin, data=donnees, method=methode)
    if donnees is not None:
        requete.add_header("Content-Type", "application/json")
    if jeton:
        requete.add_header("Authorization", f"Bearer {jeton}")
    try:
        with OUVREUR.open(requete, timeout=15) as reponse:
            return reponse.status, lire_json(reponse.read())
    except urllib.error.HTTPError as erreur:
        return erreur.code, lire_json(erreur.read())
    except urllib.error.URLError as erreur:
        raise SystemExit(
            f"ERREUR : API injoignable sur {BASE} ({erreur.reason}).\n"
            "Lance d'abord uvicorn dans une autre fenetre PowerShell (etape 3.6).")


def champ(corps, cle: str):
    return corps.get(cle) if isinstance(corps, dict) else None


def echantillons():
    """Un client avec au moins 2 commandes, ses commandes, le total de la 1re, et une commande d'un autre client."""
    import psycopg

    with psycopg.connect(lire_database_url()) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT c.customer_unique_id FROM customers c "
            "JOIN orders o ON o.customer_id = c.customer_id "
            "GROUP BY c.customer_unique_id HAVING count(*) >= 2 "
            "ORDER BY c.customer_unique_id LIMIT 1")
        client = cur.fetchone()[0]
        cur.execute(
            "SELECT o.order_id, o.order_status FROM orders o "
            "JOIN customers c ON c.customer_id = o.customer_id "
            "WHERE c.customer_unique_id = %s ORDER BY o.order_id", (client,))
        commandes = cur.fetchall()
        cur.execute(
            "SELECT COALESCE(sum(price + freight_value), 0) FROM order_items WHERE order_id = %s",
            (commandes[0][0],))
        total = float(cur.fetchone()[0])
        cur.execute(
            "SELECT o.order_id FROM orders o "
            "JOIN customers c ON c.customer_id = o.customer_id "
            "WHERE c.customer_unique_id <> %s ORDER BY o.order_id LIMIT 1", (client,))
        autre = cur.fetchone()[0]
    return client, commandes, total, autre


def fin() -> int:
    print()
    if echecs == 0:
        print("TOUT EST OK : l'etape 3 est terminee.")
        return 0
    print(f"{echecs} point(s) a corriger. Colle toute cette sortie dans le chat.")
    return 1


def main() -> int:
    client, commandes, total, autre = echantillons()
    premiere, statut = commandes[0]
    print(f"=== Verification de l'API - Etape 3 ({BASE}) ===")
    print(f"Client de test : {client} ({len(commandes)} commandes)\n")

    code, corps = appel("GET", "/health")
    resultat(code == 200 and champ(corps, "database") == "ok", "GET /health", f"{code}")

    code, _ = appel("POST", "/auth/demo-login", {"customer_unique_id": "0" * 32})
    resultat(code == 401, "Connexion client inconnu", f"{code} (attendu 401)")

    code, corps = appel("POST", "/auth/demo-login", {"customer_unique_id": client})
    jeton = champ(corps, "access_token") if code == 200 else None
    resultat(bool(jeton), "Connexion client", f"{code}, jeton {'recu' if jeton else 'absent'}")
    if not jeton:
        return fin()

    code, _ = appel("GET", "/me/orders")
    resultat(code == 401, "Liste sans jeton", f"{code} (attendu 401)")

    code, _ = appel("GET", "/me/orders", jeton=jeton[:-4] + "abcd")
    resultat(code == 401, "Liste avec jeton falsifie", f"{code} (attendu 401)")

    code, corps = appel("GET", "/me/orders", jeton=jeton)
    nb = len(champ(corps, "orders") or []) if code == 200 else -1
    resultat(nb == len(commandes), "Liste de ses commandes", f"{nb} en API / {len(commandes)} en base")

    code, detail = appel("GET", f"/me/orders/{premiere}", jeton=jeton)
    resultat(code == 200 and champ(detail, "status") == statut, "Detail de sa commande",
             f"{code}, statut {champ(detail, 'status')} / base {statut}")
    total_api = champ(detail, "order_total")
    resultat(total_api is not None and abs(total_api - total) < 0.01, "Total de la commande",
             f"{total_api} / base {total:.2f}")

    code, _ = appel("GET", f"/me/orders/{autre}", jeton=jeton)
    resultat(code == 404, "Commande d'un AUTRE client", f"{code} (attendu 404 : isolation)")

    code, _ = appel("GET", "/me/orders/" + "f" * 32, jeton=jeton)
    resultat(code == 404, "Commande inexistante", f"{code} (attendu 404)")

    code, _ = appel("GET", "/me/orders/pas-un-identifiant", jeton=jeton)
    resultat(code == 422, "Identifiant mal forme", f"{code} (attendu 422)")

    if isinstance(detail, dict):
        print(f"\nExemple de reponse pour {premiere} :")
        print(f"   {detail.get('status_message')}")
        print(f"   livraison estimee : {detail.get('estimated_delivery')}  |  "
              f"en retard : {detail.get('is_late')} ({detail.get('days_late')} j)  |  "
              f"date de reference : {detail.get('reference_date')}")
    return fin()


if __name__ == "__main__":
    sys.exit(main())

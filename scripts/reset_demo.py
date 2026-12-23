"""
Etape 7 - Remet les tickets de demo a zero (avant une repetition ou la soutenance).

Usage (depuis la racine du depot, .venv active, base Docker demarree) :
    python scripts/reset_demo.py          # tickets des 2 clients de demo
    python scripts/reset_demo.py --tous   # TOUS les tickets de la base

Pourquoi : un ticket encore ouvert est reutilise (pas de doublon). Une reclamation deja
faite pendant une repetition ne declencherait donc plus de transfert devant le jury.

Ne touche ni aux commandes Olist, ni aux fichiers du dossier data/.
Demande de taper OUI avant de supprimer.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from load_olist import lire_database_url  # noqa: E402

# Memes clients que les boutons "Demo mode" de la page de connexion (frontend/app/page.js).
CLIENTS_DEMO = [
    "00172711b30d52eea8b313a7f2cced02",
    "205d5aa158338f2b733a07326aae8c87",
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Supprime les tickets de demo.")
    parser.add_argument("--tous", action="store_true", help="supprimer TOUS les tickets de la base")
    parser.add_argument("--oui", action="store_true", help="ne pas demander de confirmation")
    args = parser.parse_args()

    import psycopg

    from app import tickets

    cible = "TOUS les tickets" if args.tous else "les tickets des 2 clients de demo"
    if not args.oui:
        reponse = input(f"Supprimer {cible} ? Tape OUI pour confirmer : ")
        if reponse.strip() != "OUI":
            print("Annule : rien n'a ete supprime.")
            return 1

    with psycopg.connect(lire_database_url()) as conn:
        nombre = tickets.delete_tickets(conn, None if args.tous else CLIENTS_DEMO)
    print(f"[OK] {nombre} ticket(s) supprime(s) ({cible}).")
    print("     Les commandes Olist ne sont pas touchees.")
    print("     Recharge le site (F5) pour commencer une nouvelle conversation.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

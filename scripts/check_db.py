"""
Etape 2 - Verifie la base PostgreSQL apres le chargement.

Usage (depuis la racine du depot, avec le .venv active) :
    python scripts/check_db.py

Controle que chaque table contient exactement autant de lignes que son fichier CSV,
puis quelques regles de coherence. Code retour 0 si tout est OK, 1 sinon.
"""
from __future__ import annotations

import sys

from load_olist import TABLES, compter_lignes_csv, lire_database_url, trouver_fichiers

COMMANDES_ATTENDUES = 99_441

# (description, requete SQL qui renvoie un nombre, condition pour que ce soit OK)
CONTROLES = [
    (f"Commandes = {COMMANDES_ATTENDUES}",
     "SELECT count(*) FROM orders",
     lambda n: n == COMMANDES_ATTENDUES),
    ("Commandes sans client",
     "SELECT count(*) FROM orders o LEFT JOIN customers c USING (customer_id) "
     "WHERE c.customer_id IS NULL",
     lambda n: n == 0),
    ("Commandes sans date d'achat",
     "SELECT count(*) FROM orders WHERE order_purchase_timestamp IS NULL",
     lambda n: n == 0),
    ("Clients avec plusieurs commandes",
     "SELECT count(*) FROM (SELECT customer_unique_id FROM customers "
     "GROUP BY customer_unique_id HAVING count(*) > 1) t",
     lambda n: n > 0),
]

echecs = 0


def resultat(ok: bool, nom: str, detail: str) -> None:
    global echecs
    etiquette = "[OK]    " if ok else "[ERREUR]"
    print(f"{etiquette} {nom:<34} {detail}")
    if not ok:
        echecs += 1


def main() -> int:
    import psycopg

    fichiers = trouver_fichiers()
    print("=== Verification de la base - Etape 2 ===")
    with psycopg.connect(lire_database_url()) as conn, conn.cursor() as cur:
        # 1) Meme nombre de lignes que dans les fichiers CSV
        for table, nom, _, _ in TABLES:
            if nom not in fichiers:
                continue
            attendu = compter_lignes_csv(fichiers[nom])
            cur.execute(f"SELECT count(*) FROM {table}")
            en_base = cur.fetchone()[0]
            resultat(en_base == attendu, f"Table {table}", f"{en_base} en base / {attendu} dans le CSV")

        # 2) Regles de coherence
        for nom, requete, condition in CONTROLES:
            cur.execute(requete)
            n = cur.fetchone()[0]
            resultat(condition(n), nom, str(n))

        # 3) Informations utiles pour l'etape 3 (pas des tests)
        print("\nRepartition des statuts de commande :")
        cur.execute("SELECT order_status, count(*) FROM orders GROUP BY 1 ORDER BY 2 DESC")
        for statut, n in cur.fetchall():
            print(f"   {statut:<12} {n:>7}")

        cur.execute(
            "SELECT c.customer_unique_id, o.order_id, o.order_status "
            "FROM orders o JOIN customers c USING (customer_id) "
            "WHERE o.order_status = 'shipped' ORDER BY o.order_id LIMIT 1")
        exemple = cur.fetchone()
        if exemple:
            print(f"\nExemple pour l'etape 3 : client {exemple[0]}")
            print(f"                         commande {exemple[1]} ({exemple[2]})")

    print()
    if echecs == 0:
        print("TOUT EST OK : l'etape 2 est terminee.")
        return 0
    print(f"{echecs} point(s) a corriger. Colle toute cette sortie dans le chat.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

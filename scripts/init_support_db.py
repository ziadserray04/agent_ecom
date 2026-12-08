"""
Etape 5 - Cree les tables du support client (tickets, ticket_events) si elles n'existent pas.

Usage (depuis la racine du depot, avec le .venv active) :
    python scripts/init_support_db.py

Rejouable : les tickets deja crees sont conserves.
"""
import sys

from load_olist import RACINE, lire_database_url


def main() -> int:
    import psycopg

    sql = (RACINE / "db" / "support_schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(lire_database_url()) as conn:
        conn.execute(sql)
        nb = conn.execute("SELECT count(*) FROM tickets").fetchone()[0]
    print(f"[OK] Tables support pretes : tickets ({nb} ticket(s)), ticket_events")
    return 0


if __name__ == "__main__":
    sys.exit(main())

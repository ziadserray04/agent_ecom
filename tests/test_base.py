"""Tests de la base PostgreSQL chargee a l'etape 2 (marques "db")."""
import pytest

from app.orders import STATUS_MESSAGES
from load_olist import TABLES, compter_lignes_csv, trouver_fichiers

pytestmark = pytest.mark.db
FICHIERS = trouver_fichiers()


@pytest.mark.parametrize("table, nom", [(t, n) for t, n, _, _ in TABLES if n in FICHIERS])
def test_table_identique_au_csv(compter, table, nom):
    assert compter(f"SELECT count(*) FROM {table}") == compter_lignes_csv(FICHIERS[nom])


def test_99441_commandes(compter):
    assert compter("SELECT count(*) FROM orders") == 99_441


def test_chaque_commande_a_un_client(compter):
    assert compter(
        "SELECT count(*) FROM orders o LEFT JOIN customers c ON c.customer_id = o.customer_id "
        "WHERE c.customer_id IS NULL") == 0


def test_chaque_statut_en_base_a_un_message(db):
    """Si un statut n'avait pas de message, l'agent serait tente d'improviser."""
    with db.cursor() as cur:
        cur.execute("SELECT DISTINCT order_status FROM orders")
        statuts = {ligne[0] for ligne in cur.fetchall()}
    assert statuts <= set(STATUS_MESSAGES)

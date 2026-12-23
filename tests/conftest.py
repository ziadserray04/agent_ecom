"""
Configuration commune des tests (pytest).

- Les tests "unitaires" n'ont besoin de rien (ni base, ni serveur).
- Les tests marques "db" utilisent la base PostgreSQL de Docker : si elle est
  arretee, ils sont SAUTES (skipped) avec un message, au lieu de planter.
- L'API est testee avec TestClient : pas besoin de lancer uvicorn.
"""
import os
from pathlib import Path

import pytest
from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent

# Valeurs du .env ; a defaut (ex. sur une autre machine), des valeurs de test.
# Les tests n'envoient jamais de traces a Langfuse (fixe AVANT de lire le .env, qui ne l'ecrase pas).
os.environ["LANGFUSE_ENABLED"] = "false"
# Notre modele d'intentions est desactive : les tests restent previsibles meme apres un entrainement.
# (tests/test_modele_intentions.py l'active avec un petit modele d'essai.)
os.environ["INTENT_MODEL_ENABLED"] = "false"
load_dotenv(RACINE / ".env")
os.environ.setdefault("DATABASE_URL", "postgresql://agent:change_me_local@localhost:5433/agent_ecom")
os.environ.setdefault("JWT_SECRET", "test-secret-" + "0" * 40)


@pytest.fixture(scope="session")
def db():
    """Connexion PostgreSQL partagee par tous les tests (lecture seule)."""
    import psycopg

    try:
        conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("Base PostgreSQL injoignable : lance  docker compose up -d db")
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def compter(db):
    """compter(sql, params) -> le nombre renvoye par une requete SELECT count(*)/sum(...)."""
    def _compter(sql: str, params: tuple = ()):
        with db.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()[0]
    return _compter


@pytest.fixture(scope="session")
def echantillon(db):
    """Un client avec au moins 2 commandes, ses commandes, et une commande d'un AUTRE client."""
    with db.cursor() as cur:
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
            "SELECT o.order_id FROM orders o "
            "JOIN customers c ON c.customer_id = o.customer_id "
            "WHERE c.customer_unique_id <> %s ORDER BY o.order_id LIMIT 1", (client,))
        autre_commande = cur.fetchone()[0]
    return {"client": client, "commandes": commandes, "autre_commande": autre_commande}


@pytest.fixture(scope="session")
def api(db):
    """Client HTTP de test branche directement sur l'application FastAPI."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="session")
def entetes(api, echantillon):
    """En-tetes HTTP avec le jeton du client de test."""
    reponse = api.post("/auth/demo-login", json={"customer_unique_id": echantillon["client"]})
    assert reponse.status_code == 200, reponse.text
    return {"Authorization": f"Bearer {reponse.json()['access_token']}"}


@pytest.fixture(scope="session")
def schema_support(db):
    """Cree les tables du support (tickets) si besoin : rejouable, ne supprime rien."""
    db.execute((RACINE / "db" / "support_schema.sql").read_text(encoding="utf-8"))


@pytest.fixture
def tx(schema_support):
    """Connexion dont TOUT est annule a la fin du test : aucun ticket de test ne reste en base."""
    import psycopg

    conn = psycopg.connect(os.environ["DATABASE_URL"])
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()

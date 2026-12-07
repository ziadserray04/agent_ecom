"""Connexion a PostgreSQL : une connexion par requete HTTP (simple, suffisant pour le prototype)."""
from collections.abc import Iterator

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings


def get_conn() -> Iterator[psycopg.Connection]:
    """Dependance FastAPI : ouvre une connexion pour la requete, puis la ferme."""
    with psycopg.connect(get_settings().database_url, row_factory=dict_row) as conn:
        yield conn

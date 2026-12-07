"""Tests unitaires des regles metier (retard, messages) et des jetons : aucun besoin de la base."""
from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app import orders, security
from app.config import get_settings

AUJOURD_HUI = date(2018, 9, 5)
STATUTS_OLIST = ["created", "approved", "invoiced", "processing",
                 "shipped", "delivered", "canceled", "unavailable"]


@pytest.mark.parametrize("statut, estimee, livree, attendu", [
    ("delivered", datetime(2018, 1, 10), datetime(2018, 1, 12, 9), (True, 2)),
    ("delivered", datetime(2018, 1, 10), datetime(2018, 1, 8), (False, 0)),
    ("shipped", datetime(2018, 9, 1), None, (True, 4)),
    ("shipped", datetime(2018, 9, 10), None, (False, 0)),
    ("canceled", datetime(2018, 9, 1), None, (None, None)),
    ("shipped", None, None, (None, None)),
])
def test_calcul_du_retard(statut, estimee, livree, attendu):
    assert orders.delivery_status(statut, estimee, livree, AUJOURD_HUI) == attendu


@pytest.mark.parametrize("statut", STATUTS_OLIST)
def test_chaque_statut_olist_a_un_message(statut):
    assert orders.STATUS_MESSAGES[statut]


def jeton_brut(payload: dict, secret: str | None = None) -> str:
    return jwt.encode(payload, secret or get_settings().jwt_secret, algorithm="HS256")


def test_jeton_valide():
    jeton, duree = security.create_token("abc", role="customer")
    assert duree == get_settings().jwt_expire_minutes * 60
    assert security.decode_token(jeton)["sub"] == "abc"


def test_jeton_signe_avec_une_autre_cle_refuse():
    faux = jeton_brut({"sub": "abc", "role": "customer"}, secret="pas-la-bonne-cle-" + "x" * 32)
    with pytest.raises(HTTPException) as erreur:
        security.decode_token(faux)
    assert erreur.value.status_code == 401


def test_jeton_expire_refuse():
    expire = jeton_brut({"sub": "abc", "role": "customer",
                         "exp": datetime.now(timezone.utc) - timedelta(minutes=1)})
    with pytest.raises(HTTPException) as erreur:
        security.decode_token(expire)
    assert erreur.value.detail == "Token expired"


def test_jeton_d_un_autre_role_refuse():
    jeton, _ = security.create_token("abc", role="agent")
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=jeton)
    with pytest.raises(HTTPException) as erreur:
        security.get_current_customer(credentials)
    assert erreur.value.status_code == 403

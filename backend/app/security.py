"""Jetons de connexion (JWT signes) : un client ne peut agir que pour lui-meme."""
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

ALGORITHME = "HS256"
bearer = HTTPBearer(auto_error=False)


def create_token(subject: str, role: str) -> tuple[str, int]:
    """Cree un jeton signe pour 'subject' (ex. un customer_unique_id). Renvoie (jeton, duree en s)."""
    settings = get_settings()
    duree = timedelta(minutes=settings.jwt_expire_minutes)
    maintenant = datetime.now(timezone.utc)
    payload = {"sub": subject, "role": role, "iat": maintenant, "exp": maintenant + duree}
    jeton = jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHME)
    return jeton, int(duree.total_seconds())


def _refus(message: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, message, headers={"WWW-Authenticate": "Bearer"})


def decode_token(jeton: str) -> dict:
    try:
        return jwt.decode(jeton, get_settings().jwt_secret, algorithms=[ALGORITHME])
    except jwt.ExpiredSignatureError:
        raise _refus("Token expired")
    except jwt.InvalidTokenError:
        raise _refus("Invalid token")


def get_current_customer(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    """Dependance FastAPI : renvoie le customer_unique_id du jeton, sinon refuse la requete."""
    if credentials is None:
        raise _refus("Missing token")
    payload = decode_token(credentials.credentials)
    if payload.get("role") != "customer" or not payload.get("sub"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Customer access only")
    return payload["sub"]


def get_current_advisor(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    """Dependance FastAPI : n'accepte que les jetons du role conseiller (advisor)."""
    if credentials is None:
        raise _refus("Missing token")
    payload = decode_token(credentials.credentials)
    if payload.get("role") != "advisor":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Advisor access only")
    return payload.get("sub") or "advisor"

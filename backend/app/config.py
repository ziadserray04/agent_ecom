"""Configuration lue dans le fichier .env (racine du depot) ou dans les variables d'environnement."""
import os
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parents[2]
load_dotenv(RACINE / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    jwt_expire_minutes: int
    demo_today: date | None
    ollama_base_url: str
    ollama_model: str
    ollama_think: bool | None
    ollama_timeout: float
    ollama_keep_alive: str
    ollama_max_tokens: int
    llm_writing: bool
    advisor_code: str


def _bool_ou_rien(valeur: str) -> bool | None:
    """'false' -> False ; 'true' -> True ; vide -> None (parametre non envoye a Ollama)."""
    valeur = valeur.strip().lower()
    if valeur in ("", "none"):
        return None
    return valeur in ("1", "true", "yes", "oui")


@lru_cache
def get_settings() -> Settings:
    database_url = os.getenv("DATABASE_URL", "").strip()
    jwt_secret = os.getenv("JWT_SECRET", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL manquant dans .env")
    if len(jwt_secret) < 32 or jwt_secret.startswith("change_me"):
        raise RuntimeError("JWT_SECRET manquant ou non genere dans .env (voir .env.example)")
    demo_today = os.getenv("DEMO_TODAY", "").strip()
    return Settings(
        database_url=database_url,
        jwt_secret=jwt_secret,
        jwt_expire_minutes=int(os.getenv("JWT_EXPIRE_MINUTES", "60")),
        demo_today=date.fromisoformat(demo_today) if demo_today else None,
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip(),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen3.5:4b").strip(),
        ollama_think=_bool_ou_rien(os.getenv("OLLAMA_THINK", "false")),
        ollama_timeout=float(os.getenv("OLLAMA_TIMEOUT", "120")),
        ollama_keep_alive=os.getenv("OLLAMA_KEEP_ALIVE", "30m").strip(),
        ollama_max_tokens=int(os.getenv("OLLAMA_MAX_TOKENS", "160")),
        llm_writing=_bool_ou_rien(os.getenv("LLM_WRITING", "true")) is not False,
        advisor_code=os.getenv("ADVISOR_CODE", "").strip(),
    )


def frontend_origins() -> list[str]:
    """Adresses de l'interface web autorisees a appeler l'API (CORS)."""
    valeur = os.getenv("FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [origine.strip() for origine in valeur.split(",") if origine.strip()]

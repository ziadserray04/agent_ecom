# Etape 7 : image de l'API (FastAPI + agents LangGraph).
# Construite depuis la racine du depot par :  docker compose build api
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 1) Les dependances d'abord : Docker les garde en cache si requirements.txt ne change pas.
COPY requirements.txt .
RUN pip install -r requirements.txt

# 2) Le code. Le .env n'est JAMAIS copie (voir .dockerignore) : les secrets arrivent par docker compose.
COPY backend/ backend/
COPY scripts/ scripts/
COPY db/ db/
# Notre modele d'intentions entraine (models/intent_classifier.joblib, s'il existe).
COPY models/ models/

# 3) Utilisateur sans droits d'administrateur (bonne pratique de securite).
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]

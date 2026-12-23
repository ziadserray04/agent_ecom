"""
API du support client e-commerce.
Etape 3 : commandes. Etape 5 : chat multi-agents et tickets. Etape 6 : console conseiller.

Lancement (depuis la racine du depot, .venv active) :
    uvicorn app.main:app --reload --app-dir backend --reload-dir backend
Documentation interactive : http://127.0.0.1:8000/docs
"""
import secrets
import time
import uuid
from functools import lru_cache
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import assist, orders, tickets
from app.agents import classifier, writer
from app.agents.explain import expliquer
from app.agents.graph import run_turn
from app.agents.llm import LLM, OllamaLLM
from app.agents.trained import TrainedModel
from app.config import frontend_origins, get_settings
from app.db import get_conn
from app.schemas import (
    ID_OLIST,
    TICKET_STATUSES,
    AdvisorLoginRequest,
    AdvisorReplyRequest,
    AdvisorStats,
    AdvisorSuggestion,
    AdvisorTicketDetail,
    AdvisorTicketListResponse,
    AdvisorTokenResponse,
    ChatRequest,
    ChatResponse,
    CompareRequest,
    CompareResponse,
    DemoLoginRequest,
    FeedbackRequest,
    FeedbackSummaryResponse,
    HealthResponse,
    ModelInfoResponse,
    ModelPredictRequest,
    ModelPredictResponse,
    OrderDetail,
    OrderListResponse,
    RefundDecisionRequest,
    StatusUpdateRequest,
    TicketDetail,
    TicketListResponse,
    TokenResponse,
)
from app.security import create_token, get_current_advisor, get_current_customer

app = FastAPI(
    title="Agent E-commerce API",
    version="0.6.0",
    description="Customer support API on the Olist dataset (PFA EMSI, project 43).",
)

# L'interface Next.js (autre adresse) a le droit d'appeler l'API depuis le navigateur.
app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)


@lru_cache
def moteur(nom: str) -> LLM:
    """Pour la comparaison : "trained" = notre modele seul (sans LLM) ; "qwen" = Qwen seul."""
    if nom == "trained":
        return TrainedModel()
    return OllamaLLM(use_model=False)


@lru_cache
def get_llm() -> LLM:
    """Le chat : notre modele et Qwen ensemble (regles -> notre modele -> Qwen). Remplace dans les tests."""
    return OllamaLLM()


Conn = Annotated[psycopg.Connection, Depends(get_conn)]
CurrentCustomer = Annotated[str, Depends(get_current_customer)]
CurrentAdvisor = Annotated[str, Depends(get_current_advisor)]
Llm = Annotated[LLM, Depends(get_llm)]
OrderId = Annotated[str, Path(pattern=ID_OLIST, description="Olist order id (32 hex characters)")]
TicketId = Annotated[int, Path(ge=1, description="Ticket number")]


@app.exception_handler(psycopg.OperationalError)
async def base_indisponible(request: Request, exc: psycopg.OperationalError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        content={"detail": "Database unavailable"})


@app.get("/", include_in_schema=False)
def accueil() -> dict:
    return {"message": "Agent E-commerce API", "docs": "/docs"}


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health(conn: Conn) -> dict:
    conn.execute("SELECT 1")
    return {"status": "ok", "database": "ok"}


# ----------------------------------------------------------------------------- notre modele
# Page "Our model" : aucune donnee client, aucun appel au LLM (reponse immediate).
@app.get("/model/info", response_model=ModelInfoResponse, tags=["model"])
def model_info() -> dict:
    """Notre modele entraine : partie 1 (intentions), partie 2 (redacteur) et la comparaison avec Qwen."""
    return {**classifier.fiche(), "writer": writer.fiche(), "comparison": assist.comparaison()}


@app.get("/model/feedback", response_model=FeedbackSummaryResponse, tags=["model"])
def model_feedback(conn: Conn) -> dict:
    """Avis des clients (pouce en haut / en bas) selon qui a ecrit la reponse. Chiffres globaux seulement."""
    sources = assist.resume_avis(conn)
    return {"available": sources is not None, "sources": sources or []}


@app.post("/model/predict", response_model=ModelPredictResponse, tags=["model"])
def model_predict(body: ModelPredictRequest) -> dict:
    """Probabilites de chaque intention pour un message, et qui repondrait : regles, modele ou LLM."""
    return expliquer(body.message)


# ----------------------------------------------------------------------------- client
@app.post("/auth/demo-login", response_model=TokenResponse, tags=["auth"])
def demo_login(body: DemoLoginRequest, conn: Conn) -> TokenResponse:
    """Connexion de demonstration : le client donne son customer_unique_id Olist."""
    if not orders.customer_exists(conn, body.customer_unique_id):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown customer id")
    jeton, duree = create_token(body.customer_unique_id, role="customer")
    return TokenResponse(access_token=jeton, expires_in=duree,
                         customer_unique_id=body.customer_unique_id)


@app.get("/me/orders", response_model=OrderListResponse, tags=["orders"])
def my_orders(customer: CurrentCustomer, conn: Conn) -> dict:
    """Liste des commandes du client connecte (et seulement les siennes)."""
    return {"customer_unique_id": customer, "orders": orders.list_orders(conn, customer)}


@app.get("/me/orders/{order_id}", response_model=OrderDetail, tags=["orders"])
def my_order(order_id: OrderId, customer: CurrentCustomer, conn: Conn) -> dict:
    """Detail d'une commande. 404 si elle n'existe pas OU si elle appartient a un autre client."""
    detail = orders.get_order_for_customer(conn, customer, order_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return detail


@app.post("/chat", response_model=ChatResponse, tags=["chat"])
def chat(body: ChatRequest, customer: CurrentCustomer, conn: Conn, llm: Llm) -> dict:
    """Envoie un message a l'assistant. Garde le conversation_id pour continuer la conversation."""
    conversation_id = body.conversation_id or uuid.uuid4().hex
    resultat = run_turn(conn, llm, customer, conversation_id, body.message)
    return {"conversation_id": conversation_id, **resultat}


@app.post("/chat/compare", response_model=CompareResponse, tags=["chat"])
def chat_compare(body: CompareRequest, customer: CurrentCustomer, conn: Conn) -> dict:
    """Pose la meme question a notre modele et a Qwen (mode demo). Rien n'est garde : chaque essai
    se fait dans une transaction annulee et une conversation a part."""
    message = body.message
    if body.order_id and body.order_id not in message.lower():
        message = f"{message} (order {body.order_id})"  # le graphe verifie que c'est bien SA commande
    resultats = {}
    for nom in ("trained", "qwen"):
        debut = time.perf_counter()
        with conn.transaction(force_rollback=True):
            r = run_turn(conn, moteur(nom), customer, f"compare-{nom}-{uuid.uuid4().hex}", message)
        resultats[nom] = {**r, "seconds": round(time.perf_counter() - debut, 2)}
    return resultats


@app.post("/chat/feedback", tags=["chat"])
def chat_feedback(body: FeedbackRequest, customer: CurrentCustomer, conn: Conn) -> dict:
    """Le client note une reponse du robot (utile / pas utile)."""
    try:
        assist.enregistrer_avis(conn, customer, body.model_dump())
    except psycopg.errors.UndefinedTable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Feedback is not set up: run scripts/init_support_db.py") from None
    return {"ok": True}


@app.get("/me/tickets", response_model=TicketListResponse, tags=["tickets"])
def my_tickets(customer: CurrentCustomer, conn: Conn) -> dict:
    """Tickets du client connecte (et seulement les siens)."""
    return {"customer_unique_id": customer, "tickets": tickets.list_tickets(conn, customer)}


@app.get("/me/tickets/{ticket_id}", response_model=TicketDetail, tags=["tickets"])
def my_ticket(ticket_id: TicketId, customer: CurrentCustomer, conn: Conn) -> dict:
    """Detail d'un ticket et son historique. 404 s'il n'existe pas OU s'il est a un autre client."""
    ticket = tickets.get_ticket_for_customer(conn, customer, ticket_id)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    return ticket


# ----------------------------------------------------------------------------- conseiller
@app.post("/auth/advisor-login", response_model=AdvisorTokenResponse, tags=["advisor"])
def advisor_login(body: AdvisorLoginRequest) -> AdvisorTokenResponse:
    """Connexion de la console conseiller avec le code ADVISOR_CODE du fichier .env."""
    code = get_settings().advisor_code
    if len(code) < 8 or code.startswith("change_me"):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Advisor login is not configured")
    if not secrets.compare_digest(body.code.encode(), code.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid advisor code")
    jeton, duree = create_token("advisor", role="advisor")
    return AdvisorTokenResponse(access_token=jeton, expires_in=duree)


def _ticket_ou_404(conn, ticket_id: int) -> dict:
    ticket = tickets.get_ticket(conn, ticket_id)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    return ticket


def _avec_commande(conn, ticket: dict) -> dict:
    """Ajoute le detail de la commande concernee (lu en base) pour aider le conseiller."""
    if ticket.get("order_id"):
        ticket["order"] = orders.get_order_for_customer(conn, ticket["customer_unique_id"], ticket["order_id"])
    return ticket


@app.get("/advisor/tickets", response_model=AdvisorTicketListResponse, tags=["advisor"])
def advisor_tickets(
    advisor: CurrentAdvisor, conn: Conn,
    status_filter: Annotated[str | None, Query(alias="status", pattern=TICKET_STATUSES)] = None,
    escalated: bool | None = None,
) -> dict:
    """Tous les tickets : les transferts en attente d'un conseiller apparaissent en premier."""
    return {"tickets": tickets.list_all_tickets(conn, status_filter, escalated)}


@app.get("/advisor/tickets/{ticket_id}", response_model=AdvisorTicketDetail, tags=["advisor"])
def advisor_ticket(ticket_id: TicketId, advisor: CurrentAdvisor, conn: Conn) -> dict:
    return _avec_commande(conn, _ticket_ou_404(conn, ticket_id))


@app.get("/advisor/tickets/{ticket_id}/suggestion", response_model=AdvisorSuggestion, tags=["advisor"])
def advisor_suggestion(ticket_id: TicketId, advisor: CurrentAdvisor, conn: Conn) -> dict:
    """Aide IA : ce que notre modele entraine comprend du ticket, et un brouillon de reponse a relire."""
    ticket = _ticket_ou_404(conn, ticket_id)
    commande = None
    if ticket.get("order_id"):
        commande = orders.get_order_for_customer(conn, ticket["customer_unique_id"], ticket["order_id"])
    return assist.suggestion(ticket, commande)


@app.get("/advisor/stats", response_model=AdvisorStats, tags=["advisor"])
def advisor_stats(advisor: CurrentAdvisor, conn: Conn) -> dict:
    """Chiffres de la console : tickets, transferts, remboursements simules, delai de reponse, avis."""
    return assist.statistiques(conn)


@app.post("/advisor/tickets/{ticket_id}/reply", response_model=AdvisorTicketDetail, tags=["advisor"])
def advisor_reply(ticket_id: TicketId, body: AdvisorReplyRequest, advisor: CurrentAdvisor,
                  conn: Conn) -> dict:
    """Le conseiller repond au client : le message apparait dans le chat du client."""
    _ticket_ou_404(conn, ticket_id)
    return _avec_commande(conn, tickets.advisor_reply(conn, ticket_id, body.message))


@app.post("/advisor/tickets/{ticket_id}/status", response_model=AdvisorTicketDetail, tags=["advisor"])
def advisor_status(ticket_id: TicketId, body: StatusUpdateRequest, advisor: CurrentAdvisor,
                   conn: Conn) -> dict:
    """Change le statut. 'resolved' ou 'closed' rend la conversation aux agents automatiques."""
    _ticket_ou_404(conn, ticket_id)
    return _avec_commande(conn, tickets.set_status(conn, ticket_id, body.status))


@app.post("/advisor/tickets/{ticket_id}/refund", response_model=AdvisorTicketDetail, tags=["advisor"])
def advisor_refund(ticket_id: TicketId, body: RefundDecisionRequest, advisor: CurrentAdvisor,
                   conn: Conn) -> dict:
    """Valide ou refuse un remboursement SIMULE (aucun argent ne bouge)."""
    _ticket_ou_404(conn, ticket_id)
    ticket = tickets.decide_refund(conn, ticket_id, body.approve)
    if ticket is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "No pending refund request on this ticket")
    return _avec_commande(conn, ticket)

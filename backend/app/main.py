"""
API du support client e-commerce - Etape 3 : consultation des commandes.

Lancement (depuis la racine du depot, .venv active) :
    uvicorn app.main:app --reload --app-dir backend --reload-dir backend
Documentation interactive : http://127.0.0.1:8000/docs
"""
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Path, Request, status
from fastapi.responses import JSONResponse

from app import orders
from app.db import get_conn
from app.schemas import (
    ID_OLIST,
    DemoLoginRequest,
    HealthResponse,
    OrderDetail,
    OrderListResponse,
    TokenResponse,
)
from app.security import create_token, get_current_customer

app = FastAPI(
    title="Agent E-commerce API",
    version="0.3.0",
    description="Customer support API on the Olist dataset (PFA EMSI, project 43).",
)

Conn = Annotated[psycopg.Connection, Depends(get_conn)]
CurrentCustomer = Annotated[str, Depends(get_current_customer)]
OrderId = Annotated[str, Path(pattern=ID_OLIST, description="Olist order id (32 hex characters)")]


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

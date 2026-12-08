"""Formats des requetes et des reponses de l'API (verifies automatiquement par FastAPI)."""
from datetime import date, datetime

from pydantic import BaseModel, Field

ID_OLIST = r"^[0-9a-f]{32}$"


class HealthResponse(BaseModel):
    status: str
    database: str


class DemoLoginRequest(BaseModel):
    customer_unique_id: str = Field(pattern=ID_OLIST, examples=["205d5aa158338f2b733a07326aae8c87"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    customer_unique_id: str


class OrderSummary(BaseModel):
    order_id: str
    status: str
    purchased_at: datetime | None
    estimated_delivery: datetime | None
    delivered_at: datetime | None
    items_count: int
    total_amount: float


class OrderListResponse(BaseModel):
    customer_unique_id: str
    orders: list[OrderSummary]


class OrderItem(BaseModel):
    item_number: int
    product_id: str
    category: str | None
    price: float | None
    freight: float | None
    seller_id: str
    seller_city: str | None
    seller_state: str | None
    shipping_limit_date: datetime | None


class Payment(BaseModel):
    sequential: int
    type: str | None
    installments: int | None
    value: float | None


class OrderDetail(BaseModel):
    order_id: str
    status: str
    status_message: str
    purchased_at: datetime | None
    approved_at: datetime | None
    handed_to_carrier_at: datetime | None
    delivered_at: datetime | None
    estimated_delivery: datetime | None
    reference_date: date
    is_late: bool | None
    days_late: int | None
    items: list[OrderItem]
    payments: list[Payment]
    items_total: float
    freight_total: float
    order_total: float
    amount_paid: float


# --- Etape 5 : chat et tickets ---
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000, examples=["Where is my order?"])
    conversation_id: str | None = Field(
        default=None, pattern=ID_OLIST, description="Leave empty to start a new conversation.")


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str
    agent: str
    intent: str | None
    order_id: str | None
    ticket_id: int | None
    escalated: bool
    source: str
    llm_available: bool


class TicketEvent(BaseModel):
    author: str
    event_type: str
    message: str
    created_at: datetime


class TicketSummary(BaseModel):
    ticket_id: int
    order_id: str | None
    category: str
    status: str
    priority: str
    escalated: bool
    refund_status: str
    refund_amount: float | None
    created_at: datetime
    updated_at: datetime
    last_message: str | None = None


class TicketListResponse(BaseModel):
    customer_unique_id: str
    tickets: list[TicketSummary]


class TicketDetail(TicketSummary):
    description: str
    escalation_reason: str | None
    events: list[TicketEvent]


# --- Etape 6 : console conseiller ---
TICKET_STATUSES = r"^(open|waiting_advisor|in_progress|resolved|closed)$"


class AdvisorLoginRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200)


class AdvisorTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class AdvisorTicketSummary(TicketSummary):
    customer_unique_id: str


class AdvisorTicketListResponse(BaseModel):
    tickets: list[AdvisorTicketSummary]


class AdvisorTicketDetail(TicketDetail):
    customer_unique_id: str
    order: OrderDetail | None = None


class AdvisorReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class StatusUpdateRequest(BaseModel):
    status: str = Field(pattern=TICKET_STATUSES, examples=["resolved"])


class RefundDecisionRequest(BaseModel):
    approve: bool

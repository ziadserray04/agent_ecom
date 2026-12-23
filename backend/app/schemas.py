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


class CompareRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000, examples=["My order is very late"])
    # Commande dont parlait la conversation : la comparaison repart d'une conversation vierge.
    order_id: str | None = Field(default=None, pattern=ID_OLIST)


class EngineReply(BaseModel):
    reply: str
    agent: str
    intent: str | None
    source: str                 # trained (notre redacteur), llm (Qwen) ou template
    triage_source: str | None = None
    triage_confidence: float | None = None
    escalated: bool
    seconds: float


class CompareResponse(BaseModel):
    """La meme question posee a notre modele et a Qwen. Rien n'est enregistre."""
    trained: EngineReply
    qwen: EngineReply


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
    triage_source: str | None = None       # rules, model (entraine par l'equipe), llm ou context
    triage_confidence: float | None = None  # probabilite donnee par le modele entraine


class ModelPredictRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class IntentProbability(BaseModel):
    intent: str
    probability: float


class ModelPredictResponse(BaseModel):
    """Page "Our model" : probabilites de notre modele entraine et qui repondrait dans l'application."""
    available: bool
    probabilities: list[IntentProbability]
    predicted: str | None
    confidence: float | None
    threshold: float | None
    model_ms: float | None
    decision: str                  # rules, model (notre modele entraine) ou llm
    decision_intent: str | None
    reason: str


class ModelInfoResponse(BaseModel):
    available: bool
    trained_at: str | None = None
    examples: int | None = None
    c: float | None = None
    threshold: float | None = None
    metrics: dict | None = None    # contenu de models/intent_metrics.json
    writer: dict | None = None     # notre redacteur (models/response_writer_metrics.json)
    comparison: dict | None = None # derniere comparaison notre modele / Qwen (comparer_modeles.py)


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


# --- Etape 7 : aide IA conseiller, avis des clients, statistiques ---
class AdvisorSuggestion(BaseModel):
    """Ce que NOTRE modele comprend du ticket, et un brouillon de reponse a relire par le conseiller."""
    intent: str | None
    category: str | None
    confidence: float | None
    understood_by: str | None    # rules, model, ou None
    customer_message: str
    draft: str
    written_by: str              # trained (notre redacteur) ou template
    checked: bool                # le brouillon passe le garde-fou (faits de la base uniquement)


class FeedbackRequest(BaseModel):
    conversation_id: str | None = Field(default=None, pattern=ID_OLIST)
    source: str = Field(pattern=r"^(trained|llm|template)$")
    agent: str | None = Field(default=None, max_length=40)
    intent: str | None = Field(default=None, max_length=40)
    helpful: bool
    question: str | None = Field(default=None, max_length=1000)
    reply: str = Field(min_length=1, max_length=4000)


class FeedbackSummary(BaseModel):
    source: str
    up: int
    down: int
    total: int
    rate: float | None


class FeedbackSummaryResponse(BaseModel):
    available: bool                    # False : table absente (lancer scripts/init_support_db.py)
    sources: list[FeedbackSummary] = []


class AdvisorStats(BaseModel):
    total: int
    open: int
    waiting: int
    done: int
    escalated: int
    refunds_pending: int
    refunds_approved: int
    refunds_rejected: int
    approved_amount: float
    pending_amount: float
    by_category: dict[str, int]
    first_reply_minutes: float | None
    replied_tickets: int
    feedback: list[FeedbackSummary] | None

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

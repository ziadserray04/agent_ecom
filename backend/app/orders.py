"""
Commandes Olist : lecture en base + regles metier (message de statut, retard).

Ces fonctions seront reutilisees par les agents (etape 5) : elles renvoient
UNIQUEMENT des informations lues dans la base, jamais inventees.
"""
from datetime import date, datetime
from decimal import Decimal

from psycopg.rows import dict_row

from app.config import get_settings

STATUS_MESSAGES = {
    "created": "Your order has been created and is waiting for payment approval.",
    "approved": "Your payment has been approved. The seller is preparing your order.",
    "invoiced": "Your order has been invoiced and is being prepared for shipping.",
    "processing": "The seller is processing your order.",
    "shipped": "Your order has been handed to the carrier and is on its way.",
    "delivered": "Your order has been delivered.",
    "canceled": "Your order has been canceled.",
    "unavailable": "Your order could not be fulfilled because the product is unavailable.",
}
# Statuts ou la commande n'est pas encore arrivee (un retard est possible).
OPEN_STATUSES = {"created", "approved", "invoiced", "processing", "shipped"}

SQL_CUSTOMER_EXISTS = "SELECT 1 AS ok FROM customers WHERE customer_unique_id = %s LIMIT 1"

SQL_LIST_ORDERS = """
    SELECT o.order_id,
           o.order_status                  AS status,
           o.order_purchase_timestamp      AS purchased_at,
           o.order_estimated_delivery_date AS estimated_delivery,
           o.order_delivered_customer_date AS delivered_at,
           COALESCE(i.items_count, 0)      AS items_count,
           COALESCE(i.total, 0)            AS total_amount
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    LEFT JOIN LATERAL (
        SELECT count(*) AS items_count, sum(oi.price + oi.freight_value) AS total
        FROM order_items oi
        WHERE oi.order_id = o.order_id
    ) i ON true
    WHERE c.customer_unique_id = %s
    ORDER BY o.order_purchase_timestamp DESC
"""

# La condition "c.customer_unique_id = %s" garantit qu'un client ne voit QUE ses commandes.
SQL_ORDER = """
    SELECT o.order_id,
           o.order_status                  AS status,
           o.order_purchase_timestamp      AS purchased_at,
           o.order_approved_at             AS approved_at,
           o.order_delivered_carrier_date  AS handed_to_carrier_at,
           o.order_delivered_customer_date AS delivered_at,
           o.order_estimated_delivery_date AS estimated_delivery
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_id = %s AND c.customer_unique_id = %s
"""

SQL_ITEMS = """
    SELECT oi.order_item_id AS item_number,
           oi.product_id,
           COALESCE(t.product_category_name_english, p.product_category_name) AS category,
           oi.price,
           oi.freight_value AS freight,
           oi.seller_id,
           s.seller_city,
           s.seller_state,
           oi.shipping_limit_date
    FROM order_items oi
    JOIN products p ON p.product_id = oi.product_id
    JOIN sellers s ON s.seller_id = oi.seller_id
    LEFT JOIN product_category_translation t ON t.product_category_name = p.product_category_name
    WHERE oi.order_id = %s
    ORDER BY oi.order_item_id
"""

SQL_PAYMENTS = """
    SELECT payment_sequential   AS sequential,
           payment_type         AS type,
           payment_installments AS installments,
           payment_value        AS value
    FROM order_payments
    WHERE order_id = %s
    ORDER BY payment_sequential
"""

_cache_reference: date | None = None


def _money(valeur: Decimal | None) -> float | None:
    return None if valeur is None else round(float(valeur), 2)


def reference_date(conn) -> date:
    """'Aujourd'hui' pour la demo : DEMO_TODAY (.env), sinon la derniere date d'achat des donnees.

    Les donnees Olist datent de 2016-2018 : avec la vraie date du jour,
    toutes les commandes non livrees seraient en retard de plusieurs annees.
    """
    global _cache_reference
    demo_today = get_settings().demo_today
    if demo_today is not None:
        return demo_today
    if _cache_reference is None:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT max(order_purchase_timestamp)::date AS d FROM orders")
            ligne = cur.fetchone()
        _cache_reference = (ligne and ligne["d"]) or date.today()
    return _cache_reference


def delivery_status(
    status: str, estimated: datetime | None, delivered: datetime | None, today: date
) -> tuple[bool | None, int | None]:
    """Renvoie (en retard ?, nombre de jours de retard). None si on ne peut pas savoir."""
    if estimated is None:
        return None, None
    if delivered is not None:
        retard = (delivered.date() - estimated.date()).days
    elif status in OPEN_STATUSES:
        retard = (today - estimated.date()).days
    else:
        return None, None
    return retard > 0, max(retard, 0)


def customer_exists(conn, customer_unique_id: str) -> bool:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_CUSTOMER_EXISTS, (customer_unique_id,))
        return cur.fetchone() is not None


def list_orders(conn, customer_unique_id: str) -> list[dict]:
    """Toutes les commandes du client, de la plus recente a la plus ancienne."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_LIST_ORDERS, (customer_unique_id,))
        lignes = cur.fetchall()
    for ligne in lignes:
        ligne["total_amount"] = _money(ligne["total_amount"]) or 0.0
    return lignes


def get_order_for_customer(conn, customer_unique_id: str, order_id: str) -> dict | None:
    """Detail d'une commande SEULEMENT si elle appartient a ce client ; sinon None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_ORDER, (order_id, customer_unique_id))
        commande = cur.fetchone()
        if commande is None:
            return None
        cur.execute(SQL_ITEMS, (order_id,))
        articles = cur.fetchall()
        cur.execute(SQL_PAYMENTS, (order_id,))
        paiements = cur.fetchall()

    for article in articles:
        article["price"] = _money(article["price"])
        article["freight"] = _money(article["freight"])
    for paiement in paiements:
        paiement["value"] = _money(paiement["value"])

    aujourd_hui = reference_date(conn)
    en_retard, jours = delivery_status(
        commande["status"], commande["estimated_delivery"], commande["delivered_at"], aujourd_hui)
    total_articles = round(sum(a["price"] or 0 for a in articles), 2)
    total_port = round(sum(a["freight"] or 0 for a in articles), 2)

    return {
        **commande,
        "status_message": STATUS_MESSAGES.get(
            commande["status"], f"Current status: {commande['status']}."),
        "reference_date": aujourd_hui,
        "is_late": en_retard,
        "days_late": jours,
        "items": articles,
        "payments": paiements,
        "items_total": total_articles,
        "freight_total": total_port,
        "order_total": round(total_articles + total_port, 2),
        "amount_paid": round(sum(p["value"] or 0 for p in paiements), 2),
    }

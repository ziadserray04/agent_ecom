"""Tests unitaires des regles sans LLM (identifiants, mots-cles, classification de secours)."""
import pytest

from app.agents.llm import classify_with_rules, extract_order_id, extract_ticket_id, wants_human


def test_extract_order_id():
    message = "Where is BB874C45DF1A3C97842D52F31EFEE99A please?"
    assert extract_order_id(message) == "bb874c45df1a3c97842d52f31efee99a"
    assert extract_order_id("Where is order 123?") is None


@pytest.mark.parametrize("message, attendu", [
    ("Any news on ticket #42?", 42),
    ("What about my claim number 7", 7),
    ("ticket 15 please", 15),
    ("Hello", None),
])
def test_extract_ticket_id(message, attendu):
    assert extract_ticket_id(message) == attendu


def test_demande_d_humain():
    assert wants_human("Can I speak to an agent?")
    assert not wants_human("The delivery agent was very kind.")


@pytest.mark.parametrize("message, intention, categorie", [
    ("I want to talk to a real person", "human_handoff", "none"),
    ("Is there any update on my ticket?", "ticket_status", "none"),
    ("My package arrived damaged", "complaint", "damaged_product"),
    ("I want a refund", "complaint", "refund_request"),
    ("I received the wrong item", "complaint", "wrong_item"),
    ("I never received my order", "complaint", "not_received"),
    ("My delivery is late", "complaint", "late_delivery"),
    ("Where is my order?", "order_tracking", "none"),
    ("Hello there", "other", "none"),
])
def test_classification_de_secours(message, intention, categorie):
    resultat = classify_with_rules(message)
    assert (resultat.intent, resultat.complaint_category) == (intention, categorie)

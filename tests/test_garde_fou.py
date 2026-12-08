"""Tests unitaires du garde-fou anti-hallucination (app/agents/guard.py)."""
import pytest

from app.agents.guard import normaliser, verifier

FAITS = {
    "order_id": "bb874c45df1a3c97842d52f31efee99a",
    "status": "shipped",
    "estimated_delivery": "2018-08-22T00:00:00",
    "order_total": 122.07,
    "days_late": 5,
    "ticket_id": 12,
}


@pytest.mark.parametrize("brut, attendu", [
    ("08", "8"), ("58.90", "58.9"), ("122,07", "122.07"), ("0", "0"), ("2018", "2018"),
])
def test_normaliser(brut, attendu):
    assert normaliser(brut) == attendu


@pytest.mark.parametrize("reponse", [
    "Your order bb874c45df1a3c97842d52f31efee99a has been shipped.",
    "It was expected on August 22, 2018 and is now 5 days late.",
    "The total of your order is R$ 122.07.",
    "I have opened ticket #12 for you.",
    "Your order is on its way. It may take a little longer than planned.",
])
def test_reponse_fidele_acceptee(reponse):
    ok, inventes = verifier(reponse, FAITS)
    assert ok, inventes


@pytest.mark.parametrize("reponse, invente", [
    ("Your order will arrive within 3 business days.", "3"),
    ("It was expected on July 22, 2018.", "July"),
    ("You will be refunded $99.99.", "99.99"),
    ("Your order ffffffffffffffffffffffffffffffff is late.", "ffffffffffffffffffffffffffffffff"),
    ("I have opened ticket #13 for you.", "13"),
])
def test_invention_detectee(reponse, invente):
    ok, inventes = verifier(reponse, FAITS)
    assert not ok
    assert invente in inventes


def test_reponse_vide_refusee():
    assert verifier("   ", FAITS)[0] is False


def test_montant_avec_separateur_de_milliers():
    assert verifier("The total is 1,234.56 BRL.", {"order_total": 1234.56})[0]


@pytest.mark.parametrize("reponse, accepte", [
    ("The total of your order is R$ 122.07.", True),
    ("The total of your order is 122.07 BRL.", True),
    ("The total of your order is $122.07.", False),
    ("You will receive 122.07 dollars.", False),
    ("The total is 122.07 EUR.", False),
])
def test_devise_bresilienne_uniquement(reponse, accepte):
    assert verifier(reponse, FAITS)[0] is accepte

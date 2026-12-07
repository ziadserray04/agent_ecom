"""Tests de l'API FastAPI avec TestClient (marques "db" : ils lisent la vraie base)."""
import pytest

from app.orders import STATUS_MESSAGES
from app.security import create_token

pytestmark = pytest.mark.db


def test_health(api):
    reponse = api.get("/health")
    assert reponse.status_code == 200
    assert reponse.json() == {"status": "ok", "database": "ok"}


def test_connexion_client_inconnu(api):
    reponse = api.post("/auth/demo-login", json={"customer_unique_id": "0" * 32})
    assert reponse.status_code == 401


def test_connexion_identifiant_mal_forme(api):
    reponse = api.post("/auth/demo-login", json={"customer_unique_id": "abc"})
    assert reponse.status_code == 422


def test_liste_sans_jeton(api):
    assert api.get("/me/orders").status_code == 401


def test_liste_avec_jeton_conseiller_refusee(api):
    jeton, _ = create_token("quelquun", role="agent")
    reponse = api.get("/me/orders", headers={"Authorization": f"Bearer {jeton}"})
    assert reponse.status_code == 403


def test_liste_de_ses_commandes_uniquement(api, entetes, echantillon):
    reponse = api.get("/me/orders", headers=entetes)
    assert reponse.status_code == 200
    ids_api = {commande["order_id"] for commande in reponse.json()["orders"]}
    assert ids_api == {order_id for order_id, _ in echantillon["commandes"]}


def test_detail_conforme_a_la_base(api, entetes, echantillon, compter):
    order_id, statut = echantillon["commandes"][0]
    reponse = api.get(f"/me/orders/{order_id}", headers=entetes)
    assert reponse.status_code == 200
    detail = reponse.json()
    assert detail["status"] == statut
    assert detail["status_message"] == STATUS_MESSAGES[statut]
    nb_articles = compter("SELECT count(*) FROM order_items WHERE order_id = %s", (order_id,))
    total = compter("SELECT COALESCE(sum(price + freight_value), 0) FROM order_items "
                    "WHERE order_id = %s", (order_id,))
    assert len(detail["items"]) == nb_articles
    assert detail["order_total"] == pytest.approx(float(total), abs=0.01)


def test_commande_d_un_autre_client_invisible(api, entetes, echantillon):
    reponse = api.get(f"/me/orders/{echantillon['autre_commande']}", headers=entetes)
    assert reponse.status_code == 404
    assert reponse.json() == {"detail": "Order not found"}


def test_commande_inexistante_meme_reponse(api, entetes):
    """Meme reponse que pour la commande d'un autre : on ne revele pas qu'elle existe."""
    reponse = api.get("/me/orders/" + "f" * 32, headers=entetes)
    assert reponse.status_code == 404
    assert reponse.json() == {"detail": "Order not found"}


def test_identifiant_commande_mal_forme(api, entetes):
    assert api.get("/me/orders/pas-un-identifiant", headers=entetes).status_code == 422

"""Tests unitaires du chargement Olist (scripts/load_olist.py) : aucun besoin de la base."""
import gzip
from pathlib import Path

import pytest

import load_olist as lo


def ecrire_csv_gz(chemin: Path, contenu: str) -> Path:
    with gzip.open(chemin, "wt", encoding="utf-8", newline="") as fichier:
        fichier.write(contenu)
    return chemin


@pytest.mark.parametrize("nom_fichier, attendu", [
    ("olist_orders_dataset.csv.gz", "orders"),
    ("orders.csv.gz", "orders"),
    ("olist_order_items_dataset.csv", "order_items"),
    ("product_category_name_translation.csv.gz", "product_category_name_translation"),
])
def test_nom_normalise(nom_fichier, attendu):
    assert lo.nom_normalise(Path(nom_fichier)) == attendu


@pytest.mark.parametrize("valeur, colonne, attendu", [
    ("", "customer_city", None),
    ("   ", "customer_city", None),
    (" sao paulo ", "customer_city", "sao paulo"),
    ("40.0", "product_weight_g", "40"),
    ("40", "product_weight_g", "40"),
    ("nan", "product_weight_g", None),
    ("58.90", "price", "58.90"),
    ("2017-10-02 10:56:33", "order_purchase_timestamp", "2017-10-02 10:56:33"),
])
def test_nettoyer(valeur, colonne, attendu):
    assert lo.nettoyer(valeur, colonne) == attendu


def test_alias_faute_lenght_acceptee():
    positions, manquantes = lo.positions_colonnes(
        ["product_id", "product_name_lenght"], ["product_id", "product_name_length"])
    assert positions == [0, 1]
    assert manquantes == []


def test_colonne_manquante_signalee():
    _, manquantes = lo.positions_colonnes(["order_id"], ["order_id", "order_status"])
    assert manquantes == ["order_status"]


def test_lecture_csv_gz_avec_texte_sur_plusieurs_lignes(tmp_path):
    fichier = ecrire_csv_gz(
        tmp_path / "olist_order_reviews_dataset.csv.gz",
        '"review_id","order_id","review_comment_message"\n'
        'r1,o1,"Bom, chegou\nrapido"\n'
        "r2,o2,\n")
    lignes = list(lo.lignes_propres(fichier, ["order_id", "review_comment_message"]))
    assert lignes == [["o1", "Bom, chegou\nrapido"], ["o2", None]]
    assert lo.compter_lignes_csv(fichier) == 2


def test_colonnes_absentes_arretent_le_chargement(tmp_path):
    fichier = ecrire_csv_gz(tmp_path / "orders.csv.gz", "order_id\no1\n")
    with pytest.raises(SystemExit, match="colonnes absentes"):
        list(lo.lignes_propres(fichier, ["order_id", "order_status"]))

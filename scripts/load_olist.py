"""
Etape 2 - Charge les donnees Olist (data/raw/olist/*.csv.gz) dans PostgreSQL.

Usage (depuis la racine du depot, avec le .venv active) :
    python scripts/load_olist.py

- Les fichiers de data/ sont lus en LECTURE SEULE : rien n'y est modifie.
- Rejouable : les tables Olist sont supprimees puis recreees a chaque lancement.
- Tout se fait dans une seule transaction : en cas d'erreur, rien n'est garde.
"""
from __future__ import annotations

import csv
import gzip
import os
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_OLIST = RACINE / "data" / "raw" / "olist"
SCHEMA_SQL = RACINE / "db" / "olist_schema.sql"

# Ordre de chargement : les tables "parents" avant les tables "enfants" (cles etrangeres).
# (table PostgreSQL, nom du fichier sans "olist_", "_dataset" ni ".csv.gz", obligatoire ?, colonnes)
TABLES = [
    ("customers", "customers", True, [
        "customer_id", "customer_unique_id", "customer_zip_code_prefix",
        "customer_city", "customer_state"]),
    ("sellers", "sellers", True, [
        "seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"]),
    ("product_category_translation", "product_category_name_translation", False, [
        "product_category_name", "product_category_name_english"]),
    ("products", "products", True, [
        "product_id", "product_category_name", "product_name_length",
        "product_description_length", "product_photos_qty", "product_weight_g",
        "product_length_cm", "product_height_cm", "product_width_cm"]),
    ("orders", "orders", True, [
        "order_id", "customer_id", "order_status", "order_purchase_timestamp",
        "order_approved_at", "order_delivered_carrier_date",
        "order_delivered_customer_date", "order_estimated_delivery_date"]),
    ("order_items", "order_items", True, [
        "order_id", "order_item_id", "product_id", "seller_id",
        "shipping_limit_date", "price", "freight_value"]),
    ("order_payments", "order_payments", True, [
        "order_id", "payment_sequential", "payment_type",
        "payment_installments", "payment_value"]),
    ("order_reviews", "order_reviews", True, [
        "review_id", "order_id", "review_score", "review_comment_title",
        "review_comment_message", "review_creation_date", "review_answer_timestamp"]),
]

# Le fichier Olist d'origine contient une faute de frappe ("lenght") : on accepte les deux.
ALIAS = {
    "product_name_length": ["product_name_lenght"],
    "product_description_length": ["product_description_lenght"],
}

# Colonnes entieres : "40.0" (ecrit par pandas) doit devenir "40".
COLONNES_ENTIERES = {
    "product_name_length", "product_description_length", "product_photos_qty",
    "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm",
    "order_item_id", "payment_sequential", "payment_installments", "review_score",
}


def nom_normalise(fichier: Path) -> str:
    """olist_orders_dataset.csv.gz -> orders ; orders.csv.gz -> orders."""
    nom = fichier.name.lower()
    for suffixe in (".csv.gz", ".csv"):
        if nom.endswith(suffixe):
            nom = nom[: -len(suffixe)]
            break
    if nom.startswith("olist_"):
        nom = nom[len("olist_"):]
    if nom.endswith("_dataset"):
        nom = nom[: -len("_dataset")]
    return nom


def trouver_fichiers() -> dict[str, Path]:
    """Associe chaque nom normalise a son fichier dans data/raw/olist."""
    if not DOSSIER_OLIST.is_dir():
        raise SystemExit(f"ERREUR : dossier introuvable : {DOSSIER_OLIST}")
    fichiers = {}
    for chemin in sorted(DOSSIER_OLIST.iterdir()):
        if chemin.name.lower().endswith((".csv.gz", ".csv")):
            fichiers[nom_normalise(chemin)] = chemin
    return fichiers


def ouvrir_csv(chemin: Path):
    """Ouvre un .csv ou .csv.gz en lecture seule (UTF-8, BOM eventuel ignore)."""
    if chemin.name.lower().endswith(".gz"):
        return gzip.open(chemin, "rt", encoding="utf-8-sig", newline="")
    return open(chemin, "r", encoding="utf-8-sig", newline="")


def positions_colonnes(entete: list[str], colonnes: list[str]) -> tuple[list[int], list[str]]:
    """Pour chaque colonne de la table, trouve sa position dans l'entete du CSV."""
    index = {nom.strip().lower(): i for i, nom in enumerate(entete)}
    positions, manquantes = [], []
    for colonne in colonnes:
        candidats = [colonne] + ALIAS.get(colonne, [])
        position = next((index[c] for c in candidats if c in index), None)
        if position is None:
            manquantes.append(colonne)
        positions.append(position)
    return positions, manquantes


def nettoyer(valeur: str, colonne: str) -> str | None:
    """Vide -> NULL ; "40.0" -> "40" pour les colonnes entieres ; sinon texte tel quel."""
    valeur = valeur.strip()
    if valeur == "":
        return None
    if colonne in COLONNES_ENTIERES:
        if valeur.lower() == "nan":
            return None
        return str(int(float(valeur)))
    return valeur


def lignes_propres(chemin: Path, colonnes: list[str]):
    """Genere les lignes du CSV, nettoyees et dans l'ordre des colonnes de la table."""
    with ouvrir_csv(chemin) as fichier:
        lecteur = csv.reader(fichier)
        entete = next(lecteur)
        positions, manquantes = positions_colonnes(entete, colonnes)
        if manquantes:
            raise SystemExit(
                f"ERREUR : colonnes absentes dans {chemin.name} : {manquantes}\n"
                f"Entete trouvee : {entete}")
        for ligne in lecteur:
            if not ligne:
                continue
            try:
                yield [nettoyer(ligne[p], c) for p, c in zip(positions, colonnes)]
            except (IndexError, ValueError) as exc:
                raise SystemExit(
                    f"ERREUR : {chemin.name}, ligne {lecteur.line_num} illisible ({exc}) : {ligne}")


def compter_lignes_csv(chemin: Path) -> int:
    """Nombre de lignes de donnees (sans l'entete), en gerant les textes sur plusieurs lignes."""
    with ouvrir_csv(chemin) as fichier:
        lecteur = csv.reader(fichier)
        next(lecteur)
        return sum(1 for ligne in lecteur if ligne)


def lire_database_url() -> str:
    from dotenv import load_dotenv

    load_dotenv(RACINE / ".env")
    url = os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("ERREUR : DATABASE_URL absent. Lance :  Copy-Item .env.example .env")
    return url


def main() -> int:
    import psycopg

    url = lire_database_url()
    fichiers = trouver_fichiers()
    absents = [nom for _, nom, obligatoire, _ in TABLES if obligatoire and nom not in fichiers]
    if absents:
        raise SystemExit(
            f"ERREUR : fichiers manquants pour {absents}\n"
            f"Fichiers trouves : {[f.name for f in fichiers.values()]}")

    debut = time.perf_counter()
    print(f"Chargement des donnees Olist depuis {DOSSIER_OLIST}")
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
            print("[OK] Tables creees (db/olist_schema.sql)")
            for table, nom, _, colonnes in TABLES:
                if nom not in fichiers:
                    print(f"[--] {table:<30} fichier absent, table laissee vide")
                    continue
                # Les noms de tables et de colonnes viennent de notre code, pas de l'utilisateur.
                requete = f"COPY {table} ({', '.join(colonnes)}) FROM STDIN"
                nb = 0
                with cur.copy(requete) as copie:
                    for ligne in lignes_propres(fichiers[nom], colonnes):
                        copie.write_row(ligne)
                        nb += 1
                print(f"[OK] {table:<30} {nb:>8} lignes  <- {fichiers[nom].name}")
    # En sortant du "with", psycopg valide (COMMIT) la transaction.

    ignores = sorted(set(fichiers) - {nom for _, nom, _, _ in TABLES})
    if ignores:
        print(f"Fichiers non utilises (normal) : {[fichiers[n].name for n in ignores]}")
    print(f"Termine en {time.perf_counter() - debut:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

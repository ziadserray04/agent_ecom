"""
Garde-fou anti-hallucination.

Une reponse redigee par le LLM n'est acceptee que si chaque nombre, chaque mois et
chaque identifiant de commande qu'elle contient se retrouve dans les FAITS lus en base,
et si elle n'utilise pas une autre devise que le real bresilien (R$).
Sinon, on la remplace par une reponse modele (template) construite uniquement avec ces faits.
"""
import re

HEX_ID = re.compile(r"\b[0-9a-f]{32}\b", re.IGNORECASE)
NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")
DATE_ISO = re.compile(r"\b\d{4}-(\d{2})-\d{2}")
MOIS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
    "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
# "may" est exclu : c'est aussi un verbe tres courant ("it may take...").
MOT_MOIS = re.compile(
    r"\b(" + "|".join(sorted((m for m in MOIS if m != "may"), key=len, reverse=True)) + r")\b",
    re.IGNORECASE)
# Les montants Olist sont en reais bresiliens : "R$ 72.19" est accepte, "$72.19" ou "euros" non.
DEVISE_ETRANGERE = re.compile(
    r"(?<![Rr])\$|\bUSD\b|\bdollars?\b|\u20ac|\bEUR\b|\beuros?\b|\u00a3|\bGBP\b|\bMAD\b|\bdirhams?\b",
    re.IGNORECASE)
TAILLE_MAX = 1500


def normaliser(nombre: str) -> str:
    """'08' -> '8' ; '58.90' -> '58.9' ; '122,07' -> '122.07'."""
    nombre = nombre.replace(",", ".")
    if "." in nombre:
        entier, decimales = nombre.split(".", 1)
        entier = entier.lstrip("0") or "0"
        decimales = decimales.rstrip("0")
        return f"{entier}.{decimales}" if decimales else entier
    return nombre.lstrip("0") or "0"


def _valeurs(faits) -> list[str]:
    """Toutes les valeurs simples (texte) contenues dans les faits, a toute profondeur."""
    if isinstance(faits, dict):
        return [v for valeur in faits.values() for v in _valeurs(valeur)]
    if isinstance(faits, (list, tuple)):
        return [v for valeur in faits for v in _valeurs(valeur)]
    if faits is None or isinstance(faits, bool):
        return []
    if isinstance(faits, float):
        return [f"{faits:.2f}"]
    return [faits.isoformat() if hasattr(faits, "isoformat") else str(faits)]


def elements_autorises(faits: dict) -> tuple[set[str], set[str], set[int]]:
    ids, nombres, mois = set(), set(), set()
    for texte in _valeurs(faits):
        ids.update(i.lower() for i in HEX_ID.findall(texte))
        mois.update(int(m) for m in DATE_ISO.findall(texte))
        sans_ids = HEX_ID.sub(" ", texte)
        nombres.update(normaliser(n) for n in NOMBRE.findall(sans_ids))
    return ids, nombres, mois


def verifier(reponse: str, faits: dict) -> tuple[bool, list[str]]:
    """Renvoie (reponse acceptable ?, liste des elements inventes)."""
    if not reponse or not reponse.strip() or len(reponse) > TAILLE_MAX:
        return False, ["reponse vide ou trop longue"]
    ids, nombres, mois = elements_autorises(faits)
    inventes = [i for i in HEX_ID.findall(reponse) if i.lower() not in ids]
    texte = HEX_ID.sub(" ", reponse)
    texte = re.sub(r"(?<=\d),(?=\d{3}\b)", "", texte)  # 1,234.56 -> 1234.56
    inventes += [n for n in NOMBRE.findall(texte) if normaliser(n) not in nombres]
    inventes += [m for m in MOT_MOIS.findall(texte) if MOIS[m.lower()] not in mois]
    inventes += DEVISE_ETRANGERE.findall(texte)
    return not inventes, inventes

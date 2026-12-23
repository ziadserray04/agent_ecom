"""
Couche LLM (Ollama, en local). Le LLM ne sert qu'a deux choses :
1. classify() : comprendre la demande (intention + categorie), en JSON impose par un schema ;
2. write()    : rediger une reponse en anglais A PARTIR DES FAITS fournis (jamais de memoire).

Pour aller vite sur un PC sans carte graphique :
- les demandes evidentes ("where is my order", "refund", "talk to a person"...) sont reconnues
  par des regles, sans appeler le LLM (reponse instantanee) ; le LLM traite les cas ambigus ;
- les reponses sont courtes (OLLAMA_MAX_TOKENS) et le modele reste en memoire (OLLAMA_KEEP_ALIVE) ;
- LLM_WRITING=false : reponses modeles uniquement (instantanees et exactes).

Si Ollama ne repond pas, des regles simples (mots-cles) prennent le relais :
le chatbot repond moins finement, mais il ne plante pas.
"""
import json
import re
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from app.agents import classifier
from app.config import get_settings

Intent = Literal["order_tracking", "complaint", "ticket_status", "human_handoff", "other"]
Category = Literal["late_delivery", "not_received", "damaged_product", "wrong_item",
                   "refund_request", "other", "none"]


class TriageResult(BaseModel):
    """Ce que l'agent de tri comprend d'un message client."""
    intent: Intent = Field(description="What the customer wants.")
    complaint_category: Category = Field(
        default="none", description="Type of problem if intent is complaint, otherwise none.")


class TriageDecision(TriageResult):
    """TriageResult + qui a decide : regles, modele entraine ou LLM (affiche en mode demo).
    Ces deux champs ne sont jamais demandes au LLM (son schema reste TriageResult)."""
    source: str = "llm"
    confidence: float | None = None


class LLM(Protocol):
    """Interface commune : le vrai LLM (Ollama) et le faux LLM des tests la respectent."""
    def classify(self, message: str, history: list[dict]) -> TriageResult: ...
    def write(self, task: str, facts: dict, message: str) -> str: ...


TRIAGE_PROMPT = """You classify customer support messages for an online store.
Return JSON with two fields.
intent, one of:
- "order_tracking": where is my order, order status, delivery date
- "complaint": a problem with an order (late, not received, damaged, wrong item, refund request)
- "ticket_status": asks about an existing ticket, claim or complaint follow-up
- "human_handoff": wants to talk to a human, an advisor or a real person
- "other": anything else (greetings, questions unrelated to orders)
complaint_category: if intent is "complaint", one of "late_delivery", "not_received",
"damaged_product", "wrong_item", "refund_request", "other"; otherwise "none"."""

WRITER_PROMPT = """You are a customer support assistant for an online store.
Write a short, friendly reply in English (2 or 3 sentences).
STRICT RULES:
- Use ONLY the information in FACTS. Never invent dates, amounts, statuses, delays or promises.
- If something is not in FACTS, say that you do not have this information.
- Amounts are in Brazilian reais: write them like R$ 72.19 (never $ alone, never another currency).
- Do not show JSON or field names. You may quote the order id and the ticket number from FACTS.
- Every sentence must come from FACTS. One short apology is allowed; no other extra sentence."""


class OllamaLLM:
    """LLM local servi par Ollama (modele et adresse lus dans .env)."""

    def __init__(self, use_model: bool = True) -> None:
        """use_model=False : Qwen seul pour comprendre ET ecrire (moteur "qwen" de la comparaison).
        use_model=True (le chat) : hybride, notre modele comprend et ecrit les cas clairs, Qwen les autres."""
        self.hybrid = use_model  # lu par le graphe : notre modele ecrit les cas clairs
        from langchain_ollama import ChatOllama

        settings = get_settings()
        options = {
            "model": settings.ollama_model,
            "base_url": settings.ollama_base_url,
            "temperature": 0,
            "keep_alive": settings.ollama_keep_alive,
            "num_predict": settings.ollama_max_tokens,
            "client_kwargs": {"timeout": settings.ollama_timeout},
        }
        if settings.ollama_think is not None:
            options["reasoning"] = settings.ollama_think
        self._ecrit = settings.llm_writing
        self._modele = use_model
        self._chat = ChatOllama(**options)
        self._classifier = self._chat.with_structured_output(TriageResult)

    def classify(self, message: str, history: list[dict]) -> TriageResult:
        evident = classify_confident(message)
        if evident is not None:
            return TriageDecision(**evident.model_dump(), source="rules")  # cas evident : pas de LLM
        devine = deviner_avec_modele(message) if getattr(self, "_modele", True) else None
        if devine is not None:
            return devine  # notre modele entraine est sur de lui : pas besoin du LLM
        contexte = "\n".join(f"{tour['role']}: {tour['content']}" for tour in history[-4:])
        demande = f"Conversation so far:\n{contexte or '(none)'}\n\nNew customer message:\n{message}"
        resultat = self._classifier.invoke([("system", TRIAGE_PROMPT), ("human", demande)])
        return TriageDecision(**resultat.model_dump(), source="llm")

    def write(self, task: str, facts: dict, message: str) -> str:
        if not self._ecrit:
            return ""  # reponse vide -> le garde-fou la rejette -> reponse modele (instantanee)
        faits = json.dumps(facts, ensure_ascii=False, default=str, indent=1)
        demande = f"FACTS:\n{faits}\n\nTASK: {task}\n\nCUSTOMER MESSAGE: {message}"
        reponse = self._chat.invoke([("system", WRITER_PROMPT), ("human", demande)])
        return str(reponse.content).strip()


# ---------------------------------------------------------------------------
# Regles sans LLM : utilisees en priorite (demande d'humain, identifiants)
# et en secours si Ollama ne repond pas.
# ---------------------------------------------------------------------------
ORDER_ID = re.compile(r"\b[0-9a-f]{32}\b", re.IGNORECASE)
TICKET_NUMERO = re.compile(r"(?:ticket|claim|case)\s*(?:number|no\.?|n\.?)?\s*#?\s*(\d{1,9})\b|#(\d{1,9})\b",
                           re.IGNORECASE)

MOTS_HUMAIN = re.compile(
    r"\b(human|real person|a person|someone|advisor|adviser|representative|operator|"
    r"customer service agent|live agent|talk to an agent|speak to an agent)\b", re.IGNORECASE)

MOTS_CATEGORIES = [
    ("refund_request", r"\b(refund|money back|reimburs\w*|chargeback)\b"),
    ("damaged_product", r"\b(damaged|broken|defective|cracked|faulty|scratched)\b"),
    ("wrong_item", r"\b(wrong (item|product|size|color|colour|order)|not what i ordered|different (item|product))\b"),
    ("not_received", r"\b(not received|never received|never arrived|didn'?t receive|did not receive|"
                     r"haven'?t received|have not received|lost|missing)\b"),
    ("late_delivery", r"\b(late|delay(ed)?|still waiting|taking too long|overdue|not arrived yet)\b"),
]
MOTS_TICKET = re.compile(r"\b(ticket|claim|case|complaint)\b", re.IGNORECASE)
MOTS_SUIVI = re.compile(r"\b(update|status|news|follow[- ]?up|progress|answer|response)\b", re.IGNORECASE)
MOTS_COMMANDE = re.compile(
    r"\b(where|status|track(ing)?|deliver(y|ed)?|arrive|arrival|shipped|shipping|order)\b", re.IGNORECASE)
SUIVI_EVIDENT = re.compile(
    r"\b(where is|where's|track(ing)?|status of|when will .{0,40}(arrive|come|be delivered)|"
    r"has .{0,30}(shipped|been sent))\b", re.IGNORECASE)


def extract_order_id(message: str) -> str | None:
    trouve = ORDER_ID.search(message)
    return trouve.group(0).lower() if trouve else None


def extract_ticket_id(message: str) -> int | None:
    trouve = TICKET_NUMERO.search(message)
    if not trouve:
        return None
    return int(trouve.group(1) or trouve.group(2))


def wants_human(message: str) -> bool:
    return bool(MOTS_HUMAIN.search(message))


def complaint_category(message: str) -> str | None:
    for categorie, motif in MOTS_CATEGORIES:
        if re.search(motif, message, re.IGNORECASE):
            return categorie
    return None


def classify_confident(message: str) -> TriageResult | None:
    """Demandes evidentes, reconnues sans LLM. None = message ambigu : on demande au LLM."""
    if wants_human(message):
        return TriageResult(intent="human_handoff")
    if MOTS_TICKET.search(message) and MOTS_SUIVI.search(message):
        return TriageResult(intent="ticket_status")
    categorie = complaint_category(message)
    if categorie:
        return TriageResult(intent="complaint", complaint_category=categorie)
    if SUIVI_EVIDENT.search(message):
        return TriageResult(intent="order_tracking")
    return None


def deviner_avec_modele(message: str, exiger_categorie: bool = True) -> TriageDecision | None:
    """Intention donnee par notre modele entraine (scripts/entrainer_modele.py), s'il est assez sur.

    Le modele donne l'intention ; la categorie d'une reclamation vient des mots-cles. Sans mot-cle,
    on laisse le LLM choisir la categorie (exiger_categorie=True), ou on met "other" s'il est en panne.
    """
    resultat = classifier.deviner(message)
    if resultat is None:
        return None
    intention, confiance = resultat
    categorie = "none"
    if intention == "complaint":
        categorie = complaint_category(message) or ("other" if not exiger_categorie else "")
        if not categorie:
            return None
    return TriageDecision(intent=intention, complaint_category=categorie, source="model",
                          confidence=round(confiance, 2))


def classify_with_rules(message: str) -> TriageResult:
    """Classification de secours, sans LLM."""
    if wants_human(message):
        return TriageResult(intent="human_handoff")
    if MOTS_TICKET.search(message) and MOTS_SUIVI.search(message):
        return TriageResult(intent="ticket_status")
    categorie = complaint_category(message)
    if categorie:
        return TriageResult(intent="complaint", complaint_category=categorie)
    if MOTS_COMMANDE.search(message):
        return TriageResult(intent="order_tracking")
    return TriageResult(intent="other")

"""
Graphe LangGraph du support client : 4 agents specialises.

    START -> triage -+-> tracking -------------------------------> END
                     +-> complaints -+-> (priorite haute) escalation -> END
                     |               +-------------------------------> END
                     +-> ticket_status ---------------------------> END
                     +-> escalation ------------------------------> END
                     +-> handoff (conversation deja chez un humain) -> END
                     +-> fallback --+-> (2 incomprehensions) escalation -> END
                                    +-------------------------------> END

Regles de securite :
- le client vient TOUJOURS du jeton (customer_id), jamais du message ni du LLM ;
- les donnees sont lues par le code (orders, tickets), filtrees par client ;
- le LLM ne fait que classer et rediger ; sa reponse passe par le garde-fou.
"""
import json
import operator
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from app import observability, orders, tickets
from app.agents import templates
from app.agents.guard import verifier
from app.agents.trained import TrainedModel
from app.agents.llm import (LLM, TriageResult, classify_with_rules, complaint_category, deviner_avec_modele,
                            extract_order_id, extract_ticket_id, wants_human)

# Memoire des conversations (en RAM : perdue au redemarrage de l'API).
CHECKPOINTER = InMemorySaver()
ROUTES = {"order_tracking": "tracking", "complaint": "complaints",
          "ticket_status": "ticket_status", "human_handoff": "escalation", "handoff": "handoff"}
CURRENCY = "BRL (Brazilian real, written R$)"
REFUND_NOTE = "Refunds are simulated in this demo and must be approved by an advisor."


class SupportState(TypedDict, total=False):
    # --- gardes d'un message a l'autre ---
    customer_id: str
    history: Annotated[list[dict], operator.add]
    order_id: str | None          # commande dont on parle
    pending_intent: str | None    # demande en attente d'un numero de commande
    pending_category: str | None
    misunderstood: int            # messages incompris d'affilee
    handoff_ticket_id: int | None # ticket transfere : un conseiller humain a la main
    # --- remis a zero a chaque message ---
    message: str
    intent: str
    category: str
    agent: str
    reply: str
    ticket_id: int | None
    escalated: bool
    escalation_reason: str | None
    source: str                   # "llm" (redige et valide) ou "template"
    llm_available: bool
    triage_source: str | None     # qui a compris le message : rules, model (entraine), llm, context
    triage_confidence: float | None


@dataclass
class Services:
    conn: Any
    llm: LLM


def json_safe(valeur: Any) -> Any:
    """Dates et decimaux -> texte/nombres simples (pour la memoire et pour le LLM)."""
    return json.loads(json.dumps(valeur, default=str))


def tour(role: str, contenu: str, agent: str | None = None) -> list[dict]:
    return [{"role": role, "content": contenu, "agent": agent}]


def faits_suivi(detail: dict) -> dict:
    return {
        "order_id": detail["order_id"],
        "status": detail["status"],
        "status_message": detail["status_message"],
        "purchase_date": templates.day(detail["purchased_at"]),
        "estimated_delivery_date": templates.day(detail["estimated_delivery"]),
        "handed_to_carrier_date": templates.day(detail["handed_to_carrier_at"]),
        "delivered_date": templates.day(detail["delivered_at"]),
        "is_late": detail["is_late"],
        "days_late": detail["days_late"],
        "number_of_items": len(detail["items"]),
        "order_total": detail["order_total"],
        "currency": CURRENCY,
    }


def priorite(categorie: str, faits: dict) -> str:
    """Priorite d'une reclamation : 'high' declenche le transfert a un conseiller."""
    if categorie == "not_received" and faits.get("is_late"):
        return "high"
    if categorie == "late_delivery" and (faits.get("days_late") or 0) >= 7:
        return "high"
    if categorie in ("late_delivery", "not_received", "damaged_product", "wrong_item", "refund_request"):
        return "normal"
    return "low"


# Cas "clairs" : message compris par les regles, par notre modele entraine, ou par le contexte.
CAS_CLAIRS = ("rules", "model", "context")


def construire_graphe(services: Services):
    conn, llm = services.conn, services.llm
    notre_modele = TrainedModel()

    def rediger(tache: str, faits: dict, message: str, modele: str,
                compris_par: str | None = None) -> tuple[str, str, bool]:
        """Qui ecrit la reponse ? -> (texte, source, llm ok)

        Mode hybride (le chat) : pour un cas clair, NOTRE modele ecrit (instantane) ; pour un cas
        difficile, ou si notre modele n'a pas de phrase sure, Qwen ecrit. Le garde-fou verifie
        toujours ; si la reponse est refusee, on envoie le modele de reponse (template)."""
        if getattr(llm, "hybrid", False) and compris_par in CAS_CLAIRS:
            try:
                texte = notre_modele.write(tache, faits, message)
            except Exception:
                texte = ""
            if texte and verifier(texte, faits)[0]:
                return texte, "trained", True
        try:
            texte = llm.write(tache, faits, message)
        except Exception:
            return modele, "template", False
        fidele, _ = verifier(texte, faits)
        # "llm" = Qwen ; "trained" = notre redacteur (moteur "notre modele").
        return (texte, getattr(llm, "source_name", "llm"), True) if fidele else (modele, "template", True)

    def commande_du_client(state: SupportState, intention: str, categorie: str):
        """-> (detail de la commande, mise a jour d'etat, reponse a envoyer si on doit s'arreter)."""
        client = state["customer_id"]
        order_id = state.get("order_id")
        if order_id:
            detail = orders.get_order_for_customer(conn, client, order_id)
            if detail is None:
                return None, {"order_id": None}, templates.order_not_found(order_id)
            return json_safe(detail), {}, None
        liste = orders.list_orders(conn, client)
        if not liste:
            return None, {}, templates.no_orders()
        if len(liste) == 1:
            detail = orders.get_order_for_customer(conn, client, liste[0]["order_id"])
            return json_safe(detail), {"order_id": liste[0]["order_id"]}, None
        attente = {"pending_intent": intention, "pending_category": categorie}
        return None, attente, templates.choose_order(liste)

    # ------------------------------------------------------------------ agents
    def triage(state: SupportState) -> dict:
        """Agent Tri : comprend la demande et choisit l'agent specialise."""
        message = state["message"]
        maj = {"agent": "triage", "reply": "", "ticket_id": None, "escalated": False,
               "escalation_reason": None, "source": "template", "llm_available": True,
               "pending_intent": None, "pending_category": None,
               "triage_source": None, "triage_confidence": None,
               "history": tour("user", message)}
        # Conversation deja transferee a un conseiller : on lui fait suivre le message.
        ticket_humain = state.get("handoff_ticket_id")
        if ticket_humain:
            ticket = tickets.get_ticket_for_customer(conn, state["customer_id"], ticket_humain)
            if ticket and ticket["status"] in tickets.OPEN_STATUSES:
                return {**maj, "intent": "handoff", "category": "none", "ticket_id": ticket_humain}
            maj["handoff_ticket_id"] = None  # ticket resolu ou ferme : les agents reprennent la main

        order_id = extract_order_id(message)
        if order_id:
            maj["order_id"] = order_id

        if wants_human(message):
            resultat = TriageResult(intent="human_handoff")
            maj["triage_source"] = "rules"
        elif order_id and state.get("pending_intent"):
            # Le client repond a notre question "quelle commande ?" : on reprend sa demande.
            resultat = TriageResult(intent=state["pending_intent"],
                                    complaint_category=state.get("pending_category") or "none")
            maj["triage_source"] = "context"
        else:
            try:
                resultat = llm.classify(message, state.get("history", []))
                maj["triage_source"] = getattr(resultat, "source", None)
            except Exception:
                # LLM en panne : notre modele entraine s'il est sur de lui, sinon les regles.
                resultat = deviner_avec_modele(message, exiger_categorie=False) or classify_with_rules(message)
                maj["triage_source"] = getattr(resultat, "source", "rules")
                maj["llm_available"] = False
            maj["triage_confidence"] = getattr(resultat, "confidence", None)

        categorie = resultat.complaint_category
        if resultat.intent == "complaint" and categorie == "none":
            categorie = complaint_category(message) or "other"
        maj["intent"] = resultat.intent
        maj["category"] = categorie if resultat.intent == "complaint" else "none"
        if resultat.intent != "other":
            maj["misunderstood"] = 0
        return maj

    def tracking(state: SupportState) -> dict:
        """Agent Suivi : statut exact de la commande, lu en base."""
        detail, maj, arret = commande_du_client(state, "order_tracking", "none")
        if arret:
            return {**maj, "agent": "tracking", "reply": arret, "history": tour("assistant", arret, "tracking")}
        faits = faits_suivi(detail)
        texte, source, llm_ok = rediger(
            "Tell the customer the current status of the order, the relevant date and whether it is late.",
            faits, state["message"], templates.tracking(faits), state.get("triage_source"))
        return {**maj, "agent": "tracking", "reply": texte, "source": source,
                "llm_available": state.get("llm_available", True) and llm_ok,
                "history": tour("assistant", texte, "tracking")}

    def complaints(state: SupportState) -> dict:
        """Agent Reclamations : consulte la commande, cree (ou retrouve) le ticket."""
        categorie = state.get("category") or "other"
        detail, maj, arret = commande_du_client(state, "complaint", categorie)
        if arret:
            return {**maj, "agent": "complaints", "reply": arret,
                    "history": tour("assistant", arret, "complaints")}
        client = state["customer_id"]
        suivi = faits_suivi(detail)
        ticket = tickets.find_open_ticket(conn, client, detail["order_id"], categorie)
        nouveau = ticket is None
        if nouveau:
            montant = detail["order_total"] if categorie == "refund_request" else None
            ticket = tickets.create_ticket(conn, client, detail["order_id"], categorie, state["message"],
                                           priority=priorite(categorie, suivi), refund_amount=montant)
        faits = {
            "order_id": detail["order_id"],
            "order_status": detail["status"],
            "is_late": suivi["is_late"],
            "days_late": suivi["days_late"],
            "ticket_id": ticket["ticket_id"],
            "ticket_status": templates.TICKET_STATUS_LABELS.get(ticket["status"], ticket["status"]),
            "problem": templates.CATEGORY_LABELS.get(categorie, categorie),
            "new_ticket": nouveau,
            "refund_requested_amount": ticket["refund_amount"] if ticket["refund_status"] == "requested" else None,
            "currency": CURRENCY,
        }
        if faits["refund_requested_amount"] is not None:
            faits["refund_note"] = REFUND_NOTE
        texte, source, llm_ok = rediger(
            "Apologize briefly, give the ticket number and explain that the support team will follow up. "
            "If new_ticket is false, say that a ticket was already open for this issue.",
            faits, state["message"], templates.complaint(faits), state.get("triage_source"))
        escalader = ticket["priority"] == "high" and not ticket["escalated"]
        resultat = {**maj, "agent": "complaints", "reply": texte, "source": source,
                    "ticket_id": ticket["ticket_id"],
                    "llm_available": state.get("llm_available", True) and llm_ok,
                    "escalation_reason": "high priority complaint" if escalader else None}
        if not escalader:  # sinon, l'agent Escalade ecrira la reponse finale
            resultat["history"] = tour("assistant", texte, "complaints")
        return resultat

    def ticket_status(state: SupportState) -> dict:
        """Agent Reclamations (suivi) : etat des tickets du client."""
        client = state["customer_id"]
        numero = extract_ticket_id(state["message"])
        if numero is not None:
            ticket = tickets.get_ticket_for_customer(conn, client, numero)
            texte = templates.ticket_detail(ticket) if ticket else templates.ticket_not_found(numero)
        else:
            texte = templates.tickets_list(tickets.list_tickets(conn, client))
        return {"agent": "complaints", "reply": texte, "history": tour("assistant", texte, "complaints")}

    def escalation(state: SupportState) -> dict:
        """Agent Escalade : transfere la conversation a un conseiller humain."""
        client = state["customer_id"]
        raison = state.get("escalation_reason") or "the customer asked for a human advisor"
        ticket_id = state.get("ticket_id")
        if ticket_id is None:
            order_id = state.get("order_id")
            if order_id and orders.get_order_for_customer(conn, client, order_id) is None:
                order_id = None  # on n'enregistre jamais la commande d'un autre client
            ticket = (tickets.find_open_ticket(conn, client, order_id, "human_request")
                      or tickets.create_ticket(conn, client, order_id, "human_request", state["message"]))
            ticket_id = ticket["ticket_id"]
        tickets.escalate_ticket(conn, client, ticket_id, raison)
        # Le conseiller doit voir la conversation : on copie les derniers echanges dans le ticket.
        extrait = "\n".join(f"{t['role']}: {t['content']}" for t in state.get("history", [])[-6:])
        if extrait:
            tickets.add_event(conn, ticket_id, "system", "conversation", extrait)
        transfert = templates.escalation(ticket_id)
        texte = f"{state['reply']} {transfert}" if state.get("reply") else transfert
        return {"agent": "escalation", "reply": texte, "ticket_id": ticket_id, "escalated": True,
                "escalation_reason": raison, "misunderstood": 0, "handoff_ticket_id": ticket_id,
                "history": tour("assistant", texte, "escalation")}

    def handoff(state: SupportState) -> dict:
        """Conversation chez un conseiller : le message du client est ajoute a son ticket."""
        ticket_id = state["handoff_ticket_id"]
        tickets.add_event(conn, ticket_id, "customer", "message", state["message"])
        texte = templates.forwarded(ticket_id)
        return {"agent": "escalation", "reply": texte, "ticket_id": ticket_id, "escalated": True,
                "history": tour("assistant", texte, "escalation")}

    def fallback(state: SupportState) -> dict:
        """Demande hors sujet : politesse, aide, ou transfert apres 2 incomprehensions."""
        message = state["message"]
        if templates.GREETING.match(message):
            texte = templates.greeting()
        elif templates.THANKS.match(message):
            texte = templates.thanks()
        else:
            nombre = state.get("misunderstood", 0) + 1
            if nombre >= 2:
                return {"misunderstood": nombre,
                        "escalation_reason": "the assistant did not understand the customer twice in a row"}
            texte = templates.help_message()
            return {"agent": "triage", "reply": texte, "misunderstood": nombre,
                    "history": tour("assistant", texte, "triage")}
        return {"agent": "triage", "reply": texte, "history": tour("assistant", texte, "triage")}

    # ------------------------------------------------------------------ graphe
    def apres_triage(state: SupportState) -> str:
        return ROUTES.get(state.get("intent"), "fallback")

    def vers_escalade(state: SupportState) -> str:
        return "escalation" if state.get("escalation_reason") else "end"

    graphe = StateGraph(SupportState)
    for nom, fonction in [("triage", triage), ("tracking", tracking), ("complaints", complaints),
                          ("ticket_status", ticket_status), ("escalation", escalation),
                          ("handoff", handoff), ("fallback", fallback)]:
        graphe.add_node(nom, fonction)
    graphe.add_edge(START, "triage")
    graphe.add_conditional_edges("triage", apres_triage, {
        "tracking": "tracking", "complaints": "complaints", "ticket_status": "ticket_status",
        "escalation": "escalation", "handoff": "handoff", "fallback": "fallback"})
    graphe.add_conditional_edges("complaints", vers_escalade, {"escalation": "escalation", "end": END})
    graphe.add_conditional_edges("fallback", vers_escalade, {"escalation": "escalation", "end": END})
    for nom in ("tracking", "ticket_status", "escalation", "handoff"):
        graphe.add_edge(nom, END)
    return graphe.compile(checkpointer=CHECKPOINTER)


def run_turn(conn, llm: LLM, customer_id: str, conversation_id: str, message: str) -> dict:
    """Traite UN message client et renvoie la reponse de l'agent."""
    graphe = construire_graphe(Services(conn=conn, llm=llm))
    # La memoire est rangee par client ET par conversation : impossible de lire celle d'un autre.
    config = {"configurable": {"thread_id": f"{customer_id}:{conversation_id}"}}
    # Etape 7 : si Langfuse est configure, chaque message devient une trace (sinon rien ne change).
    with observability.suivi(customer_id, conversation_id) as callbacks:
        if callbacks:
            config["callbacks"] = callbacks
            config["run_name"] = "support-turn"
        etat = graphe.invoke({"customer_id": customer_id, "message": message}, config)
    return {
        "reply": etat["reply"],
        "agent": etat["agent"],
        "intent": etat.get("intent"),
        "order_id": etat.get("order_id"),
        "ticket_id": etat.get("ticket_id"),
        "escalated": etat.get("escalated", False),
        "source": etat.get("source", "template"),
        "llm_available": etat.get("llm_available", True),
        "triage_source": etat.get("triage_source"),
        "triage_confidence": etat.get("triage_confidence"),
    }

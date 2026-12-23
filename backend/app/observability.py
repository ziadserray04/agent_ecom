"""
Etape 7 - Observabilite avec Langfuse.

Chaque message du chatbot devient une "trace" sur le site de Langfuse : les agents traverses
(triage, tracking, complaints...), les appels au LLM et le temps de chaque etape.

C'est FACULTATIF : sans LANGFUSE_PUBLIC_KEY et LANGFUSE_SECRET_KEY dans .env, ou avec
LANGFUSE_ENABLED=false, rien n'est envoye et le chatbot marche exactement pareil.
Une erreur de Langfuse (pas d'Internet, mauvaise cle...) ne bloque jamais une reponse.
"""
import logging
import os
from contextlib import contextmanager

log = logging.getLogger(__name__)
NON = {"0", "false", "no", "non", "off"}


def langfuse_active() -> bool:
    """Vrai si les deux cles sont presentes et que Langfuse n'est pas coupe."""
    if os.getenv("LANGFUSE_ENABLED", "true").strip().lower() in NON:
        return False
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
                and os.getenv("LANGFUSE_SECRET_KEY", "").strip())


@contextmanager
def suivi(customer_id: str, conversation_id: str):
    """Donne les callbacks a passer a LangGraph pour UN message ([] si Langfuse est coupe).

    La trace porte le client (user_id) et la conversation (session_id) : dans Langfuse,
    on retrouve tous les messages d'une meme conversation.
    """
    if not langfuse_active():
        yield []
        return
    try:
        from langfuse import propagate_attributes
        from langfuse.langchain import CallbackHandler

        handler = CallbackHandler()
        attributs = propagate_attributes(trace_name="support-chat", user_id=customer_id,
                                         session_id=conversation_id, tags=["agent_ecom"])
        attributs.__enter__()
    except Exception as erreur:  # noqa: BLE001 - Langfuse ne doit jamais casser le chatbot
        log.warning("Langfuse ignore pour ce message : %s", erreur)
        yield []
        return
    try:
        yield [handler]
    finally:
        try:
            attributs.__exit__(None, None, None)
        except Exception as erreur:  # noqa: BLE001
            log.warning("Langfuse : %s", erreur)


def vider() -> None:
    """Envoie tout de suite les traces en attente (a appeler a la fin d'un script)."""
    if not langfuse_active():
        return
    try:
        from langfuse import get_client

        get_client().flush()
    except Exception as erreur:  # noqa: BLE001
        log.warning("Langfuse : envoi des traces impossible : %s", erreur)

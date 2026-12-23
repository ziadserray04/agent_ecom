"""
Etape 7 - Explique comment l'agent Tri comprend un message (page "Our model" de l'interface).

Meme ordre que dans graph.py :  demande d'humain / regles evidentes  ->  notre modele entraine  ->  LLM.
Le LLM n'est jamais appele ici : la reponse est immediate et ne contient aucune donnee client.
"""
from app.agents import classifier
from app.agents.llm import classify_confident, deviner_avec_modele, wants_human


def expliquer(message: str) -> dict:
    """Probabilites du modele pour chaque intention, et qui repondrait dans l'application."""
    analyse = classifier.analyser(message)
    probabilites = analyse.get("probabilities", {})
    classement = sorted(probabilities_list(probabilites), key=lambda p: p["probability"], reverse=True)
    predite = classement[0] if classement else None
    seuil = analyse.get("threshold")
    resultat = {
        "available": analyse.get("available", False),
        "probabilities": classement,
        "predicted": predite["intent"] if predite else None,
        "confidence": predite["probability"] if predite else None,
        "threshold": seuil,
        "model_ms": analyse.get("ms"),
    }

    evident = TriageHumain() if wants_human(message) else classify_confident(message)
    if evident is not None:
        return {**resultat, "decision": "rules", "decision_intent": evident.intent,
                "reason": "Clear keywords: the rules answer instantly, before the model."}
    if not resultat["available"]:
        return {**resultat, "decision": "llm", "decision_intent": None,
                "reason": "Our model is not trained yet: the LLM decides."}
    if analyse.get("too_short"):
        return {**resultat, "decision": "llm", "decision_intent": None,
                "reason": "The message is too short: it depends on the conversation, so the LLM decides."}
    pourcent, pourcent_seuil = round(predite["probability"] * 100), round(seuil * 100)
    devine = deviner_avec_modele(message)
    if devine is not None:
        return {**resultat, "decision": "model", "decision_intent": devine.intent,
                "reason": f"Our model is confident ({pourcent}% >= {pourcent_seuil}%): it answers alone, "
                          "without the LLM."}
    if predite["intent"] == "complaint" and predite["probability"] >= seuil:
        return {**resultat, "decision": "llm", "decision_intent": None,
                "reason": "Our model recognises a complaint, but no keyword gives its category: "
                          "the LLM chooses the category."}
    return {**resultat, "decision": "llm", "decision_intent": None,
            "reason": f"Our model hesitates ({pourcent}% < {pourcent_seuil}%): the LLM (Qwen) decides."}


def probabilities_list(probabilites: dict) -> list[dict]:
    return [{"intent": intention, "probability": p} for intention, p in probabilites.items()]


class TriageHumain:
    """Meme cas que dans graph.py : le client demande un humain (mots-cles)."""
    intent = "human_handoff"

"""
Etape 7 - NOTRE modele entraine : il fait le meme travail que Qwen, SANS LLM.

- partie 1, comprendre : regles evidentes, sinon notre classifieur d'intentions ;
- partie 2, rediger : notre redacteur choisit la phrase, et le template ajoute les FAITS de la base.
Il respecte le meme contrat que OllamaLLM (classify / write) : le graphe des agents ne change pas.
Si un modele n'est pas encore entraine, on retombe sur les regles ou sur le template.
"""
from app.agents import classifier, templates, writer
from app.agents.llm import TriageDecision, TriageResult, classify_confident, classify_with_rules, complaint_category

CATEGORIES = {libelle: code for code, libelle in templates.CATEGORY_LABELS.items()}
EXCUSE = "I'm sorry about this. "


class TrainedModel:
    """Notre modele entraine (2 parties), a la place du modele pre-entraine."""

    source_name = "trained"  # le graphe marque ainsi les reponses ecrites par notre redacteur

    def classify(self, message: str, history: list[dict]) -> TriageResult:
        evident = classify_confident(message)
        if evident is not None:
            return TriageDecision(**evident.model_dump(), source="rules")
        prediction = classifier.predire(message)  # sans seuil : ici, pas de LLM pour prendre le relais
        if prediction is None:
            return TriageDecision(**classify_with_rules(message).model_dump(), source="rules")
        intention, confiance = prediction
        categorie = (complaint_category(message) or "other") if intention == "complaint" else "none"
        return TriageDecision(intent=intention, complaint_category=categorie, source="model",
                              confidence=round(confiance, 2))

    def write(self, task: str, facts: dict, message: str) -> str:
        if "problem" in facts:
            intention, categorie = "complaint", CATEGORIES.get(facts["problem"], "other")
            faits_texte = templates.complaint(facts)
        else:
            intention, categorie = "order_tracking", "none"
            faits_texte = templates.tracking(facts)
        choix = writer.rediger(message, intention, categorie, facts)
        if choix is None:
            return ""  # redacteur absent -> le graphe utilise le template (source "template")
        phrase = choix[0]
        if faits_texte.startswith(EXCUSE):
            faits_texte = faits_texte[len(EXCUSE):]  # notre phrase fait deja l'accueil
        return f"{phrase} {faits_texte}"

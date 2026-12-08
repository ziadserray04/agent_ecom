"""Faux LLM pour les tests : rapide, previsible, sans Ollama."""
from app.agents.llm import TriageResult, classify_with_rules


class FakeLLM:
    """mode "fidele" : redige avec les faits ; "invente" : ajoute des chiffres faux ; "panne" : erreur."""

    def __init__(self, mode: str = "fidele") -> None:
        self.mode = mode
        self.appels_classify = 0

    def classify(self, message: str, history: list[dict]) -> TriageResult:
        self.appels_classify += 1
        if self.mode == "panne":
            raise ConnectionError("Ollama est arrete")
        return classify_with_rules(message)

    def write(self, task: str, facts: dict, message: str) -> str:
        if self.mode == "panne":
            raise ConnectionError("Ollama est arrete")
        if self.mode == "invente":
            return "Good news: your order will arrive in 3 days and you will get $999.99 back."
        morceaux = ["Thank you for your message."]
        if facts.get("order_id"):
            morceaux.append(f"I checked order {facts['order_id']}.")
        if facts.get("ticket_id"):
            morceaux.append(f"Your ticket is #{facts['ticket_id']}.")
        return " ".join(morceaux)

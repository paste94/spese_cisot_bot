"""Suggerimento di categoria e sottocategoria con un modello AI.

È un aiuto facoltativo: se non riesce restituisce il motivo e l'utente sceglie dai
pulsanti. Al modello arrivano descrizione e categorie, mai prezzo o nomi.
"""

import logging
from dataclasses import dataclass

from llm_gateway import LLMError

logger = logging.getLogger(__name__)

UNSURE = "NON SO"
PROMPT = """Classifichi le spese di una famiglia italiana.
Scegli dall'elenco la voce più adatta alla spesa descritta.
Rispondi solo con la voce, copiata esattamente, senza altro testo.
Se la descrizione non basta per scegliere, rispondi {unsure}.

Elenco:
{options}"""


@dataclass(frozen=True)
class Suggestion:
    choice: tuple = None  # (categoria, sottocategoria)
    reason: str = ""  # se choice manca: il motivo, da mostrare all'utente


class Suggester:
    def __init__(self, gateway):
        self._gateway = gateway

    def suggest(self, description: str, categories: dict) -> Suggestion:
        """Sceglie una voce di `categories`, oppure spiega perché non ci riesce."""
        options = {
            f"{category} > {sub}".strip(): (category, sub)
            for category, subs in categories.items() for sub in subs
        }
        prompt = PROMPT.format(unsure=UNSURE, options="\n".join(options))
        try:
            answer = self._gateway.ask(prompt, f"Spesa: {description}")
        except LLMError as e:
            return Suggestion(reason=str(e))
        if answer.text in options:
            logger.info("Categoria suggerita da %s", answer.model)
            return Suggestion(options[answer.text])
        if answer.text == UNSURE:
            reason = "il modello AI non ha capito a quale categoria appartiene questa descrizione"
        else:
            logger.warning("Risposta di %s non in elenco: %.80r", answer.model, answer.text)
            reason = "il modello AI ha proposto una categoria che non è in questo foglio"
        return Suggestion(reason=reason)

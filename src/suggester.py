"""Suggerimento di categoria e sottocategoria con Gemini.

È un aiuto facoltativo: senza chiave, o con qualunque errore, restituisce None e
l'utente sceglie dai pulsanti. A Google arriva la descrizione, mai prezzo o nomi.
"""

import logging

import requests

logger = logging.getLogger(__name__)

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
UNSURE = "NON SO"
PROMPT = """Classifichi le spese di una famiglia italiana.
Scegli dall'elenco la voce più adatta alla spesa descritta.
Rispondi solo con la voce, copiata esattamente, senza altro testo.
Se la descrizione non basta per scegliere, rispondi {unsure}.

Elenco:
{options}"""


class Suggester:
    def __init__(self, api_key, model: str):
        self._api_key = api_key
        self._model = model

    def suggest(self, description: str, categories: dict):
        """(categoria, sottocategoria) presa da `categories`, oppure None."""
        if not self._api_key:
            return None
        options = {
            f"{category} > {sub}".strip(): (category, sub)
            for category, subs in categories.items() for sub in subs
        }
        try:
            answer = self._ask(description, options)
        except Exception as e:
            # Solo il tipo: il testo dell'errore non deve portare dati nel log.
            logger.warning("Gemini non disponibile: %s", type(e).__name__)
            return None
        if answer not in options and answer != UNSURE:
            logger.warning("Risposta di Gemini non in elenco: %.80r", answer)
        return options.get(answer)

    def _ask(self, description, options) -> str:
        prompt = PROMPT.format(unsure=UNSURE, options="\n".join(options))
        response = requests.post(
            URL.format(model=self._model),
            headers={"x-goog-api-key": self._api_key},
            json={
                "systemInstruction": {"parts": [{"text": prompt}]},
                "contents": [{"role": "user", "parts": [{"text": f"Spesa: {description}"}]}],
            },
            timeout=(5, 15),
        )
        if not response.ok:
            logger.warning("Gemini ha risposto %s", response.status_code)
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()

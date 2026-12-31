"""Suggerimento di categoria e sottocategoria con Gemini.

È un aiuto facoltativo: senza chiave, o con qualunque errore, restituisce il motivo
e l'utente sceglie dai pulsanti. A Google arriva la descrizione, mai prezzo o nomi.
"""

import logging
from dataclasses import dataclass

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


@dataclass(frozen=True)
class Suggestion:
    choice: tuple = None  # (categoria, sottocategoria)
    reason: str = ""  # se choice manca: il motivo, da mostrare all'utente


def _http_reason(status: int) -> str:
    if status == 429:
        return "raggiunto il limite di richieste gratuite di Gemini, riprova più tardi"
    if status == 404:
        return "il modello di Gemini configurato non esiste più (errore 404)"
    if status in (400, 401, 403):
        return f"Google ha rifiutato la richiesta, controlla GEMINI_API_KEY (errore {status})"
    if status >= 500:
        return f"Gemini è momentaneamente non disponibile (errore {status})"
    return f"errore {status} da Gemini"


class Suggester:
    def __init__(self, api_key, model: str):
        self._api_key = api_key
        self._model = model

    def suggest(self, description: str, categories: dict) -> Suggestion:
        """Sceglie una voce di `categories`, oppure spiega perché non ci riesce."""
        if not self._api_key:
            return Suggestion(reason=(
                "manca GEMINI_API_KEY nel file .env, "
                "o il bot non è stato riavviato dopo averla aggiunta"
            ))
        options = {
            f"{category} > {sub}".strip(): (category, sub)
            for category, subs in categories.items() for sub in subs
        }
        try:
            answer = self._ask(description, options)
        except requests.HTTPError as e:
            reason = _http_reason(e.response.status_code)
        except requests.Timeout:
            reason = "Gemini non ha risposto in tempo"
        except requests.ConnectionError:
            reason = "problema di connessione con Gemini"
        except Exception as e:
            # Solo il tipo: il testo dell'errore non deve portare dati nel log.
            logger.warning("Risposta di Gemini illeggibile: %s", type(e).__name__)
            reason = "Gemini ha dato una risposta vuota o illeggibile"
        else:
            if answer in options:
                return Suggestion(options[answer])
            if answer == UNSURE:
                reason = "Gemini non ha capito a quale categoria appartiene questa descrizione"
            else:
                logger.warning("Risposta di Gemini non in elenco: %.80r", answer)
                reason = "Gemini ha proposto una categoria che non è in questo foglio"
        logger.warning("Nessun suggerimento: %s", reason)
        return Suggestion(reason=reason)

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
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()

"""Unico punto che parla con un modello AI.

Usa l'API "chat completions" in stile OpenAI, offerta da Gemini e da quasi tutti
gli altri fornitori: per cambiare fornitore basta modificare il file .env.
I modelli si provano nell'ordine configurato finché uno risponde.
"""

import logging
from dataclasses import dataclass

import requests

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODELS = "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-helium,gemini-3.8-flash"
DEFAULT_TIMEOUT = 12.0  # secondi, per ogni modello


class LLMError(Exception):
    """Nessun modello ha risposto. Il testo è il motivo, da mostrare all'utente."""


@dataclass(frozen=True)
class LLMSettings:
    api_key: str
    base_url: str
    models: tuple
    timeout: float

    @classmethod
    def from_env(cls, env):
        """Legge le variabili LLM_*. Una variabile assente o vuota usa il default."""
        def get(name, default=""):
            return (env.get(name) or "").strip() or default

        try:
            timeout = float(get("LLM_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT)))
            if not 0 < timeout < 120:
                raise ValueError
        except ValueError:
            logger.warning("LLM_TIMEOUT_SECONDS non valido, uso %s", DEFAULT_TIMEOUT)
            timeout = DEFAULT_TIMEOUT
        models = [name.strip() for name in get("LLM_MODELS", DEFAULT_MODELS).split(",")]
        return cls(
            # GEMINI_API_KEY è il nome usato prima del gateway.
            api_key=get("LLM_API_KEY") or get("GEMINI_API_KEY"),
            base_url=get("LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            models=tuple(dict.fromkeys(name for name in models if name)),
            timeout=timeout,
        )


@dataclass(frozen=True)
class Answer:
    text: str
    model: str


def _http_reason(status: int) -> str:
    reasons = {
        400: "richiesta o chiave rifiutata", 401: "chiave rifiutata", 403: "chiave rifiutata",
        404: "modello inesistente", 429: "limite di richieste raggiunto",
        503: "sovraccarico",
    }
    default = "non disponibile" if status >= 500 else "errore"
    return f"{reasons.get(status, default)} ({status})"


class LLMGateway:
    def __init__(self, settings: LLMSettings):
        self._settings = settings

    def ask(self, instructions: str, message: str) -> Answer:
        """Risposta del primo modello che funziona, altrimenti LLMError."""
        if not self._settings.api_key:
            raise LLMError(
                "manca LLM_API_KEY nel file .env, o il bot non è stato riavviato dopo averla aggiunta"
            )
        failures = []
        for model in self._settings.models:
            try:
                return Answer(self._call(model, instructions, message), model)
            except requests.HTTPError as e:
                status = e.response.status_code
                reason = _http_reason(status)
            except requests.Timeout:
                status, reason = None, "non ha risposto in tempo"
            except requests.ConnectionError:
                status, reason = None, "problema di connessione"
            except Exception as e:
                # Solo il tipo: il testo dell'errore non deve portare dati nel log.
                status, reason = None, f"risposta illeggibile ({type(e).__name__})"
            logger.warning("Modello %s: %s", model, reason)
            failures.append(f"{model}: {reason}")
            if status in (401, 403):
                break  # la chiave è la stessa per tutti i modelli
        raise LLMError("nessun modello AI ha risposto\n" + "\n".join(f"• {f}" for f in failures))

    def _call(self, model, instructions, message) -> str:
        response = requests.post(
            f"{self._settings.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._settings.api_key}"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": message},
                ],
            },
            timeout=(5, self._settings.timeout),
        )
        response.raise_for_status()
        text = response.json()["choices"][0]["message"]["content"].strip()
        if not text:
            raise ValueError("risposta vuota")
        return text

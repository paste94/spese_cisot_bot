import json
from pathlib import Path

import pytest
import requests
from dotenv import dotenv_values

from llm_gateway import DEFAULT_BASE_URL, DEFAULT_MODELS, Answer, LLMError, LLMGateway, LLMSettings

SETTINGS = LLMSettings("CHIAVE", "https://api.example.com/v1", ("primo", "secondo", "terzo"), 3)


@pytest.fixture
def provider(monkeypatch):
    """Fornitore finto: `replies` associa a ogni modello testo, codice HTTP o eccezione."""
    calls, replies = [], {}

    def post(url, **kwargs):
        model = kwargs["json"]["model"]
        calls.append((model, url, kwargs))
        reply = replies[model]
        if isinstance(reply, Exception):
            raise reply
        response = requests.Response()
        response.status_code = reply if isinstance(reply, int) else 200
        response._content = json.dumps({"choices": [{"message": {"content": reply}}]}).encode()
        return response

    monkeypatch.setattr(requests, "post", post)
    post.calls, post.replies = calls, replies
    return post


def test_first_model_answers(provider):
    provider.replies["primo"] = " ciao\n"
    assert LLMGateway(SETTINGS).ask("istruzioni", "domanda") == Answer("ciao", "primo")
    (_, url, kwargs), = provider.calls
    assert url == "https://api.example.com/v1/chat/completions"
    assert kwargs["headers"] == {"Authorization": "Bearer CHIAVE"}
    assert [m["content"] for m in kwargs["json"]["messages"]] == ["istruzioni", "domanda"]


@pytest.mark.parametrize("failure", [
    503, 500, 429, 404, 400, requests.ReadTimeout(), requests.ConnectTimeout(),
    requests.ConnectionError(), None, "",
])
def test_falls_back_to_the_next_model(provider, failure):
    provider.replies.update(primo=failure, secondo="ok")
    assert LLMGateway(SETTINGS).ask("i", "d") == Answer("ok", "secondo")


def test_every_failure_is_explained(provider):
    provider.replies.update(primo=503, secondo=429, terzo=requests.ReadTimeout())
    with pytest.raises(LLMError) as error:
        LLMGateway(SETTINGS).ask("i", "d")
    text = str(error.value)
    assert "primo: sovraccarico (503)" in text
    assert "secondo: limite di richieste raggiunto (429)" in text
    assert "terzo: non ha risposto in tempo" in text
    assert "CHIAVE" not in text


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_key_stops_immediately(provider, status):
    provider.replies["primo"] = status
    with pytest.raises(LLMError, match="chiave rifiutata"):
        LLMGateway(SETTINGS).ask("i", "d")
    assert len(provider.calls) == 1


def test_without_key_makes_no_request(provider):
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        LLMGateway(LLMSettings.from_env({})).ask("i", "d")
    assert provider.calls == []


def test_settings_from_env():
    settings = LLMSettings.from_env({
        "LLM_API_KEY": "k", "LLM_BASE_URL": "https://x/v1/",
        "LLM_MODELS": " a, b ,,a", "LLM_TIMEOUT_SECONDS": "5",
    })
    assert settings == LLMSettings("k", "https://x/v1", ("a", "b"), 5.0)


@pytest.mark.parametrize("timeout", ["", "boh", "0", "-1", "nan"])
def test_settings_defaults(timeout):
    settings = LLMSettings.from_env({"GEMINI_API_KEY": "vecchia", "LLM_TIMEOUT_SECONDS": timeout})
    assert settings == LLMSettings("vecchia", DEFAULT_BASE_URL, tuple(DEFAULT_MODELS.split(",")), 12.0)


def test_example_file_matches_the_defaults():
    example = dotenv_values(Path(__file__).parent.parent / ".env.example")
    settings = LLMSettings.from_env(example)
    assert settings.base_url == DEFAULT_BASE_URL
    assert ",".join(settings.models) == DEFAULT_MODELS

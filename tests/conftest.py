"""Bot vero, rete finta: nessun test contatta Telegram o Google."""

import json
import threading

import pytest
from telebot import apihelper
from telebot.types import Update

from main import build_bot
from user_store import UserStore


def sheet_url(name):
    return f"https://docs.google.com/spreadsheets/d/{name}/edit?gid=1"


PERSONAL, SHARED, OLD = (sheet_url(n) for n in ("personal", "shared", "old"))


class FakeSheets:
    def __init__(self):
        self.saved = []
        self.error = None
        self.written = threading.Event()

    def get_title(self, url):
        return "Titolo " + url.split("/")[5]

    def add_expense(self, url, expense):
        self.written.set()
        if self.error:
            raise self.error
        self.saved.append((url, expense))


class Chat:
    """Simula un utente che scrive al bot e registra le chiamate a Telegram."""

    def __init__(self):
        self.calls = []
        self.fail_methods = set()
        self.bot = None
        self._id = 100

    def next_id(self):
        self._id += 1
        return self._id

    def fake_request(self, method, url, params=None, **kwargs):
        name = url.rsplit("/", 1)[1]
        self.calls.append((name, params or {}))
        if name in self.fail_methods:
            raise ConnectionError("rete assente")
        result = True
        if name in ("sendMessage", "editMessageText"):
            result = {
                "message_id": self.next_id(), "date": 0,
                "chat": {"id": 1, "type": "private"}, "text": params["text"],
            }

        class Response:
            status_code = 200
            text = json.dumps({"ok": True, "result": result})

            def json(self):
                return json.loads(self.text)

        return Response()

    def _user(self, username):
        return {"id": 7, "is_bot": False, "first_name": "x", "username": username}

    def _message(self, text, sender):
        message = {
            "message_id": self.next_id(), "date": 0, "from": sender,
            "chat": {"id": 1, "type": "private"}, "text": text,
        }
        if text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text)}]
        return message

    def _process(self, **payload):
        update = Update.de_json({"update_id": self.next_id(), **payload})
        self.bot.process_new_updates([update])

    def write(self, text, username="mario"):
        self._process(message=self._message(text, self._user(username)))

    def press(self, data, message_id=1, username="mario"):
        # Il messaggio con i pulsanti è scritto dal bot, non dall'utente.
        message = self._message("domanda", {"id": 999, "is_bot": True, "first_name": "bot"})
        message["message_id"] = message_id
        self._process(callback_query={
            "id": "1", "from": self._user(username), "chat_instance": "1",
            "data": data, "message": message,
        })

    @property
    def replies(self):
        return [p["text"] for name, p in self.calls if name == "sendMessage"]

    def buttons(self):
        """callback_data dell'ultima tastiera inviata."""
        markups = [p["reply_markup"] for _, p in self.calls if p.get("reply_markup")]
        rows = json.loads(markups[-1])["inline_keyboard"]
        return [button["callback_data"] for row in rows for button in row]


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"USER_LIST": [{
        "USERNAME": "mario", "GSHEET_URL": PERSONAL,
        "GSHEET_OLD": [OLD], "SHARED_URL": SHARED,
    }]}))
    return UserStore(path)


@pytest.fixture
def sheets():
    return FakeSheets()


@pytest.fixture
def make_chat(store, sheets, monkeypatch):
    def make(timeout=60):
        chat = Chat()
        monkeypatch.setattr(apihelper, "CUSTOM_REQUEST_SENDER", chat.fake_request)
        chat.bot = build_bot("1:test", store, sheets, timeout=timeout, threaded=False)
        return chat
    return make


@pytest.fixture
def chat(make_chat):
    return make_chat()

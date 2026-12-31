"""Bot vero, rete finta: nessun test contatta Telegram o Google."""

import json
import threading
from datetime import date

import pytest
from telebot import apihelper
from telebot.types import Update

from chat_registry import ChatRegistry
from errors import UserError
from main import build_bot
from sheets import SavedExpense
from suggester import Suggestion
from user_store import UserStore


def sheet_url(name):
    return f"https://docs.google.com/spreadsheets/d/{name}/edit?gid=1"


YEAR = str(date.today().year)
PERSONAL, SHARED = (sheet_url(n) for n in ("personal", "shared"))


class FakeSheets:
    def __init__(self):
        self.saved = []
        self.error = None
        self.problems = []
        self.categories = {"Piacere": ["P - Bar"]}
        self.tagged = []
        self.totals = {}  # url -> {categoria: totale}
        self.charts = {}  # url -> [Chart]
        self.written = threading.Event()

    def service_account_email(self):
        return "bot@example.com"

    def check(self, url):
        if self.error:
            raise self.error
        return "Titolo " + url.split("/")[5], self.problems

    def month_totals(self, url, month):
        if url not in self.totals:
            raise UserError("manca la scheda")
        return self.totals[url]

    def list_charts(self, url):
        return self.charts.get(url, [])

    def chart_image(self, url, chart_id):
        return next(c.title for c in self.charts[url] if c.id == chart_id), b"PNG"

    def add_expense(self, url, expense, when):
        self.written.set()
        if self.error:
            raise self.error
        self.saved.append((url, expense))
        return SavedExpense(url, "Dic", 3, when.day, expense)

    def get_categories(self, url):
        return self.categories

    def set_category(self, saved, category, subcategory):
        if self.error:
            raise self.error
        self.tagged.append((saved.expense.description, category, subcategory))


class FakeSuggester:
    answer = None

    def suggest(self, description, categories):
        return Suggestion(self.answer, "" if self.answer else "motivo di prova")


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
        if name in ("sendMessage", "editMessageText", "sendPhoto"):
            result = {
                "message_id": self.next_id(), "date": 0,
                "chat": {"id": 1, "type": "private"}, "text": params.get("text"),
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
            # Con data 0 telebot lo tratterebbe come messaggio non accessibile.
            "message_id": self.next_id(), "date": 1, "from": sender,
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
        message["reply_markup"] = {
            "inline_keyboard": [[{"text": "originale", "callback_data": data}]]}
        self._process(callback_query={
            "id": "1", "from": self._user(username), "chat_instance": "1",
            "data": data, "message": message,
        })

    def sent_to(self, chat_id):
        return [p["text"] for name, p in self.calls
                if name == "sendMessage" and str(p["chat_id"]) == str(chat_id)]

    def keyboards(self, message_id=1):
        """Le tastiere mostrate via via sul messaggio (None = tolta)."""
        return [p.get("reply_markup") for name, p in self.calls
                if name.startswith("editMessage") and p["message_id"] == message_id]

    def toasts(self):
        return [p.get("text") for name, p in self.calls if name == "answerCallbackQuery"]

    @property
    def replies(self):
        return [p["text"] for name, p in self.calls if name == "sendMessage"]

    @property
    def expense_replies(self):
        """Le risposte senza le proposte di categoria."""
        return [text for text in self.replies if "🏷" not in text]


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "users.json"
    path.write_text(json.dumps({"USER_LIST": [{
        "USERNAME": "mario", "GSHEET_URL": {YEAR: PERSONAL}, "SHARED_URL": {YEAR: SHARED},
    }, {
        # Stesso foglio condiviso di mario, con un link scritto diversamente.
        "USERNAME": "anna", "GSHEET_URL": {YEAR: PERSONAL},
        "SHARED_URL": {YEAR: SHARED.split("?")[0]},
    }, {
        "USERNAME": "luca", "GSHEET_URL": {YEAR: PERSONAL},
        "SHARED_URL": {YEAR: sheet_url("altro")},
    }]}))
    return UserStore(path)


@pytest.fixture
def sheets():
    return FakeSheets()


@pytest.fixture
def chats(tmp_path):
    return ChatRegistry(tmp_path / "chats.json")


@pytest.fixture
def suggester():
    return FakeSuggester()


@pytest.fixture
def make_chat(store, sheets, chats, suggester, monkeypatch):
    def make(timeout=60):
        chat = Chat()
        monkeypatch.setattr(apihelper, "CUSTOM_REQUEST_SENDER", chat.fake_request)
        chat.bot = build_bot("1:test", store, sheets, chats, suggester, timeout=timeout, threaded=False)
        return chat
    return make


@pytest.fixture
def chat(make_chat):
    return make_chat()

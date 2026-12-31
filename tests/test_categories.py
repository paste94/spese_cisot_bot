import json
import os
from unittest.mock import MagicMock

import gspread
import pytest
import requests
from conftest import PERSONAL, YEAR, sheet_url

from errors import UserError
from expense import Expense
from sheets import SavedExpense, Sheets, parse_categories
from suggester import Suggester, Suggestion

CATEGORIES = {"Piacere": ["P - Bar", "P - Cibo"], "Obbligate": ["O - Spesa "]}


@pytest.fixture
def asked(chat, sheets, suggester):
    """Chat con una spesa salvata e la proposta "P - Cibo" in attesa."""
    sheets.categories = CATEGORIES
    suggester.answer = ("Piacere", "P - Cibo")
    chat.write("30 pizza diviso")
    chat.question = chat._id
    return chat


def last_edit(chat):
    return [p for name, p in chat.calls if name == "editMessageText"][-1]


def test_nothing_is_written_without_confirmation(asked, sheets):
    assert asked.replies[-1] == "🏷 pizza - 30.0€\nSuggerimento: Piacere › P - Cibo"
    assert sheets.tagged == []
    asked.press("cat:skip", asked.question)
    asked.press("cat:ok", asked.question)
    assert sheets.tagged == []
    assert "non è più attiva" in asked.replies[-1]


def test_confirm(asked, sheets):
    asked.press("cat:ok", asked.question)
    asked.press("cat:ok", asked.question)
    assert sheets.tagged == [("pizza", "Piacere", "P - Cibo")]
    assert last_edit(asked)["text"] == "🏷 pizza - 30.0€\n✅ Piacere › P - Cibo"


def test_change_with_step_back(asked, sheets):
    asked.press("cat:edit", asked.question)
    assert "cat:c:1" in last_edit(asked)["reply_markup"]
    asked.press("cat:c:0", asked.question)
    assert "cat:s:0:1" in last_edit(asked)["reply_markup"]
    asked.press("cat:edit", asked.question)
    asked.press("cat:c:1", asked.question)
    assert sheets.tagged == []
    asked.press("cat:s:1:0", asked.question)
    assert sheets.tagged == [("pizza", "Obbligate", "O - Spesa ")]


def test_without_suggestion_shows_categories(chat, sheets):
    sheets.categories = CATEGORIES
    chat.write("30 boh diviso")
    assert chat.replies[-1] == (
        "ℹ️ Nessun suggerimento: motivo di prova.\n\n🏷 boh - 30.0€\nScegli la categoria:")
    question = chat._id
    chat.press("cat:c:0", question)
    chat.press("cat:s:0:0", question)
    assert sheets.tagged == [("boh", "Piacere", "P - Bar")]


def test_categories_come_from_the_sheet_of_the_expense(chat, sheets, suggester, store):
    """Ogni foglio ha le sue: mai proporre quelle di un altro utente o foglio."""
    anna = sheet_url("anna")
    data = json.loads(store._path.read_text())
    data["USER_LIST"][1]["GSHEET_URL"] = {YEAR: anna}
    store._path.write_text(json.dumps(data))
    os.utime(store._path, (1, 1))
    by_sheet = {"personal": {"Mario": ["M"]}, "anna": {"Anna": ["A"]}, "shared": {"Comune": ["C"]}}

    def name(url):  # i link di mario e anna al foglio condiviso sono scritti diversamente
        return url.split("/")[5]

    sheets.get_categories = lambda url: by_sheet[name(url)]
    offered, tagged = [], []
    suggester.suggest = lambda description, categories: offered.append(categories) or Suggestion()
    sheets.set_category = lambda saved, *choice: tagged.append((name(saved.url), *choice))

    questions = []
    for username, answer in (("mario", "split:no"), ("anna", "split:no"), ("anna", "split:yes")):
        chat.write("30 pizza", username=username)
        chat.press(answer, chat._id, username=username)
        questions.append((chat._id, username))
    assert offered == [by_sheet["personal"], by_sheet["anna"], by_sheet["shared"]]

    # Le proposte restano separate anche se si risponde in ordine sparso.
    for question, username in reversed(questions):
        chat.press("cat:s:0:0", question, username=username)
    assert tagged == [("shared", "Comune", "C"), ("anna", "Anna", "A"), ("personal", "Mario", "M")]


def test_failed_write_can_be_retried(asked, sheets):
    sheets.error = TimeoutError()
    asked.press("cat:ok", asked.question)
    assert "Errore interno" in asked.replies[-1]
    sheets.error = None
    asked.press("cat:ok", asked.question)
    assert len(sheets.tagged) == 1


@pytest.mark.parametrize("error, text", [
    (UserError("Manca la scheda."), "Manca la scheda."),
    (TimeoutError("x"), "Problema di connessione"),
    (None, "Nella scheda 'Spese' non ci sono categorie"),
])
def test_category_problems_do_not_touch_the_expense(chat, sheets, error, text):
    def fail(url):
        if error:
            raise error
        return {}

    sheets.get_categories = fail
    chat.write("30 pizza diviso")
    assert len(sheets.saved) == 1
    assert chat.replies[0] == "✅ Spesa aggiunta: pizza - 30.0€ CONDIVISO"
    assert "Non posso proporre una categoria. " + text in chat.replies[1]


def test_not_saved_means_no_question(chat, sheets):
    sheets.categories = CATEGORIES
    sheets.error = TimeoutError()
    chat.write("30 pizza diviso")
    assert len(chat.replies) == 1


def test_parse_categories():
    rows = [["Categoria", "Sotto Categoria"], ["Lavoro"], ["", "L - Pasti"], ["", "L - Spesa "], [],
            ["Viaggi"], ["", "V - Cibo"], ["Tot"], ["Verify", ""]]
    assert parse_categories(rows) == {"Lavoro": ["L - Pasti", "L - Spesa "], "Viaggi": ["V - Cibo"]}
    assert parse_categories([]) == {}


HEADER = ["Nome", "Data", "Categoria", "Sotto Categoria", " Speso", "€ 1"]
SAVED = SavedExpense(PERSONAL, "Dic", 3, 9, Expense(5.0, "latte"))


@pytest.fixture
def worksheet(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(gspread, "service_account", lambda **kwargs: client)
    return client.open_by_url.return_value.worksheet.return_value


@pytest.mark.parametrize("rows, row", [
    ([["latte", 9, "", "", 5]], 3),
    ([["pane", 9, "", "", 5], ["x"], ["latte", 9, "", "", 5]], 5),  # riga spostata
    ([["latte", 9, "", "", 5], ["latte", 9, "", "", 5]], 3),  # doppione: vale la riga originale
])
def test_set_category_finds_the_row(worksheet, rows, row):
    worksheet.get_all_values.return_value = [["Spese"], HEADER, *rows]
    Sheets("cred.json").set_category(SAVED, "Obbligate", "O - Spesa ")
    assert worksheet.batch_update.call_args.args[0] == [
        {"range": f"C{row}", "values": [["Obbligate"]]},
        {"range": f"D{row}", "values": [["O - Spesa "]]},
    ]


@pytest.mark.parametrize("rows, reason", [
    ([["pane", 9, "", "", 5]], "Non ritrovo"),
    ([["x"], ["latte", 9, "", "", 5], ["latte", 9, "", "", 5]], "Non ritrovo"),
    ([["latte", 9, "Piacere", "", 5]], "già una categoria"),
])
def test_set_category_never_guesses_or_overwrites(worksheet, rows, reason):
    worksheet.get_all_values.return_value = [["Spese"], HEADER, *rows]
    with pytest.raises(UserError, match=reason):
        Sheets("cred.json").set_category(SAVED, "Obbligate", "O - Spesa ")
    worksheet.batch_update.assert_not_called()


def gemini(monkeypatch, text=None, status=200, error=None):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        if error:
            raise error
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": text}]}}]} if text else {}
        ).encode()
        return response

    monkeypatch.setattr(requests, "post", post)
    return calls


@pytest.mark.parametrize("answer, expected", [
    ("Piacere > P - Bar\n", ("Piacere", "P - Bar")),
    ("Obbligate > O - Spesa", ("Obbligate", "O - Spesa ")),  # conserva il testo del foglio
])
def test_suggester_returns_a_known_category(monkeypatch, answer, expected):
    calls = gemini(monkeypatch, answer)
    assert Suggester("CHIAVE", "modello").suggest("caffè", CATEGORIES) == Suggestion(expected)
    url, kwargs = calls[0]
    assert "CHIAVE" not in url and kwargs["headers"] == {"x-goog-api-key": "CHIAVE"}
    assert kwargs["json"]["contents"][0]["parts"][0]["text"] == "Spesa: caffè"


@pytest.mark.parametrize("reply, reason", [
    ({"text": "NON SO"}, "non ha capito"),
    ({"text": "Inventata > X"}, "non è in questo foglio"),
    ({}, "vuota o illeggibile"),
    ({"status": 400}, "GEMINI_API_KEY"), ({"status": 403}, "GEMINI_API_KEY"),
    ({"status": 404}, "modello"), ({"status": 429}, "limite"), ({"status": 503}, "non disponibile"),
    ({"error": requests.ReadTimeout()}, "in tempo"),
    ({"error": requests.ConnectTimeout()}, "in tempo"),
    ({"error": requests.ConnectionError()}, "connessione"),
])
def test_suggester_explains_why_not(monkeypatch, reply, reason):
    gemini(monkeypatch, **reply)
    result = Suggester("CHIAVE", "modello").suggest("caffè", CATEGORIES)
    assert result.choice is None
    assert reason in result.reason


def test_suggester_without_key_makes_no_request(monkeypatch):
    calls = gemini(monkeypatch, "Piacere > P - Bar")
    assert "riavviato" in Suggester("", "modello").suggest("caffè", CATEGORIES).reason
    assert calls == []

import time

import pytest
from conftest import PERSONAL, SHARED

from errors import UserError
from expense import Expense


@pytest.fixture
def pending_ids(monkeypatch):
    """Raccoglie gli id delle domande quando vengono messe in attesa."""
    import handlers.expenses as module
    ids = []
    original = module.ExpenseFlow._ask

    def spy(self, *args):
        original(self, *args)
        ids.append(list(self._pending)[-1][1])

    monkeypatch.setattr(module.ExpenseFlow, "_ask", spy)
    return ids


def test_split_word_goes_to_shared_sheet(chat, sheets):
    chat.write("30 spesa diviso")
    assert sheets.saved == [(SHARED, Expense(30, "spesa", True))]
    assert chat.expense_replies == ["✅ Spesa aggiunta: spesa - 30.0€ CONDIVISO"]


@pytest.mark.parametrize("answer, url, split", [
    ("split:yes", SHARED, True), ("split:no", PERSONAL, False),
])
def test_answer_chooses_sheet(pending_ids, chat, sheets, answer, url, split):
    chat.write("10 pizza")
    assert sheets.saved == []
    chat.press(answer, pending_ids[0])
    assert sheets.saved == [(url, Expense(10, "pizza", split))]


def test_second_expense_does_not_replace_first(pending_ids, chat, sheets):
    chat.write("10 pizza")
    chat.write("20 birra")
    chat.press("split:yes", pending_ids[0])
    chat.press("split:no", pending_ids[1])
    assert sheets.saved == [
        (SHARED, Expense(10, "pizza", True)), (PERSONAL, Expense(20, "birra", False)),
    ]


def test_double_press_saves_once(pending_ids, chat, sheets):
    chat.write("10 pizza")
    chat.press("split:yes", pending_ids[0])
    chat.press("split:yes", pending_ids[0])
    assert len(sheets.saved) == 1
    assert "non è più attiva" in chat.replies[-1]


def test_timeout_saves_all_as_personal(make_chat, sheets):
    chat = make_chat(timeout=0.05)
    chat.write("10 pizza")
    chat.write("20 birra")
    deadline = time.monotonic() + 5
    while sum("aggiunta" in r for r in chat.replies) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert sorted(e.price for _, e in sheets.saved) == [10, 20]
    assert {url for url, _ in sheets.saved} == {PERSONAL}


def test_saved_even_if_telegram_edit_fails(pending_ids, chat, sheets):
    chat.write("10 pizza")
    chat.fail_methods = {"editMessageText", "answerCallbackQuery"}
    chat.press("split:no", pending_ids[0])
    assert len(sheets.saved) == 1


@pytest.mark.parametrize("error, text", [
    (UserError("manca la scheda"), "NON salvata"),
    (TimeoutError("lento"), "non confermato"),
])
def test_save_failure_is_reported(chat, sheets, error, text):
    sheets.error = error
    chat.write("30 spesa diviso")
    assert text in chat.replies[-1] and "spesa" in chat.replies[-1]


def test_bad_format_is_explained(chat, sheets):
    chat.write("ciao")
    assert "<prezzo> <descrizione>" in chat.replies[-1]
    assert sheets.saved == []


def test_unauthorized_user(chat, sheets):
    chat.write("30 spesa diviso", username="estraneo")
    chat.write("30 spesa diviso", username=None)
    assert sheets.saved == []
    assert all("Non sei autorizzato" in r for r in chat.replies)


@pytest.mark.parametrize("data", ["si_split", "sheet:new"])
def test_old_buttons_are_harmless(chat, sheets, data):
    chat.press(data)
    assert sheets.saved == []
    assert chat.calls[-1][0] == "answerCallbackQuery"

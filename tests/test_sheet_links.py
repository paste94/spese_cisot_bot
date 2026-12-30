import json
import os
from datetime import date

import pytest
from conftest import PERSONAL, SHARED, YEAR, sheet_url

import handlers.expenses
import user_store
from errors import UserError

NEXT = str(int(YEAR) + 1)
NEW_URL = sheet_url("nuovo")


def set_link(chat, kind, year, url=NEW_URL, answer="link:ok", username="mario"):
    chat.press(f"link:set:{kind}:{year}", username=username)
    chat.write(url, username=username)
    chat.press(answer, message_id=chat._id, username=username)


def saved_user(store, username="mario"):
    data = json.loads(store._path.read_text())
    return next(u for u in data["USER_LIST"] if u["USERNAME"] == username)


def test_menu_shows_links_and_years(chat):
    chat.write("/foglio")
    assert f"{YEAR}: {PERSONAL}" in chat.replies[0]
    markup = chat.calls[-1][1]["reply_markup"]
    for data in (f"p:{YEAR}", f"p:{NEXT}", f"s:{YEAR}", f"s:{NEXT}"):
        assert f"link:set:{data}" in markup


def test_next_year_keeps_current(chat, store, sheets):
    set_link(chat, "p", NEXT)
    assert saved_user(store)["GSHEET_URL"] == {YEAR: PERSONAL, NEXT: NEW_URL}
    assert f"dal 1° gennaio {NEXT}" in chat.replies[1]
    assert "✅" in chat.replies[-1]
    # Il personale degli altri non cambia.
    assert saved_user(store, "anna")["GSHEET_URL"] == {YEAR: PERSONAL}
    # Fino a fine anno le spese vanno ancora nel foglio attuale.
    chat.write("30 spesa diviso")
    assert sheets.saved[0][0] == SHARED


def test_expense_uses_the_sheet_of_its_year(chat, store, sheets, monkeypatch):
    set_link(chat, "s", NEXT)

    class NewYear(handlers.expenses.datetime):
        @classmethod
        def now(cls):
            return cls(int(NEXT), 1, 1)

    monkeypatch.setattr(handlers.expenses, "datetime", NewYear)
    chat.write("30 spesa diviso")
    assert sheets.saved[0][0] == NEW_URL


def test_expense_without_sheet_for_the_year_is_refused(chat, store, sheets):
    data = json.loads(store._path.read_text())
    data["USER_LIST"][0]["SHARED_URL"] = {"2020": SHARED}
    store._path.write_text(json.dumps(data))
    os.utime(store._path, (1, 1))
    chat.write("30 spesa diviso")
    assert sheets.saved == []
    assert f"condiviso del {YEAR} non è ancora impostato. Usa /foglio" in chat.replies[-1]


def test_shared_link_changes_for_everyone_sharing(chat, chats, store):
    chats.remember("anna", 22)
    chats.remember("luca", 33)
    set_link(chat, "s", NEXT)
    assert "Vale anche per: anna." in chat.replies[1]
    assert saved_user(store, "anna")["SHARED_URL"][NEXT] == NEW_URL
    assert NEXT not in saved_user(store, "luca")["SHARED_URL"]
    assert NEW_URL in chat.sent_to(22)[0] and "mario" in chat.sent_to(22)[0]
    assert chat.sent_to(33) == []
    assert store.get_sharing_users("mario") == ["anna"]


def test_same_year_replacement_goes_to_history(chat, store):
    set_link(chat, "p", YEAR)
    user = saved_user(store)
    assert user["GSHEET_URL"] == {YEAR: NEW_URL}
    assert user["SOSTITUITI"] == [{
        "CAMPO": "GSHEET_URL", "ANNO": YEAR, "LINK": PERSONAL,
        "SOSTITUITO_IL": date.today().isoformat(),
    }]


def test_cancel_and_double_confirm(chat, store):
    before = store._path.read_text()
    set_link(chat, "p", NEXT, answer="link:no")
    chat.press("link:ok", message_id=chat._id)
    assert store._path.read_text() == before
    assert "scaduta" in chat.replies[-1]


def test_old_sheet_is_refused_then_retry(chat, store):
    set_link(chat, "p", NEXT, url=PERSONAL.split("?")[0])
    assert any(f"già il foglio personale del {YEAR}" in r for r in chat.replies)
    chat.write(NEW_URL)
    chat.press("link:ok", message_id=chat._id)
    assert store.get_link("mario", user_store.PERSONAL, int(NEXT)) == NEW_URL


def test_inaccessible_sheet_changes_nothing(chat, store, sheets):
    before = store._path.read_text()
    sheets.error = UserError("Accesso negato")
    set_link(chat, "p", NEXT)
    assert store._path.read_text() == before


def test_problems_are_shown(chat, sheets):
    sheets.problems = ["Mancano le schede: Gen"]
    chat.press(f"link:set:p:{NEXT}")
    chat.write(NEW_URL)
    assert "⚠️ Mancano le schede: Gen" in chat.replies[-1]


def test_expense_while_waiting_link(chat, sheets):
    chat.press(f"link:set:p:{NEXT}")
    chat.write("30 spesa diviso")
    assert len(sheets.saved) == 1


def test_unauthorized(chat, store):
    before = store._path.read_text()
    chat.write("/foglio", username="estraneo")
    set_link(chat, "s", NEXT, username="estraneo")
    assert store._path.read_text() == before
    assert all("Non sei autorizzato" in r for r in chat.replies[:2])


def test_manual_edits(store):
    def write(text, mtime):
        store._path.write_text(text)
        os.utime(store._path, (mtime, mtime))

    write(json.dumps({"USER_LIST": [{"USERNAME": "eva", "GSHEET_URL": {"2026": "x"}}]}), 1)
    assert store.get_link("eva", user_store.PERSONAL, 2026) == "x"
    assert not store.is_authorized("mario")
    assert store.get_sharing_users("eva") == []
    for mtime, (text, reason) in enumerate([
        ('{"USER_LIST": [\n,]}', "riga 2"), ("{}", "USER_LIST"),
        ('{"USER_LIST": [{"USERNAME": "eva", "GSHEET_URL": "x"}]}', "anno"),
    ], start=2):
        write(text, mtime)
        for _ in range(2):
            with pytest.raises(UserError, match=reason):
                store.is_authorized("eva")

import json
from datetime import date, datetime

import pytest
from conftest import YEAR

from reminder import Reminder, last_due

YEAR = int(YEAR)


def december(day, hour=10):
    return datetime(YEAR, 12, day, hour)


@pytest.fixture
def reminder(chat, store, chats, tmp_path):
    for username, chat_id in (("mario", 1), ("anna", 22)):
        chats.remember(username, chat_id)
    return Reminder(chat.bot, store, chats, tmp_path / "reminder.json")


def set_links(store, username, **links):
    data = json.loads(store._path.read_text())
    user = next(u for u in data["USER_LIST"] if u["USERNAME"] == username)
    for field in links:
        user[field][str(YEAR + 1)] = links[field]
    store._path.write_text(json.dumps(data))
    store._mtime = None


@pytest.mark.parametrize("today, due", [
    (date(2026, 11, 30), None), (date(2027, 1, 1), None),
    (date(2026, 12, 1), date(2026, 12, 1)), (date(2026, 12, 19), date(2026, 12, 10)),
    (date(2026, 12, 31), date(2026, 12, 31)),
])
def test_last_due(today, due):
    assert last_due(today) == due


def test_tells_each_user_what_is_missing(reminder, chat, store):
    set_links(store, "anna", SHARED_URL="x")
    reminder.check(december(1))
    assert "personale e condiviso" in chat.sent_to(1)[0]
    assert "foglio: personale." in chat.sent_to(22)[0]
    assert str(YEAR + 1) in chat.sent_to(1)[0]


def test_nothing_if_all_set(reminder, chat, store):
    for username in ("mario", "anna", "luca"):
        set_links(store, username, SHARED_URL="x", GSHEET_URL="x")
    reminder.check(december(31))
    assert chat.replies == []


def test_once_per_due_day_even_after_restart(reminder, chat, store, chats):
    sent = []
    for moment in (december(1, 9), december(1), december(1, 11), december(9), december(12), december(13)):
        Reminder(chat.bot, store, chats, reminder._state_file).check(moment)
        sent.append(len(chat.sent_to(1)))
    # Il 10 il bot era spento: recupera il 12.
    assert sent == [0, 1, 1, 1, 2, 2]


def test_quiet_outside_december_and_at_night(reminder, chat):
    reminder.check(datetime(YEAR, 11, 30, 12))
    reminder.check(december(1, 23))
    assert chat.replies == []

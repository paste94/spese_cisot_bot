import json

import pytest

from chat_registry import ChatRegistry

NOTICE = "👥 mario ha aggiunto una spesa condivisa:\nspesa - 30.0€"


@pytest.fixture
def known(chats):
    for username, chat_id in (("mario", 1), ("anna", 22), ("luca", 33)):
        chats.remember(username, chat_id)
    return chats


def test_shared_expense_notifies_only_same_sheet(known, chat):
    chat.write("30 spesa diviso")
    assert chat.sent_to(22) == [NOTICE]
    assert chat.sent_to(33) == []
    assert chat.expense_replies == ["✅ Spesa aggiunta: spesa - 30.0€ CONDIVISO", NOTICE]


def test_works_in_the_other_direction(known, chat):
    known.remember("mario", 11)
    chat.write("30 spesa diviso", username="anna")
    assert chat.sent_to(11) == [NOTICE.replace("mario", "anna")]


@pytest.mark.parametrize("answer, notices", [("split:yes", 1), ("split:no", 0)])
def test_notice_follows_the_answer(known, chat, answer, notices):
    chat.write("30 spesa")
    assert chat.sent_to(22) == []
    # Il messaggio finto con la domanda è l'ultimo ID assegnato.
    chat.press(answer, message_id=chat._id)
    assert len(chat.sent_to(22)) == notices


def test_no_notice_if_not_saved(known, chat, sheets):
    sheets.error = TimeoutError()
    chat.write("30 spesa diviso")
    assert chat.sent_to(22) == []


def test_unknown_chat_does_not_affect_expense(chat, sheets):
    chat.write("30 spesa diviso")
    assert len(sheets.saved) == 1
    assert len(chat.expense_replies) == 1


def test_failed_notice_does_not_affect_expense(known, chat, sheets, monkeypatch):
    send = chat.bot.send_message

    def send_message(chat_id, *args, **kwargs):
        if chat_id == 22:
            raise ConnectionError("bot bloccato")
        return send(chat_id, *args, **kwargs)

    monkeypatch.setattr(chat.bot, "send_message", send_message)
    chat.write("30 spesa diviso")
    assert len(sheets.saved) == 1
    assert chat.expense_replies == ["✅ Spesa aggiunta: spesa - 30.0€ CONDIVISO"]


def test_any_message_registers_authorized_users_only(chat, chats):
    chat.write("/start", username="anna")
    chat.write("/start", username="estraneo")
    chat.write("/start", username=None)
    assert ChatRegistry(chats._path)._chats == {"anna": 1}


def test_group_chat_is_not_registered(chat, chats):
    original = chat._message

    def group_message(text, sender):
        return {**original(text, sender), "chat": {"id": -5, "type": "group", "title": "x"}}

    chat._message = group_message
    chat.write("/start")
    assert chats.get("mario") is None


@pytest.mark.parametrize("content", ["{rotto", "3"])
def test_corrupt_registry_restarts_empty(tmp_path, content):
    path = tmp_path / "chats.json"
    path.write_text(content)
    registry = ChatRegistry(path)
    registry.remember("mario", 1)
    assert json.loads(path.read_text()) == {"mario": 1}

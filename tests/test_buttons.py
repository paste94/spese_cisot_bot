import threading

from conftest import PERSONAL
from test_categories import CATEGORIES
from test_reports import chart


def ask_category(chat, sheets, suggester):
    sheets.categories = CATEGORIES
    suggester.answer = ("Piacere", "P - Cibo")
    chat.write("30 pizza diviso")
    return chat._id


def test_other_buttons_are_off_while_working(chat, sheets, suggester):
    question = ask_category(chat, sheets, suggester)
    tagged = []

    def slow_write(saved, *choice):
        # Mentre salva, l'utente tocca di nuovo, un altro pulsante e quello di attesa.
        before = len(chat.calls)
        for data in ("cat:ok", "cat:skip", "busy"):
            chat.press(data, question)
        during = chat.calls[before:]
        assert [name for name, _ in during] == ["answerCallbackQuery"] * 3
        assert all("lavorando" in p["text"] for _, p in during)
        tagged.append(choice)

    sheets.set_category = slow_write
    chat.press("cat:ok", question)
    assert tagged == [("Piacere", "P - Cibo")]
    waiting, final = chat.keyboards(question)
    assert "busy" in waiting and "cat:" not in waiting
    assert final is None
    assert chat.toasts()[0] == "⏳ Un attimo…"


def test_simultaneous_presses_run_once(chat, sheets, suggester):
    question = ask_category(chat, sheets, suggester)
    inside, release, tagged = threading.Event(), threading.Event(), []

    def slow_write(saved, *choice):
        tagged.append(choice)
        inside.set()
        release.wait(5)

    sheets.set_category = slow_write
    first = threading.Thread(target=chat.press, args=("cat:ok", question))
    first.start()
    assert inside.wait(5)
    chat.press("cat:ok", question)
    release.set()
    first.join(5)
    assert len(tagged) == 1


def test_messages_do_not_block_each_other(chat, sheets, suggester):
    first = ask_category(chat, sheets, suggester)
    second = ask_category(chat, sheets, suggester)
    done = []

    def write(saved, *choice):
        done.append(choice)
        if len(done) == 1:
            chat.press("cat:ok", second)

    sheets.set_category = write
    chat.press("cat:ok", first)
    assert len(done) == 2


def test_keyboard_comes_back_after_an_error(chat, sheets, suggester):
    question = ask_category(chat, sheets, suggester)
    sheets.error = TimeoutError()
    chat.press("cat:ok", question)
    waiting, restored = chat.keyboards(question)
    assert "busy" in waiting and "originale" in restored


def test_reusable_keyboard_comes_back(chat, sheets):
    sheets.charts = {PERSONAL: [chart(5)]}
    chat.press("chart:p:5")
    waiting, restored = chat.keyboards()
    assert "Preparo il grafico" in chat.toasts()[0]
    assert "busy" in waiting and "originale" in restored


def test_expired_buttons_are_removed(chat):
    chat.press("cat:ok")
    assert chat.keyboards()[-1] is None


def test_leftover_waiting_button_is_removed(chat):
    chat.press("busy")
    assert "non è più in corso" in chat.toasts()[0]
    assert chat.keyboards() == [None]


def test_unauthorized_press_changes_nothing(chat, sheets, suggester):
    question = ask_category(chat, sheets, suggester)
    chat.press("cat:ok", question, username="estraneo")
    assert chat.keyboards(question) == []


def test_split_answer_shows_progress(chat, sheets):
    chat.write("10 pizza")
    question = chat._id
    chat.press("split:yes", question)
    edits = [p["text"] for name, p in chat.calls if name == "editMessageText"]
    assert "✅ Sì\n⏳ Salvo" in edits[0]
    assert edits[1].endswith("→ ✅ Sì")

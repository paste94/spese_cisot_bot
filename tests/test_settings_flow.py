from conftest import OLD, PERSONAL, sheet_url

NEW_URL = sheet_url("nuovo")


def test_menu_lists_sheets(chat):
    chat.write("/settings")
    assert chat.buttons() == ["sheet:current", "sheet:use:old", "sheet:new"]


def test_switch_sheet(chat, store):
    chat.press("sheet:use:old")
    assert store.get_url("mario") == OLD
    assert store.get_old_urls("mario") == [PERSONAL]


def test_add_as_default(chat, store, sheets):
    chat.press("sheet:new")
    chat.write(NEW_URL)
    assert sheets.saved == []
    chat.press("sheet:default:yes")
    assert store.get_url("mario") == NEW_URL
    assert store.get_old_urls("mario") == [OLD, PERSONAL]


def test_add_without_default(chat, store):
    chat.press("sheet:new")
    chat.write(NEW_URL)
    chat.press("sheet:default:no")
    assert store.get_url("mario") == PERSONAL
    assert store.get_old_urls("mario") == [OLD, NEW_URL]


def test_expense_while_waiting_link(chat, sheets):
    chat.press("sheet:new")
    chat.write("30 spesa diviso")
    assert len(sheets.saved) == 1


def test_confirm_without_link(chat, store):
    chat.press("sheet:default:yes")
    assert "scaduta" in chat.replies[-1]
    assert store.get_url("mario") == PERSONAL


def test_unreachable_sheet_does_not_break_menu(chat, sheets):
    def fail(url):
        raise TimeoutError
    sheets.get_title = fail
    chat.write("/settings")
    assert "sheet:use:old" in chat.buttons()


def test_callback_data_fits_telegram_limit():
    assert len("sheet:use:" + "x" * 44) <= 64

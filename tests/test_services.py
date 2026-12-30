import json
import logging
import os
from datetime import datetime
from unittest.mock import MagicMock

import gspread
import pytest
from conftest import OLD, PERSONAL

import sheets as sheets_module
from errors import UserError
from expense import Expense
from logging_setup import RedactingFormatter
from sheets import Sheets
from user_store import UserStore


@pytest.fixture
def google(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(gspread, "service_account", lambda **kwargs: client)
    return client


@pytest.mark.parametrize("split, column", [(True, "E"), (False, "C")])
@pytest.mark.parametrize("values, row", [
    (["Voce", "pane"], 3), (["Voce", "", "totale"], 2), ([], 1),
])
def test_add_expense_cells(google, split, column, values, row):
    worksheet = google.open_by_url.return_value.worksheet.return_value
    worksheet.col_values.return_value = values
    Sheets("cred.json").add_expense(PERSONAL, Expense(5, "latte", split))
    today = datetime.now()
    google.open_by_url.return_value.worksheet.assert_called_with(
        sheets_module.MONTH_NAMES[today.month])
    assert worksheet.batch_update.call_args.args[0] == [
        {"range": f"A{row}", "values": [["latte"]]},
        {"range": f"B{row}", "values": [[today.day]]},
        {"range": f"{column}{row}", "values": [[5]]},
    ]
    google.http_client.session.close.assert_called_once()


def test_sheet_errors_are_readable(google, tmp_path):
    credentials = tmp_path / "cred.json"
    credentials.write_text(json.dumps({"client_email": "bot@example.com"}))
    service = Sheets(credentials)
    google.open_by_url.side_effect = PermissionError
    with pytest.raises(UserError, match="bot@example.com"):
        service.get_title(PERSONAL)
    with pytest.raises(UserError, match="non valido"):
        service.get_title("https://example.com")
    google.open_by_url.side_effect = None
    google.open_by_url.return_value.worksheet.side_effect = gspread.WorksheetNotFound
    with pytest.raises(UserError, match="manca la scheda"):
        service.add_expense(PERSONAL, Expense(5, "latte"))


def test_title_is_cached(google):
    service = Sheets("cred.json")
    service.get_title(PERSONAL)
    service.get_title(PERSONAL)
    assert google.open_by_url.call_count == 1


def test_store_persists_and_reloads(store):
    store.switch_to("mario", OLD)
    path = store._path
    assert UserStore(path).get_url("mario") == OLD
    data = json.loads(path.read_text())
    data["USER_LIST"][0]["GSHEET_URL"] = PERSONAL
    del data["USER_LIST"][0]["SHARED_URL"]
    path.write_text(json.dumps(data))
    os.utime(path, (1, 1))
    assert store.get_url("mario") == PERSONAL
    with pytest.raises(UserError, match="SHARED_URL"):
        store.get_shared_url("mario")


def test_token_is_redacted_in_traceback():
    try:
        raise ValueError("url /botSEGRETO/getUpdates")
    except ValueError as e:
        info = (type(e), e, e.__traceback__)
    record = logging.LogRecord("x", logging.ERROR, "f", 1, "SEGRETO", None, info)
    text = RedactingFormatter("SEGRETO").format(record)
    assert "SEGRETO" not in text and "<TOKEN>" in text

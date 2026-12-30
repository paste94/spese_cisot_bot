import json
import logging
from datetime import datetime
from unittest.mock import MagicMock

import gspread
import pytest
from conftest import PERSONAL

from errors import UserError
from expense import Expense
from logging_setup import RedactingFormatter
from sheets import Sheets

NOW = datetime(2026, 3, 9)


@pytest.fixture
def google(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(gspread, "service_account", lambda **kwargs: client)
    return client


TITLE = ["Spese", "", "", "", "", "Totale", "", "Guadagni"]
PERSONAL_HEADER = ["Nome", "Data", " Speso", "Categoria", "Speso reale", "€ 1", "", "Nome", "Data", "Ammontare"]
SHARED_HEADER = ["Nome", "Data", "Categoria", "Sotto Categoria", " Speso", "€ 1", "", "Nome", "Data"]
INCOME_FIRST = ["Nome", "Data", "Ammontare", "", "SPESO", "nome ", "Data"]


@pytest.mark.parametrize("rows, cells", [
    ([TITLE, PERSONAL_HEADER], ("A3", "B3", "C3")),
    ([TITLE, SHARED_HEADER, ["pane", "1", "", "", "2"]], ("A4", "B4", "E4")),
    ([TITLE, INCOME_FIRST, ["stipendio", "1", "9", "", "", "", ""]], ("F3", "G3", "E3")),
    # Riga libera in mezzo; quella con il solo prezzo non va sovrascritta.
    ([TITLE, PERSONAL_HEADER, ["", "", "7"], ["", "", "", "x"], ["a", "1", "2"]], ("A4", "B4", "C4")),
    ([[], [], PERSONAL_HEADER], ("A4", "B4", "C4")),
])
def test_add_expense_follows_headers(google, rows, cells):
    worksheet = google.open_by_url.return_value.worksheet.return_value
    worksheet.get_all_values.return_value = rows
    Sheets("cred.json").add_expense(PERSONAL, Expense(5, "latte"), NOW)
    google.open_by_url.return_value.worksheet.assert_called_with("Mar")
    assert worksheet.batch_update.call_args.args[0] == [
        {"range": cell, "values": [[value]]}
        for cell, value in zip(cells, ("latte", 9, 5))
    ]
    google.http_client.session.close.assert_called_once()


@pytest.mark.parametrize("rows", [
    [], [TITLE, ["Nome", "Data", "Ammontare"]], [["Nome", "Data", "", "Speso"]],
])
def test_missing_headers_write_nothing(google, rows):
    worksheet = google.open_by_url.return_value.worksheet.return_value
    worksheet.get_all_values.return_value = rows
    with pytest.raises(UserError, match="non trovo le colonne"):
        Sheets("cred.json").add_expense(PERSONAL, Expense(5, "latte"), NOW)
    worksheet.batch_update.assert_not_called()


def test_sheet_errors_are_readable(google, tmp_path):
    credentials = tmp_path / "cred.json"
    credentials.write_text(json.dumps({"client_email": "bot@example.com"}))
    service = Sheets(credentials)
    google.open_by_url.side_effect = PermissionError
    with pytest.raises(UserError, match="bot@example.com"):
        service.add_expense(PERSONAL, Expense(5, "latte"), NOW)
    google.open_by_url.side_effect = gspread.NoValidUrlKeyFound
    with pytest.raises(UserError, match="non valido"):
        service.add_expense("https://example.com", Expense(5, "latte"), NOW)
    google.open_by_url.side_effect = None
    google.open_by_url.return_value.worksheet.side_effect = gspread.WorksheetNotFound
    with pytest.raises(UserError, match="manca la scheda"):
        service.add_expense(PERSONAL, Expense(5, "latte"), NOW)


def api_error(code):
    response = MagicMock()
    response.json.return_value = {"error": {"code": code, "message": "x", "status": "x"}}
    return gspread.exceptions.APIError(response)


def test_check_new_sheet(google):
    spreadsheet = google.open_by_url.return_value
    spreadsheet.title = "Spese 2027"
    tabs = []
    for name in ("Gen", "Feb"):
        tab = MagicMock()
        tab.title = name
        tabs.append(tab)
    spreadsheet.worksheets.return_value = tabs
    spreadsheet.values_batch_get.return_value = {
        "valueRanges": [{"values": [TITLE, PERSONAL_HEADER]}, {}]}
    title, problems = Sheets("cred.json").check(PERSONAL)
    assert title == "Spese 2027"
    assert problems[0].startswith("Mancano le schede: Mar, Apr")
    assert problems[1].endswith("in: Feb")
    spreadsheet.update_title.assert_called_once_with("Spese 2027")


def test_read_only_sheet_is_explained(google, tmp_path):
    credentials = tmp_path / "cred.json"
    credentials.write_text(json.dumps({"client_email": "bot@example.com"}))
    google.open_by_url.return_value.update_title.side_effect = api_error(403)
    with pytest.raises(UserError, match="sola lettura.*bot@example.com"):
        Sheets(credentials).check(PERSONAL)
    google.open_by_url.return_value.update_title.side_effect = api_error(500)
    with pytest.raises(gspread.exceptions.APIError):
        Sheets(credentials).check(PERSONAL)


def test_token_is_redacted_in_traceback():
    try:
        raise ValueError("url /botSEGRETO/getUpdates")
    except ValueError as e:
        info = (type(e), e, e.__traceback__)
    record = logging.LogRecord("x", logging.ERROR, "f", 1, "SEGRETO", None, info)
    text = RedactingFormatter("SEGRETO").format(record)
    assert "SEGRETO" not in text and "<TOKEN>" in text

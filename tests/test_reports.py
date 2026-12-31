from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import gspread
import pytest
from conftest import PERSONAL, SHARED, YEAR

import charts
from charts import Chart, export_params, parse_charts
from config import MONTH_NAMES
from errors import UserError
from handlers.reports import format_categories, format_euro
from sheets import Sheets, sum_by_category

PERSONAL_ROWS = [
    ["Spese"],
    ["Nome", "Data", " Speso", "Categoria", "Diviso", " Speso reale (già diviso)", 99.5, "", "Nome", "Data"],
    ["cena", 1, 30, "Piacere", True, 15, "", "", "stipendio", 2],
    ["cinema", 2, 10, "Piacere", False, 10],
    ["bus", 3, 2.5, "", False, 2.5],
    ["", "", "", "", False, 0],
    ["nota", 4, "boh", "Piacere", False, "#VALUE!"],
]
SHARED_ROWS = [["Nome", "Data", "Categoria", " Speso", 5], ["pane", 1, "Obbligate", 5], ["x", 1, "", 1], ["y"]]


def chart(id=5, title="📊 Totale"):
    return Chart(id, title, 77, "B2:C4", (150, 60), (10, 5, 120, 40))


@pytest.mark.parametrize("rows, expected", [
    (PERSONAL_ROWS, {"Piacere": 25, "Senza categoria": 2.5}),
    (SHARED_ROWS, {"Obbligate": 5, "Senza categoria": 1}),
    ([["Nome", "Data", "Speso"]], {}),
])
def test_sum_by_category(rows, expected):
    assert sum_by_category(rows) == expected


def test_formatting():
    assert format_euro(1234567.5) == "1.234.567,50 €"
    assert format_categories({"A": 25, "B": 75}) == "Totale: 100,00 €\n• B: 75,00 € (75%)\n• A: 25,00 € (25%)"
    assert format_categories({}) == "Totale: 0,00 €"


def test_month_command(chat, sheets):
    sheets.totals = {PERSONAL: {"A": 1000, "B": 0.5}, SHARED: {"A": 7}}
    chat.write("/mese")
    assert chat.replies == [
        f"💰 Spese del mese - {MONTH_NAMES[date.today().month]} {YEAR}\n\n👤 Personale\n1.000,50 €\n\n👥 Condiviso (spese di tutti)\n7,00 €"
    ]
    assert sheets.saved == []


def test_categories_command_survives_one_broken_sheet(chat, sheets):
    sheets.totals = {SHARED: {"Viaggi": 7}}
    chat.write("/categorie")
    assert "👤 Personale\n⚠️ manca la scheda" in chat.replies[0]
    assert "• Viaggi: 7,00 € (100%)" in chat.replies[0]


def test_charts_menu_and_image(chat, sheets):
    sheets.charts = {PERSONAL: [chart(5)], SHARED: [chart(9, "🥧 Quote")]}
    chat.write("/grafici")
    buttons = [p["reply_markup"] for n, p in chat.calls if n == "sendMessage"]
    assert "chart:p:5" in buttons[0] and "chart:s:9" in buttons[1]
    chat.press("chart:s:9")
    params = next(p for name, p in chat.calls if name == "sendPhoto")
    assert params["caption"].startswith("🥧 Quote")


@pytest.mark.parametrize("command", ["/mese", "/categorie", "/grafici"])
def test_reports_need_authorization(chat, command):
    chat.write(command, username="estraneo")
    chat.press("chart:p:5", username="estraneo")
    assert len(chat.replies) == 2
    assert all("Non sei autorizzato" in r for r in chat.replies)


METADATA = {"sheets": [{
    "properties": {"sheetId": 77},
    "data": [{
        "rowMetadata": [{"pixelSize": 20}] * 2 + [{"pixelSize": 20, "hiddenByUser": True}] + [{"pixelSize": 20}] * 30,
        "columnMetadata": [{"pixelSize": 50}] * 20,
    }],
    "charts": [
        {"chartId": 2, "spec": {"pieChart": {}}, "position": {"overlayPosition": {
            "anchorCell": {"rowIndex": 10}}}},
        {"chartId": 1, "spec": {"title": "Totale"}, "position": {"overlayPosition": {
            "anchorCell": {"rowIndex": 1, "columnIndex": 1}, "offsetXPixels": 10, "offsetYPixels": 5,
            "widthPixels": 120, "heightPixels": 40}}},
        {"chartId": 3, "spec": {}, "position": {"sheetId": 4}},
    ],
}]}


def test_chart_geometry():
    first, second = parse_charts(METADATA)
    # La riga 3 è nascosta, quindi ne serve una in più.
    assert first == Chart(1, "📊 Totale", 77, "B2:D5", (150, 60), (10, 5, 120, 40))
    assert (second.id, second.title, second.box) == (2, "🥧 Senza titolo", (0, 0, 600, 371))
    assert export_params(first)["range"] == "B2:D5"


@pytest.fixture
def google(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(gspread, "service_account", lambda **kwargs: client)
    client.open_by_url.return_value.fetch_sheet_metadata.return_value = METADATA
    return client.open_by_url.return_value


def test_chart_image_is_cropped(google, monkeypatch):
    google.client.session.get.return_value = SimpleNamespace(
        status_code=200, content=b"%PDF", raise_for_status=lambda: None)
    runs = []

    def run(command, **kwargs):
        runs.append((command, kwargs["input"]))
        return SimpleNamespace(stdout=b"PNG")

    monkeypatch.setattr(charts.subprocess, "run", run)
    assert Sheets("cred.json").chart_image(PERSONAL, 1) == ("📊 Totale", b"PNG")
    command, pdf = runs[0]
    assert pdf == b"%PDF"
    assert command[command.index("-x"):] == ["-x", "16", "-y", "8", "-W", "188", "-H", "62", "-"]


def test_chart_errors_are_readable(google):
    google.client.session.get.return_value = SimpleNamespace(status_code=429)
    with pytest.raises(UserError, match="aspettare"):
        Sheets("cred.json").chart_image(PERSONAL, 1)
    with pytest.raises(UserError, match="non trovato"):
        Sheets("cred.json").chart_image(PERSONAL, 999)

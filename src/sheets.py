"""Accesso a Google Sheets."""

import json
import logging
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import gspread
from gspread.utils import rowcol_to_a1

from charts import CHARTS_TAB, METADATA_FIELDS, export_params, parse_charts, pdf_to_png
from config import MONTH_NAMES, SCOPES
from errors import UserError
from expense import Expense

logger = logging.getLogger(__name__)

# Titoli delle colonne da compilare (maiuscole e spazi attorno non contano).
NAME, DATE, PRICE = HEADERS = ("nome", "data", "speso")
_HEADER_SEARCH_ROWS = 10


CATEGORY = "categoria"
REAL_PRICE = "speso reale"  # nel foglio personale: il prezzo già diviso
NO_CATEGORY = "Senza categoria"


def find_columns(rows: list) -> tuple:
    """Restituisce (riga dei titoli, {titolo: colonna}), contando da 1.

    Il dizionario ha tutti i titoli della tabella delle spese.

    La scheda ha più tabelle affiancate, separate da una colonna vuota, e anche
    i guadagni hanno "Nome" e "Data": i tre titoli vanno cercati nella stessa.
    """
    for row_number, row in enumerate(rows[:_HEADER_SEARCH_ROWS], start=1):
        table = {}
        for column, cell in enumerate([*row, ""], start=1):
            title = str(cell).strip().lower()
            if title:
                table.setdefault(title, column)
            elif all(header in table for header in HEADERS):
                return row_number, table
            else:
                table = {}
    raise UserError("Nella scheda non trovo le colonne 'Nome', 'Data' e 'Speso'.")


def find_free_row(rows: list, header_row: int, columns: dict) -> int:
    """Prima riga sotto i titoli con tutte e tre le celle vuote."""
    for row_number, row in enumerate(rows[header_row:], start=header_row + 1):
        if not any(row[columns[header] - 1:columns[header]] not in ([], [""]) for header in HEADERS):
            return row_number
    return max(len(rows), header_row) + 1


def sum_by_category(rows: list) -> dict:
    """{categoria: totale} da valori non formattati, come li somma il foglio."""
    header_row, columns = find_columns(rows)
    price_column = next(
        (column for title, column in columns.items() if title.startswith(REAL_PRICE)),
        columns[PRICE],
    )
    category_column = columns.get(CATEGORY)

    totals = {}
    for row in rows[header_row:]:
        price = row[price_column - 1] if len(row) >= price_column else ""
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price == 0:
            continue
        category = ""
        if category_column and len(row) >= category_column:
            category = str(row[category_column - 1]).strip()
        category = category or NO_CATEGORY
        totals[category] = totals.get(category, 0) + price
    return totals


class Sheets:
    def __init__(self, credentials_file: Path):
        self._credentials_file = credentials_file
        # Trovare la riga libera e scriverla deve essere un'operazione unica,
        # altrimenti due spese contemporanee finiscono sulla stessa riga.
        self._write_lock = threading.Lock()

    @contextmanager
    def _open(self, url: str):
        """Apre il foglio con una connessione nuova.

        Non riutilizzare il client: sul Raspberry le connessioni rimaste
        inattive a lungo si bloccavano.
        """
        client = gspread.service_account(filename=self._credentials_file, scopes=SCOPES)
        try:
            client.set_timeout((10, 20))  # connessione, risposta
            client.http_client.session.headers.update({"Connection": "close"})
            yield client.open_by_url(url)
        except PermissionError as e:
            raise UserError(
                "Accesso negato al foglio. Condividilo in modifica con "
                f"{self.service_account_email()}"
            ) from e
        except gspread.exceptions.APIError as e:
            if e.code == 403:  # si può leggere ma non modificare
                raise UserError(
                    f"Il foglio è in sola lettura. Condividilo in modifica con {self.service_account_email()}"
                ) from e
            raise
        except gspread.NoValidUrlKeyFound as e:
            raise UserError("Link Google Sheet non valido.") from e
        except gspread.SpreadsheetNotFound as e:
            raise UserError("Foglio Google non trovato.") from e
        finally:
            client.http_client.session.close()

    def service_account_email(self) -> str:
        return json.loads(Path(self._credentials_file).read_text())["client_email"]

    @staticmethod
    def _worksheet(spreadsheet, title: str):
        try:
            return spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound as e:
            raise UserError(f"Nel foglio manca la scheda '{title}'.") from e

    def check(self, url: str) -> tuple:
        """(titolo, problemi) di un foglio che si vuole iniziare a usare."""
        with self._open(url) as spreadsheet:
            title = spreadsheet.title
            # Riscrive lo stesso titolo: l'unico modo di sapere se si può modificare.
            spreadsheet.update_title(title)
            tabs = {worksheet.title for worksheet in spreadsheet.worksheets()}
            months = [month for month in MONTH_NAMES.values() if month in tabs]
            missing = [month for month in MONTH_NAMES.values() if month not in tabs]
            problems = [f"Mancano le schede: {', '.join(missing)}"] if missing else []
            if months:
                ranges = [f"{month}!1:{_HEADER_SEARCH_ROWS}" for month in months]
                wrong = []
                for month, values in zip(months, spreadsheet.values_batch_get(ranges)["valueRanges"]):
                    try:
                        find_columns(values.get("values", []))
                    except UserError:
                        wrong.append(month)
                if wrong:
                    problems.append(f"Mancano 'Nome', 'Data' o 'Speso' in: {', '.join(wrong)}")
            return title, problems

    def month_totals(self, url: str, month: int) -> dict:
        """Spese del mese (1-12), sommate per categoria."""
        with self._open(url) as spreadsheet:
            worksheet = self._worksheet(spreadsheet, MONTH_NAMES[month])
            return sum_by_category(
                worksheet.get_all_values(value_render_option="UNFORMATTED_VALUE")
            )

    def _charts(self, spreadsheet) -> list:
        self._worksheet(spreadsheet, CHARTS_TAB)
        return parse_charts(spreadsheet.fetch_sheet_metadata(
            {"ranges": CHARTS_TAB, "fields": METADATA_FIELDS}
        ))

    def list_charts(self, url: str) -> list:
        with self._open(url) as spreadsheet:
            return self._charts(spreadsheet)

    def chart_image(self, url: str, chart_id: int) -> tuple:
        """(titolo, PNG) del grafico, con i dati di questo momento."""
        with self._open(url) as spreadsheet:
            chart = next((c for c in self._charts(spreadsheet) if c.id == chart_id), None)
            if chart is None:
                raise UserError("Grafico non trovato. Riapri /grafici.")
            response = spreadsheet.client.session.get(
                f"https://docs.google.com/spreadsheets/d/{spreadsheet.id}/export",
                params=export_params(chart), timeout=(10, 30),
            )
        if response.status_code == 429:
            raise UserError("Troppi grafici in poco tempo: Google chiede di aspettare un minuto.")
        response.raise_for_status()
        return chart.title, pdf_to_png(response.content, chart)

    def add_expense(self, url: str, expense: Expense, when: datetime) -> None:
        """Scrive la spesa nella prima riga libera della scheda del mese di `when`."""
        start = time.monotonic()
        with self._write_lock, self._open(url) as spreadsheet:
            month = MONTH_NAMES[when.month]
            worksheet = self._worksheet(spreadsheet, month)

            rows = worksheet.get_all_values()
            header_row, columns = find_columns(rows)
            row = find_free_row(rows, header_row, columns)
            values = {NAME: expense.description, DATE: when.day, PRICE: expense.price}
            worksheet.batch_update([
                {"range": rowcol_to_a1(row, columns[header]), "values": [[value]]}
                for header, value in values.items()
            ])
        logger.info("Spesa scritta in %s riga %d (%.2fs)", month, row, time.monotonic() - start)

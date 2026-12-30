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

from config import MONTH_NAMES, SCOPES
from errors import UserError
from expense import Expense

logger = logging.getLogger(__name__)

# Titoli delle colonne da compilare (maiuscole e spazi attorno non contano).
NAME, DATE, PRICE = HEADERS = ("nome", "data", "speso")
_HEADER_SEARCH_ROWS = 10


def find_columns(rows: list) -> tuple:
    """Restituisce (riga dei titoli, {titolo: colonna}), contando da 1.

    La scheda ha più tabelle affiancate, separate da una colonna vuota, e anche
    i guadagni hanno "Nome" e "Data": i tre titoli vanno cercati nella stessa.
    """
    for row_number, row in enumerate(rows[:_HEADER_SEARCH_ROWS], start=1):
        table = {}
        for column, cell in enumerate([*row, ""], start=1):
            title = cell.strip().lower()
            if title:
                table.setdefault(title, column)
            elif all(header in table for header in HEADERS):
                return row_number, {header: table[header] for header in HEADERS}
            else:
                table = {}
    raise UserError("Nella scheda non trovo le colonne 'Nome', 'Data' e 'Speso'.")


def find_free_row(rows: list, header_row: int, columns: dict) -> int:
    """Prima riga sotto i titoli con tutte e tre le celle vuote."""
    for row_number, row in enumerate(rows[header_row:], start=header_row + 1):
        if not any(row[column - 1:column] not in ([], [""]) for column in columns.values()):
            return row_number
    return max(len(rows), header_row) + 1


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
                f"{self._service_account_email()}"
            ) from e
        except gspread.NoValidUrlKeyFound as e:
            raise UserError("Link Google Sheet non valido in users.json.") from e
        except gspread.SpreadsheetNotFound as e:
            raise UserError("Foglio Google non trovato.") from e
        finally:
            client.http_client.session.close()

    def _service_account_email(self) -> str:
        return json.loads(Path(self._credentials_file).read_text())["client_email"]

    def add_expense(self, url: str, expense: Expense) -> None:
        """Scrive la spesa nella prima riga libera della scheda del mese."""
        start = time.monotonic()
        with self._write_lock, self._open(url) as spreadsheet:
            now = datetime.now()
            month = MONTH_NAMES[now.month]
            try:
                worksheet = spreadsheet.worksheet(month)
            except gspread.WorksheetNotFound as e:
                raise UserError(f"Nel foglio manca la scheda '{month}'.") from e

            rows = worksheet.get_all_values()
            header_row, columns = find_columns(rows)
            row = find_free_row(rows, header_row, columns)
            values = {NAME: expense.description, DATE: now.day, PRICE: expense.price}
            worksheet.batch_update([
                {"range": rowcol_to_a1(row, columns[header]), "values": [[value]]}
                for header, value in values.items()
            ])
        logger.info("Spesa scritta in %s riga %d (%.2fs)", month, row, time.monotonic() - start)

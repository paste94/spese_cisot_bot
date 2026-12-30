"""Accesso a Google Sheets."""

import json
import logging
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import gspread
from gspread.utils import extract_id_from_url

from config import MONTH_NAMES, SCOPES
from errors import UserError
from expense import Expense

logger = logging.getLogger(__name__)

_TITLE_TTL = 300  # secondi

# Colonna del prezzo: foglio condiviso o personale.
SHARED_PRICE_COLUMN = "E"
PERSONAL_PRICE_COLUMN = "C"


def sheet_id(url: str) -> str:
    try:
        return extract_id_from_url(url)
    except gspread.NoValidUrlKeyFound as e:
        raise UserError("Link Google Sheet non valido.") from e


class Sheets:
    def __init__(self, credentials_file: Path):
        self._credentials_file = credentials_file
        self._titles = {}  # url -> (titolo, istante di lettura)
        # Trovare la riga libera e scriverla deve essere un'operazione unica,
        # altrimenti due spese contemporanee finiscono sulla stessa riga.
        self._write_lock = threading.Lock()

    @contextmanager
    def _open(self, url: str):
        """Apre il foglio con una connessione nuova.

        Non riutilizzare il client: sul Raspberry le connessioni rimaste
        inattive a lungo si bloccavano.
        """
        sheet_id(url)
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
        except gspread.SpreadsheetNotFound as e:
            raise UserError("Foglio Google non trovato.") from e
        finally:
            client.http_client.session.close()

    def _service_account_email(self) -> str:
        return json.loads(Path(self._credentials_file).read_text())["client_email"]

    def get_title(self, url: str) -> str:
        title, read_at = self._titles.get(url, (None, 0))
        if title is None or time.monotonic() - read_at > _TITLE_TTL:
            with self._open(url) as spreadsheet:
                title = spreadsheet.title
            self._titles[url] = (title, time.monotonic())
        return title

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

            descriptions = worksheet.col_values(1)
            row = (descriptions + [""]).index("") + 1
            column = SHARED_PRICE_COLUMN if expense.split else PERSONAL_PRICE_COLUMN
            worksheet.batch_update([
                {"range": f"A{row}", "values": [[expense.description]]},
                {"range": f"B{row}", "values": [[now.day]]},
                {"range": f"{column}{row}", "values": [[expense.price]]},
            ])
        logger.info("Spesa scritta in %s riga %d (%.2fs)", month, row, time.monotonic() - start)

"""Promemoria di dicembre per chi non ha i fogli dell'anno dopo."""

import json
import logging
import threading
import time
from datetime import date, datetime
from pathlib import Path

from handlers.common import best_effort, notify_users
from user_store import FIELD_NAMES

logger = logging.getLogger(__name__)

DAYS = (1, 10, 20, 27, 28, 29, 30, 31)  # di dicembre
HOURS = range(10, 21)  # niente messaggi di notte
_CHECK_EVERY = 600  # secondi


def last_due(today: date):
    """Ultimo giorno di promemoria già arrivato, o None se non è dicembre."""
    days = [day for day in DAYS if day <= today.day] if today.month == 12 else []
    return date(today.year, 12, max(days)) if days else None


class Reminder:
    def __init__(self, bot, store, chats, state_file: Path):
        self._bot = bot
        self._store = store
        self._chats = chats
        self._state_file = Path(state_file)  # data dell'ultimo invio

    def _last_sent(self) -> date:
        try:
            return date.fromisoformat(json.loads(self._state_file.read_text())["ultimo_invio"])
        except (OSError, ValueError, KeyError, TypeError):
            return date.min

    def check(self, now: datetime) -> None:
        """Invia il promemoria se è il momento. Se il Pi era spento, recupera."""
        due = last_due(now.date())
        if due is None or now.hour not in HOURS or self._last_sent() >= due:
            return
        year = now.year + 1
        texts = {}
        for username in self._store.get_usernames():
            missing = [
                name for field, name in FIELD_NAMES.items()
                if str(year) not in self._store.get_links(username, field)
            ]
            if missing:
                texts[username] = (
                    f"📅 Il {year} si avvicina e manca ancora il foglio: {' e '.join(missing)}.\n"
                    "Crealo, condividilo in modifica con il bot e impostalo con /foglio.\n"
                    f"Senza, dal 1° gennaio {year} non potrò registrare le spese."
                )
        if not texts:
            return
        # Prima si annota, poi si invia: meglio un avviso perso che uno ogni 10 minuti.
        self._state_file.write_text(json.dumps({"ultimo_invio": now.date().isoformat()}))
        for username, text in texts.items():
            notify_users(self._bot, self._chats, [username], text)
        logger.info("Promemoria fogli %s inviato a %d utenti", year, len(texts))

    def start(self) -> None:
        def loop():
            while True:
                best_effort(self.check, datetime.now())
                time.sleep(_CHECK_EVERY)

        threading.Thread(target=loop, name="promemoria", daemon=True).start()

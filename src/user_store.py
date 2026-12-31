"""Utenti autorizzati e link ai loro fogli, in users/users.json.

Ogni utente ha un link per anno, quindi gli anni passati restano come storico:
    {"USERNAME": "...", "GSHEET_URL": {"2026": "..."}, "SHARED_URL": {"2026": "..."}}
"""

import json
import os
import re
import threading
from datetime import date
from pathlib import Path

from errors import UserError

PERSONAL = "GSHEET_URL"
SHARED = "SHARED_URL"
REPLACED = "SOSTITUITI"  # link cambiati nello stesso anno, es. per correggere un errore

FIELD_NAMES = {PERSONAL: "personale", SHARED: "condiviso"}


def _sheet_key(url: str) -> str:
    """ID del foglio: due link allo stesso foglio possono differire nel resto."""
    match = re.search(r"/d/([\w-]+)", url)
    return match.group(1) if match else url


def _parse(text: str) -> dict:
    try:
        data = json.loads(text)
        for user in data["USER_LIST"]:
            user["USERNAME"]
            for field in FIELD_NAMES:
                if not isinstance(user.get(field, {}), dict):
                    raise UserError(
                        f'users.json non è valido: {field} deve essere {{"anno": "link"}}.'
                    )
    except json.JSONDecodeError as e:
        raise UserError(f"users.json non è valido: errore alla riga {e.lineno}.") from e
    except (KeyError, TypeError) as e:
        raise UserError("users.json non è valido: manca USER_LIST o uno USERNAME.") from e
    return data


class UserStore:
    """Il file si può anche modificare a mano: viene riletto quando cambia."""

    def __init__(self, path: Path):
        self._path = Path(path)
        self._lock = threading.RLock()
        self._mtime = None
        self._data = {}
        self._users()

    def _users(self) -> dict:
        """{username: dati}, sempre aggiornati al contenuto del file."""
        with self._lock:
            mtime = self._path.stat().st_mtime_ns
            if mtime != self._mtime:
                self._data = _parse(self._path.read_text(encoding="utf-8"))
                self._mtime = mtime
            return {user["USERNAME"]: user for user in self._data["USER_LIST"]}

    def is_authorized(self, username) -> bool:
        return username in self._users()

    def get_usernames(self) -> list:
        return list(self._users())

    def get_links(self, username: str, field: str) -> dict:
        """{anno: link} di tutti gli anni."""
        return dict(self._users()[username].get(field, {}))

    def get_link(self, username: str, field: str, year: int) -> str:
        url = self.get_links(username, field).get(str(year))
        if not url:
            raise UserError(
                f"Il foglio {FIELD_NAMES[field]} del {year} non è ancora impostato. Usa /foglio."
            )
        return url

    def get_sharing_users(self, username: str) -> list:
        """Gli altri utenti che oggi usano lo stesso foglio condiviso.

        Se l'anno in corso non è ancora impostato vale l'ultimo disponibile.
        """
        def current(user):
            links = user.get(SHARED, {})
            years = [year for year in links if year <= str(date.today().year)]
            return _sheet_key(links[max(years)]) if years else None

        users = self._users()
        mine = current(users[username])
        return [
            name for name, user in users.items()
            if name != username and mine and current(user) == mine
        ]

    def check_new_link(self, username: str, field: str, url: str) -> None:
        """Rifiuta un foglio già usato, es. quello dell'anno prima."""
        for year, known in self.get_links(username, field).items():
            if _sheet_key(known) == _sheet_key(url):
                raise UserError(f"Questo è già il foglio {FIELD_NAMES[field]} del {year}.")

    def set_link(self, username: str, field: str, year: int, url: str) -> list:
        """Imposta il link di un anno e restituisce gli altri utenti aggiornati.

        Il foglio condiviso cambia per tutti quelli che lo usano.
        """
        with self._lock:
            self.check_new_link(username, field, url)
            others = self.get_sharing_users(username) if field == SHARED else []
            users = self._users()
            for name in (username, *others):
                user = users[name]
                links = user.setdefault(field, {})
                old = links.get(str(year))
                if old and old != url:
                    user.setdefault(REPLACED, []).append(
                        {"CAMPO": field, "ANNO": str(year), "LINK": old,
                         "SOSTITUITO_IL": date.today().isoformat()}
                    )
                links[str(year)] = url
            self._save()
            return others

    def _save(self) -> None:
        # Scrittura atomica: un'interruzione non lascia il file a metà.
        temp = self._path.with_suffix(".json.tmp")
        try:
            temp.write_text(
                json.dumps(self._data, indent=4, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            os.replace(temp, self._path)
        finally:
            self._mtime = None  # rilegge dal file, anche se la scrittura è fallita

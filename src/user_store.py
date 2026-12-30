"""Utenti autorizzati e loro fogli, letti da users/users.json."""

import json
import re
import threading
from pathlib import Path

from errors import UserError


def _sheet_key(url: str) -> str:
    """ID del foglio: due link allo stesso foglio possono differire nel resto."""
    match = re.search(r"/d/([\w-]+)", url)
    return match.group(1) if match else url


class UserStore:
    """Sola lettura: il file si modifica a mano e viene riletto quando cambia."""

    def __init__(self, path: Path):
        self._path = Path(path)
        self._lock = threading.Lock()
        self._mtime = None
        self._users = {}
        self._reload_if_changed()

    def _reload_if_changed(self) -> None:
        with self._lock:
            mtime = self._path.stat().st_mtime_ns
            if mtime == self._mtime:
                return
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                self._users = {user["USERNAME"]: user for user in data["USER_LIST"]}
            except json.JSONDecodeError as e:
                raise UserError(f"users.json non è valido: errore alla riga {e.lineno}.") from e
            except (KeyError, TypeError) as e:
                raise UserError("users.json non è valido: manca USER_LIST o uno USERNAME.") from e
            self._mtime = mtime

    def is_authorized(self, username) -> bool:
        self._reload_if_changed()
        return username in self._users

    def _get_link(self, username: str, field: str) -> str:
        self._reload_if_changed()
        url = self._users.get(username, {}).get(field)
        if not url:
            raise UserError(f"Manca {field} per {username} in users.json.")
        return url

    def get_url(self, username: str) -> str:
        return self._get_link(username, "GSHEET_URL")

    def get_shared_url(self, username: str) -> str:
        return self._get_link(username, "SHARED_URL")

    def get_sharing_users(self, username: str) -> list:
        """Gli altri utenti che usano lo stesso foglio condiviso."""
        shared = _sheet_key(self.get_shared_url(username))
        return [
            name for name, user in self._users.items()
            if name != username and _sheet_key(user.get("SHARED_URL") or "") == shared
        ]

"""Utenti autorizzati e loro fogli, salvati in users/users.json."""

import json
import os
import threading
from pathlib import Path

from errors import UserError


class UserStore:
    """Rilegge il file quando cambia, quindi si può modificare a bot acceso."""

    def __init__(self, path: Path):
        self._path = Path(path)
        self._lock = threading.RLock()
        self._mtime = None
        self._data = {}
        self._reload_if_changed()

    def _reload_if_changed(self) -> None:
        mtime = self._path.stat().st_mtime_ns
        if mtime != self._mtime:
            self._data = json.loads(self._path.read_text(encoding="utf-8"))
            self._mtime = mtime

    def _find(self, username):
        with self._lock:
            self._reload_if_changed()
            for user in self._data["USER_LIST"]:
                if username and user["USERNAME"] == username:
                    return user
        return None

    def _get(self, username: str) -> dict:
        user = self._find(username)
        if user is None:
            raise UserError(f"Utente {username} non configurato.")
        return user

    def _save(self) -> None:
        # Scrittura atomica: un'interruzione non lascia il file a metà.
        temp = self._path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(self._data, indent=4), encoding="utf-8")
        os.replace(temp, self._path)
        self._mtime = self._path.stat().st_mtime_ns

    def is_authorized(self, username) -> bool:
        return self._find(username) is not None

    def get_url(self, username: str) -> str:
        return self._get(username)["GSHEET_URL"]

    def get_shared_url(self, username: str) -> str:
        url = self._get(username).get("SHARED_URL")
        if not url:
            raise UserError("Nessun foglio condiviso configurato (SHARED_URL in users.json).")
        return url

    def get_old_urls(self, username: str) -> list:
        return list(self._get(username)["GSHEET_OLD"])

    def add_url(self, username: str, url: str, make_current: bool) -> None:
        """Aggiunge un foglio personale; se corrente, il precedente va in elenco."""
        with self._lock:
            user = self._get(username)
            if url == user["GSHEET_URL"]:
                return
            if url not in user["GSHEET_OLD"]:
                user["GSHEET_OLD"].append(url)
            if make_current:
                self.switch_to(username, url)
            else:
                self._save()

    def switch_to(self, username: str, url: str) -> None:
        """Scambia il foglio corrente con uno di quelli in elenco."""
        with self._lock:
            user = self._get(username)
            if url not in user["GSHEET_OLD"]:
                raise UserError("Foglio non più in elenco. Riapri /settings.")
            index = user["GSHEET_OLD"].index(url)
            user["GSHEET_OLD"][index], user["GSHEET_URL"] = user["GSHEET_URL"], url
            self._save()

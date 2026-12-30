"""ID delle chat private degli utenti, salvati in users/chats.json.

Telegram non consente di scrivere a uno username: l'ID si conosce solo dopo
che l'utente ha scritto al bot almeno una volta.
"""

import json
import logging
import os
import threading
from pathlib import Path

logger = logging.getLogger(__name__)


class ChatRegistry:
    def __init__(self, path: Path):
        self._path = Path(path)
        self._lock = threading.Lock()
        self._chats = {}  # username -> chat_id
        try:
            self._chats = dict(json.loads(self._path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (ValueError, TypeError):
            # Si ricostruisce da solo: non deve impedire l'avvio.
            logger.exception("%s illeggibile, riparto da vuoto", self._path)

    def remember(self, username: str, chat_id: int) -> None:
        with self._lock:
            if self._chats.get(username) == chat_id:
                return
            self._chats[username] = chat_id
            # Scrittura atomica: un'interruzione non lascia il file a metà.
            temp = self._path.with_suffix(".json.tmp")
            temp.write_text(json.dumps(self._chats, indent=4), encoding="utf-8")
            os.replace(temp, self._path)
            logger.info("Chat di %s registrata per le notifiche", username)

    def get(self, username: str):
        with self._lock:
            return self._chats.get(username)

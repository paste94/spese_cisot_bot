"""Log su file (rotazione giornaliera) e su console (journalctl)."""

import logging
from logging.handlers import TimedRotatingFileHandler

import telebot

from config import LOG_DAYS, LOG_FILE


class RedactingFormatter(logging.Formatter):
    """Nasconde il token ovunque compaia, stacktrace compresi."""

    def __init__(self, secret: str):
        super().__init__(
            "%(asctime)s [%(levelname)s] %(name)s.%(funcName)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        self._secret = secret

    def format(self, record):
        return super().format(record).replace(self._secret, "<TOKEN>")


def setup_logging(token: str) -> None:
    LOG_FILE.parent.mkdir(exist_ok=True)
    formatter = RedactingFormatter(token)
    handlers = [
        TimedRotatingFileHandler(
            LOG_FILE, when="midnight", backupCount=LOG_DAYS, encoding="utf-8"
        ),
        logging.StreamHandler(),
    ]
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for handler in handlers:
        handler.setFormatter(formatter)
        root.addHandler(handler)

    # telebot ha un proprio handler che salterebbe il filtro del token.
    telebot.logger.handlers.clear()
    # A livello DEBUG urllib3 scrive una riga (con il token) a ogni polling.
    logging.getLogger("urllib3").setLevel(logging.WARNING)

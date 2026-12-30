"""Controllo accessi e gestione errori comuni a tutti gli handler."""

import logging
from functools import wraps

from telebot.types import CallbackQuery

from errors import UserError

logger = logging.getLogger(__name__)


def best_effort(func, *args, **kwargs):
    """Esegue una chiamata Telegram accessoria senza interrompere il flusso."""
    try:
        return func(*args, **kwargs)
    except Exception:
        logger.exception("Chiamata Telegram non riuscita: %s", func.__name__)
        return None


def notify_users(bot, chats, usernames, text):
    """Avvisa altri utenti. Un invio fallito non blocca gli altri."""
    for username in usernames:
        chat_id = chats.get(username)
        if chat_id is None:
            logger.warning("Notifica a %s non inviata: non ha ancora scritto al bot", username)
            continue
        best_effort(bot.send_message, chat_id, text)


def guarded(bot, store):
    """Decoratore: blocca chi non è autorizzato e segnala gli errori in chat."""

    def decorator(func):
        @wraps(func)
        def wrapper(update):
            message = update.message if isinstance(update, CallbackQuery) else update
            username = update.from_user.username
            try:
                if not store.is_authorized(username):
                    logger.warning("Utente non autorizzato: %s", username)
                    bot.send_message(message.chat.id, "❌ Non sei autorizzato a inviare messaggi.")
                    return
                func(update)
            except UserError as e:
                logger.info("Richiesta di %s rifiutata: %s", username, e)
                best_effort(bot.send_message, message.chat.id, f"❌ {e}")
            except Exception as e:
                logger.exception("Errore in %s", func.__name__)
                best_effort(
                    bot.send_message, message.chat.id,
                    f"❌ Errore interno ({type(e).__name__}). Riprova tra poco.",
                )
        return wrapper
    return decorator

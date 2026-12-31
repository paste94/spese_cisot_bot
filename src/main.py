"""Punto di ingresso: collega configurazione, servizi e handler."""

import logging
import os
import sys

from dotenv import load_dotenv
from telebot import TeleBot
from telebot.types import BotCommand

from chat_registry import ChatRegistry
from config import (
    CHATS_FILE, CREDENTIALS_FILE, ENV_FILE, REMINDER_FILE,
    SPLIT_TIMEOUT_SECONDS, USERS_FILE,
)
from handlers import categories, commands, expenses, reports, sheet_links
from handlers.buttons import Buttons
from handlers.common import best_effort
from llm_gateway import LLMGateway, LLMSettings
from logging_setup import setup_logging
from reminder import Reminder
from sheets import Sheets
from suggester import Suggester
from user_store import UserStore

logger = logging.getLogger(__name__)


def build_bot(
    token, store, sheets, chats, suggester, timeout=SPLIT_TIMEOUT_SECONDS, **options
) -> TeleBot:
    """Crea il bot. telebot usa il primo handler che corrisponde: l'ordine conta."""
    # Con pochi thread i tocchi ripetuti resterebbero in coda invece di essere ignorati.
    bot = TeleBot(token, **{"num_threads": 4, **options})

    def remember_chats(messages):
        """Riceve ogni messaggio, comandi compresi, prima degli handler."""
        for message in messages:
            user = message.from_user
            if message.chat.type == "private" and store.is_authorized(user.username):
                chats.remember(user.username, message.chat.id)

    bot.set_update_listener(lambda messages: best_effort(remember_chats, messages))

    buttons = Buttons(bot, store)
    commands.register(bot)
    reports.register(bot, buttons, store, sheets)
    sheet_links.register(bot, buttons, store, sheets, chats)
    category_flow = categories.register(bot, buttons, sheets, suggester)
    expenses.register(bot, buttons, store, sheets, chats, category_flow, timeout)

    @bot.callback_query_handler(func=lambda call: True)
    def expired_button(call):
        """Pulsanti inviati da versioni precedenti del bot."""
        bot.answer_callback_query(call.id, "Pulsante scaduto: ripeti l'operazione.")

    return bot


def main():
    load_dotenv(ENV_FILE)
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit(f"TELEGRAM_BOT_TOKEN mancante in {ENV_FILE}")
    llm = LLMSettings.from_env(os.environ)
    setup_logging(token, llm.api_key)
    if llm.api_key:
        logger.info("Modelli AI, in ordine: %s", ", ".join(llm.models))
    else:
        logger.warning("LLM_API_KEY mancante: categorie senza suggerimento")

    store, chats = UserStore(USERS_FILE), ChatRegistry(CHATS_FILE)
    bot = build_bot(
        token, store, Sheets(CREDENTIALS_FILE), chats,
        Suggester(LLMGateway(llm)),
    )
    best_effort(bot.set_my_commands, [
        BotCommand("mese", "💰 Quanto ho speso questo mese"),
        BotCommand("categorie", "🗂 Spese del mese per categoria"),
        BotCommand("grafici", "📊 Grafici del foglio"),
        BotCommand("foglio", "📄 Imposta il foglio di un anno"),
        BotCommand("help", "🆘 Guida rapida"),
        BotCommand("about", "👀 Info sul bot"),
    ])
    Reminder(bot, store, chats, REMINDER_FILE).start()
    logger.info("Bot avviato")
    bot.infinity_polling(
        timeout=20,
        long_polling_timeout=20,
        allowed_updates=["message", "callback_query"],
    )


if __name__ == "__main__":
    main()

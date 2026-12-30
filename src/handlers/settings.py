"""/settings: scelta e aggiunta del foglio personale."""

import logging

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from errors import UserError
from handlers.common import best_effort, guarded
from sheets import sheet_id

logger = logging.getLogger(__name__)

CURRENT = "sheet:current"
NEW = "sheet:new"
USE = "sheet:use:"  # seguito dall'ID del foglio (limite Telegram: 64 byte)
DEFAULT_YES = "sheet:default:yes"
DEFAULT_NO = "sheet:default:no"


class SettingsFlow:
    def __init__(self, bot, store, sheets):
        self._bot = bot
        self._store = store
        self._sheets = sheets
        self._waiting_link = set()  # (chat_id, user_id)
        self._new_links = {}  # (chat_id, user_id) -> url da confermare

    def _label(self, url):
        try:
            return f"📊 {self._sheets.get_title(url)}"
        except Exception:
            # Un foglio irraggiungibile non deve bloccare tutto il menu.
            logger.exception("Titolo del foglio non leggibile")
            return f"⚠️ Non accessibile (…{url[-12:]})"

    def on_command(self, message):
        username = message.from_user.username
        markup = InlineKeyboardMarkup()
        current = self._store.get_url(username)
        markup.add(InlineKeyboardButton(f"{self._label(current)} (CURRENT)", callback_data=CURRENT))
        for url in self._store.get_old_urls(username):
            try:
                data = USE + sheet_id(url)
            except UserError:
                logger.warning("Link non valido nell'elenco di %s", username)
                continue
            markup.add(InlineKeyboardButton(self._label(url), callback_data=data))
        markup.add(InlineKeyboardButton("➕ Aggiungi nuovo sheet", callback_data=NEW))
        self._bot.send_message(message.chat.id, "Seleziona uno sheet", reply_markup=markup)

    def is_expected_link(self, message):
        """Solo i link: una spesa inviata nel frattempo resta una spesa."""
        key = (message.chat.id, message.from_user.id)
        return key in self._waiting_link and "://" in message.text

    def on_link(self, message):
        key = (message.chat.id, message.from_user.id)
        url = message.text.strip()
        title = self._sheets.get_title(url)  # verifica link e permessi
        self._waiting_link.discard(key)
        self._new_links[key] = url
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton("✅ Sì (Default)", callback_data=DEFAULT_YES),
            InlineKeyboardButton("❌ No", callback_data=DEFAULT_NO),
        )
        self._bot.send_message(
            message.chat.id,
            f"📊 Sheet {title} trovato: Vuoi che questo sheet diventi il default?",
            reply_markup=markup,
        )

    def on_button(self, call):
        best_effort(self._bot.answer_callback_query, call.id)
        chat_id = call.message.chat.id
        username = call.from_user.username
        key = (chat_id, call.from_user.id)

        if call.data == NEW:
            self._waiting_link.add(key)
            text = "🔗 Inserisci il link del nuovo Google Sheet da usare:"
        elif call.data == CURRENT:
            text = f"Sheet corrente: {self._label(self._store.get_url(username))}"
        elif call.data in (DEFAULT_YES, DEFAULT_NO):
            url = self._new_links.pop(key, None)
            if url is None:
                raise UserError("Richiesta scaduta. Riapri /settings.")
            make_current = call.data == DEFAULT_YES
            self._store.add_url(username, url, make_current)
            text = f"✅ Impostato nuovo sheet {'come default ' if make_current else ''}correttamente."
        else:
            self._switch(username, call.data.removeprefix(USE))
            text = "✅ Sheet cambiato correttamente."
        self._bot.send_message(chat_id, text)

    def _switch(self, username, wanted_id):
        for url in self._store.get_old_urls(username):
            if f"/{wanted_id}" in url:
                self._store.switch_to(username, url)
                return
        raise UserError("Foglio non più in elenco. Riapri /settings.")


def register(bot, store, sheets):
    flow = SettingsFlow(bot, store, sheets)
    guard = guarded(bot, store)
    bot.register_message_handler(guard(flow.on_command), commands=["settings"])
    bot.register_message_handler(guard(flow.on_link), func=flow.is_expected_link)
    bot.register_callback_query_handler(
        guard(flow.on_button), func=lambda call: call.data.startswith("sheet:")
    )

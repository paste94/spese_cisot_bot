"""/foglio: imposta il foglio personale o condiviso di un anno."""

import logging
from dataclasses import dataclass
from datetime import date

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from errors import UserError
from handlers.common import best_effort, guarded, notify_users
from user_store import FIELD_NAMES, PERSONAL, SHARED

logger = logging.getLogger(__name__)

CHOOSE = "link:set:"  # seguito da "<p|s>:<anno>"
CONFIRM = "link:ok"
CANCEL = "link:no"
FIELDS = {"p": PERSONAL, "s": SHARED}
ICONS = {PERSONAL: "👤", SHARED: "👥"}


@dataclass(frozen=True)
class Request:
    field: str
    year: int
    url: str = ""
    title: str = ""

    def __str__(self):
        return f"{ICONS[self.field]} Foglio {FIELD_NAMES[self.field]} {self.year}"


class SheetLinks:
    def __init__(self, bot, store, sheets, chats):
        self._bot = bot
        self._store = store
        self._sheets = sheets
        self._chats = chats
        self._waiting = {}  # (chat_id, user_id) -> Request in attesa del link
        self._to_confirm = {}  # (chat_id, message_id della domanda) -> Request

    def on_command(self, message):
        username = message.from_user.username
        this_year = date.today().year
        lines, markup = ["📄 I tuoi fogli"], InlineKeyboardMarkup(row_width=2)
        for key, field in FIELDS.items():
            links = self._store.get_links(username, field)
            lines.append(f"\n{ICONS[field]} {FIELD_NAMES[field].capitalize()}")
            lines += [f"{year}: {links[year]}" for year in sorted(links)] or ["nessuno"]
            markup.add(*(
                InlineKeyboardButton(
                    f"{'🔄' if str(year) in links else '➕'} {FIELD_NAMES[field].capitalize()} {year}",
                    callback_data=f"{CHOOSE}{key}:{year}",
                )
                for year in (this_year, this_year + 1)
            ))
        lines.append("\nQuale vuoi impostare?")
        self._bot.send_message(
            message.chat.id, "\n".join(lines), reply_markup=markup, disable_web_page_preview=True
        )

    def on_choice(self, call):
        best_effort(self._bot.answer_callback_query, call.id)
        key, year = call.data.removeprefix(CHOOSE).split(":")
        request = Request(FIELDS[key], int(year))
        self._waiting[(call.message.chat.id, call.from_user.id)] = request
        self._bot.send_message(
            call.message.chat.id,
            f"{request}\n🔗 Incolla il link del foglio Google. "
            "Prima condividilo in modifica con:\n" + self._sheets.service_account_email(),
        )

    def is_expected_link(self, message) -> bool:
        """Solo i link: una spesa inviata nel frattempo resta una spesa."""
        return (message.chat.id, message.from_user.id) in self._waiting and "://" in message.text

    def on_link(self, message):
        # In caso di errore resta in attesa, così si può incollare un altro link.
        key = (message.chat.id, message.from_user.id)
        username, url = message.from_user.username, message.text.strip()
        waiting = self._waiting[key]
        best_effort(self._bot.send_chat_action, message.chat.id, "typing")
        self._store.check_new_link(username, waiting.field, url)
        title, problems = self._sheets.check(url)
        request = Request(waiting.field, waiting.year, url, title)

        lines = [f"Trovato: {title}", f"Lo imposto come {request}?"]
        if str(request.year) in self._store.get_links(username, request.field):
            lines.append("Sostituisce quello attuale, che resta nello storico.")
        elif request.year > date.today().year:
            lines.append(f"Il bot inizierà a usarlo dal 1° gennaio {request.year}.")
        others = self._store.get_sharing_users(username) if request.field == SHARED else []
        if others:
            lines.append(f"Vale anche per: {', '.join(others)}.")
        lines += [f"⚠️ {problem}" for problem in problems]
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton("✅ Conferma", callback_data=CONFIRM),
            InlineKeyboardButton("❌ Annulla", callback_data=CANCEL),
        )
        sent = self._bot.send_message(message.chat.id, "\n".join(lines), reply_markup=markup)
        self._to_confirm[(message.chat.id, sent.message_id)] = request
        self._waiting.pop(key, None)

    def on_answer(self, call):
        best_effort(self._bot.answer_callback_query, call.id)
        chat_id, message_id = call.message.chat.id, call.message.message_id
        request = self._to_confirm.pop((chat_id, message_id), None)
        if request is None:
            raise UserError("Richiesta scaduta. Riapri /foglio.")
        best_effort(
            self._bot.edit_message_reply_markup, chat_id, message_id, reply_markup=None
        )
        if call.data == CANCEL:
            self._bot.send_message(chat_id, "Annullato: non ho cambiato nulla.")
            return

        username = call.from_user.username
        others = self._store.set_link(username, request.field, request.year, request.url)
        logger.info("%s ha impostato: %s", username, request)
        best_effort(self._bot.send_message, chat_id, f"✅ {request} impostato: {request.title}")
        notify_users(
            self._bot, self._chats, others,
            f"{request} impostato da {username}: {request.title}\n{request.url}",
        )


def register(bot, store, sheets, chats):
    flow = SheetLinks(bot, store, sheets, chats)
    guard = guarded(bot, store)
    bot.register_message_handler(guard(flow.on_command), commands=["foglio"])
    bot.register_message_handler(guard(flow.on_link), func=flow.is_expected_link)
    bot.register_callback_query_handler(
        guard(flow.on_choice), func=lambda call: call.data.startswith(CHOOSE)
    )
    bot.register_callback_query_handler(
        guard(flow.on_answer), func=lambda call: call.data in (CONFIRM, CANCEL)
    )

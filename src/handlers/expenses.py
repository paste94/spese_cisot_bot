"""Inserimento delle spese e domanda "divisa?"."""

import logging
import threading
from dataclasses import dataclass, replace
from datetime import datetime

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from errors import UserError
from expense import Expense, parse_expense
from handlers.common import best_effort, guarded, notify_users
from user_store import PERSONAL, SHARED

logger = logging.getLogger(__name__)

QUESTION = "🤔 Vuoi che questa spesa sia divisa?"
SPLIT_YES = "split:yes"
SPLIT_NO = "split:no"


@dataclass
class Pending:
    expense: Expense
    username: str
    timer: threading.Timer


class ExpenseFlow:
    """Tiene le spese in attesa di risposta, ognuna legata alla sua domanda.

    Chi toglie la spesa da `_pending` (pulsante o timeout) è l'unico a salvarla:
    così non si perde e non si scrive due volte. L'attesa è solo in memoria.
    """

    def __init__(self, bot, store, sheets, chats, category_flow, timeout: float):
        self._bot = bot
        self._store = store
        self._sheets = sheets
        self._chats = chats
        self._category_flow = category_flow
        self._timeout = timeout
        self._pending = {}  # (chat_id, message_id della domanda) -> Pending
        self._lock = threading.Lock()

    def on_message(self, message):
        username = message.from_user.username
        logger.info("Messaggio da %s: %s", username, message.text)
        expense = parse_expense(message.text)
        if expense.split:
            self._save(message.chat.id, username, expense)
        else:
            self._ask(message, username, expense)

    def _ask(self, message, username, expense):
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton("✅ Sì", callback_data=SPLIT_YES),
            InlineKeyboardButton("❌ No (Default)", callback_data=SPLIT_NO),
        )
        sent = self._bot.send_message(
            message.chat.id,
            f"{QUESTION}\n{expense.description} - {expense.price}€ ({self._timeout}s timeout)",
            reply_markup=markup,
        )
        key = (message.chat.id, sent.message_id)
        timer = threading.Timer(self._timeout, self._on_timeout, args=[key])
        timer.daemon = True
        with self._lock:
            self._pending[key] = Pending(expense, username, timer)
        timer.start()

    def _take(self, key):
        with self._lock:
            pending = self._pending.pop(key, None)
        if pending:
            pending.timer.cancel()
        return pending

    def on_answer(self, call):
        key = (call.message.chat.id, call.message.message_id)
        pending = self._take(key)
        best_effort(self._bot.answer_callback_query, call.id)
        if pending is None:
            raise UserError(
                "Questa richiesta non è più attiva. Controlla il foglio e, "
                "se la spesa manca, inviala di nuovo."
            )
        split = call.data == SPLIT_YES
        self._finish(key, pending, split, "✅ Sì" if split else "❌ No")

    def _on_timeout(self, key):
        pending = self._take(key)
        if pending:
            self._finish(key, pending, False, "❌ No (Default - timeout)")

    def _finish(self, key, pending, split, answer):
        chat_id, message_id = key
        expense = replace(pending.expense, split=split)
        best_effort(
            self._bot.edit_message_text,
            f"{QUESTION}\n{expense.description} - {expense.price}€ → {answer}",
            chat_id=chat_id, message_id=message_id, reply_markup=None,
        )
        self._save(chat_id, pending.username, expense)

    def _save(self, chat_id, username, expense):
        """Salva e comunica l'esito. Non solleva: gira anche nel thread del timer."""
        saved = None
        try:
            # Una sola lettura dell'ora: a Capodanno foglio e scheda devono concordare.
            now = datetime.now()
            url = self._store.get_link(username, SHARED if expense.split else PERSONAL, now.year)
            saved = self._sheets.add_expense(url, expense, now)
        except UserError as e:
            logger.warning("Spesa di %s non salvata: %s", username, e)
            text = f"❌ Spesa NON salvata: {expense}\n{e}"
        except Exception:
            logger.exception("Errore nel salvataggio della spesa di %s", username)
            # Dopo un timeout Google potrebbe aver scritto comunque.
            text = (
                f"❌ Salvataggio non confermato: {expense}\n"
                "Controlla il foglio prima di inviarla di nuovo."
            )
        else:
            text = f"✅ Spesa aggiunta: {expense}"
        best_effort(self._bot.send_message, chat_id, text)
        if saved and expense.split:
            best_effort(self._notify_others, username, expense)
        if saved:
            best_effort(self._category_flow.propose, chat_id, saved)

    def _notify_others(self, username, expense):
        """Avvisa chi usa lo stesso foglio condiviso."""
        text = (
            f"👥 {username} ha aggiunto una spesa condivisa:\n"
            f"{expense.description} - {expense.price}€"
        )
        notify_users(self._bot, self._chats, self._store.get_sharing_users(username), text)


def register(bot, store, sheets, chats, category_flow, timeout):
    flow = ExpenseFlow(bot, store, sheets, chats, category_flow, timeout)
    guard = guarded(bot, store)
    bot.register_callback_query_handler(
        guard(flow.on_answer), func=lambda call: call.data in (SPLIT_YES, SPLIT_NO)
    )
    # Accetta qualsiasi testo: va registrato dopo tutti gli altri messaggi.
    bot.register_message_handler(guard(flow.on_message), func=lambda message: True)

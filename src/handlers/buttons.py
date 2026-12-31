"""Comportamento comune a tutti i pulsanti.

Telegram non può disattivare un pulsante. Al primo tocco si sostituisce quindi
l'intera tastiera con un solo pulsante di attesa, e finché l'operazione non è
finita gli altri tocchi sullo stesso messaggio vengono ignorati.
"""

import threading
from functools import wraps

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from errors import UserError
from handlers.common import best_effort, guarded

BUSY = "busy"


class ExpiredButton(UserError):
    """Il pulsante non ha più effetto: va tolto invece che riattivato."""


class Buttons:
    def __init__(self, bot, store):
        self._bot = bot
        self._store = store
        self._busy = set()  # (chat_id, message_id) con un'operazione in corso
        self._lock = threading.Lock()
        bot.register_callback_query_handler(
            guarded(bot, store)(self._on_busy_button), func=lambda call: call.data == BUSY
        )

    def register(self, func, matches, waiting="⏳ Un attimo…", reusable=False):
        """Collega `func` ai pulsanti per cui `matches(call.data)` è vero.

        Se `func` riesce deve aggiornare lei il messaggio, altrimenti resterebbe
        il pulsante di attesa. Con `reusable` torna invece la tastiera di prima,
        come succede sempre in caso di errore, per poter riprovare.
        """
        @wraps(func)
        def run(call):
            key = (call.message.chat.id, call.message.message_id)
            with self._lock:
                already_busy = key in self._busy
                self._busy.add(key)
            if already_busy:
                self._answer(call, "⏳ Sto già lavorando, un attimo…")
                return

            keyboard_after = getattr(call.message, "reply_markup", None)
            restore = True
            try:
                self._answer(call, waiting)
                markup = InlineKeyboardMarkup()
                markup.add(InlineKeyboardButton(waiting, callback_data=BUSY))
                self._set_keyboard(key, markup)
                func(call)
                restore = reusable
            except ExpiredButton:
                keyboard_after = None
                raise
            finally:
                if restore:
                    self._set_keyboard(key, keyboard_after)
                with self._lock:
                    self._busy.discard(key)

        self._bot.register_callback_query_handler(
            guarded(self._bot, self._store)(run), func=lambda call: matches(call.data)
        )

    def _on_busy_button(self, call):
        key = (call.message.chat.id, call.message.message_id)
        with self._lock:
            busy = key in self._busy
        if busy:
            self._answer(call, "⏳ Sto ancora lavorando, un attimo…")
        else:  # rimasto da un'operazione interrotta, es. da un riavvio
            self._answer(call, "Questa operazione non è più in corso.")
            self._set_keyboard(key, None)

    def _answer(self, call, text):
        best_effort(self._bot.answer_callback_query, call.id, text)

    def _set_keyboard(self, key, markup):
        best_effort(self._bot.edit_message_reply_markup, *key, reply_markup=markup)

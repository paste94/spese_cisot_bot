"""Categoria e sottocategoria di una spesa appena salvata.

Nel foglio si scrive solo dopo una scelta esplicita dell'utente.
"""

import logging
import threading
from dataclasses import dataclass

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from errors import UserError
from handlers.common import best_effort, guarded
from sheets import SavedExpense

logger = logging.getLogger(__name__)

PREFIX = "cat:"
CONFIRM = "cat:ok"
EDIT = "cat:edit"
SKIP = "cat:skip"
CATEGORY = "cat:c:"  # seguito dalla posizione della categoria
SUBCATEGORY = "cat:s:"  # seguito dalle posizioni "<categoria>:<sottocategoria>"
_MAX_OPEN = 100  # richieste senza risposta tenute in memoria


@dataclass(frozen=True)
class Request:
    saved: SavedExpense
    categories: dict  # {categoria: [sottocategorie]}
    suggestion: tuple  # (categoria, sottocategoria) oppure None

    @property
    def title(self):
        return f"🏷 {self.saved.expense.description} - {self.saved.expense.price}€"


def _label(choice):
    return " › ".join(part.strip() for part in choice)


class CategoryFlow:
    def __init__(self, bot, sheets, suggester):
        self._bot = bot
        self._sheets = sheets
        self._suggester = suggester
        self._open = {}  # (chat_id, message_id) -> Request
        self._lock = threading.Lock()

    def propose(self, chat_id, saved: SavedExpense):
        """Chiede la categoria. La spesa è già salvata: un errore qui non la tocca."""
        try:
            categories = self._sheets.get_categories(saved.url)
            if not categories:
                raise UserError("Nella scheda 'Spese' non ci sono categorie.")
        except Exception as e:
            logger.warning("Categorie non lette: %s", e, exc_info=not isinstance(e, UserError))
            reason = e if isinstance(e, UserError) else "Problema di connessione con Google Sheets."
            self._bot.send_message(
                chat_id, f"ℹ️ Non posso proporre una categoria. {reason}\nPuoi impostarla nel foglio."
            )
            return
        suggestion = self._suggester.suggest(saved.expense.description, categories)
        request = Request(saved, categories, suggestion.choice)
        if suggestion.choice:
            text, markup = self._suggestion_view(request)
        else:
            text, markup = self._category_view(request)
            text = f"ℹ️ Nessun suggerimento: {suggestion.reason}.\n\n{text}"
        sent = self._bot.send_message(chat_id, text, reply_markup=markup)
        with self._lock:
            self._open[(chat_id, sent.message_id)] = request
            while len(self._open) > _MAX_OPEN:
                del self._open[next(iter(self._open))]

    # --- Schermate ---

    def _suggestion_view(self, request):
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton("✅ Conferma", callback_data=CONFIRM),
            InlineKeyboardButton("✏️ Cambia", callback_data=EDIT),
            InlineKeyboardButton("❌ Lascia vuota", callback_data=SKIP),
        )
        return f"{request.title}\nSuggerimento: {_label(request.suggestion)}", markup

    def _category_view(self, request):
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(*(
            InlineKeyboardButton(category.strip(), callback_data=f"{CATEGORY}{i}")
            for i, category in enumerate(request.categories)
        ))
        markup.add(InlineKeyboardButton("❌ Lascia vuota", callback_data=SKIP))
        return f"{request.title}\nScegli la categoria:", markup

    def _subcategory_view(self, request, index):
        category = list(request.categories)[index]
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(*(
            InlineKeyboardButton(sub.strip(), callback_data=f"{SUBCATEGORY}{index}:{i}")
            for i, sub in enumerate(request.categories[category])
        ))
        markup.add(InlineKeyboardButton("⬅️ Indietro", callback_data=EDIT))
        return f"{request.title}\n{category.strip()} › scegli la sottocategoria:", markup

    # --- Pulsanti ---

    def on_button(self, call):
        best_effort(self._bot.answer_callback_query, call.id)
        key = (call.message.chat.id, call.message.message_id)
        with self._lock:
            request = self._open.get(key)
        if request is None:
            raise UserError("Questa scelta non è più attiva. Imposta la categoria nel foglio.")

        if call.data == EDIT:
            self._show(key, *self._category_view(request))
        elif call.data.startswith(CATEGORY):
            index = int(call.data.removeprefix(CATEGORY))
            self._show(key, *self._subcategory_view(request, index))
        elif call.data == SKIP:
            self._close(key, f"{request.title}\nSenza categoria")
        elif call.data == CONFIRM:
            self._save(key, request, request.suggestion)
        else:
            index, sub_index = map(int, call.data.removeprefix(SUBCATEGORY).split(":"))
            category = list(request.categories)[index]
            self._save(key, request, (category, request.categories[category][sub_index]))

    def _save(self, key, request, choice):
        # Se fallisce i pulsanti restano attivi e si può riprovare.
        self._sheets.set_category(request.saved, *choice)
        self._close(key, f"{request.title}\n✅ {_label(choice)}")

    def _close(self, key, text):
        with self._lock:
            self._open.pop(key, None)
        best_effort(self._show, key, text, None)

    def _show(self, key, text, markup):
        chat_id, message_id = key
        self._bot.edit_message_text(
            text, chat_id=chat_id, message_id=message_id, reply_markup=markup
        )


def register(bot, store, sheets, suggester) -> CategoryFlow:
    flow = CategoryFlow(bot, sheets, suggester)
    bot.register_callback_query_handler(
        guarded(bot, store)(flow.on_button), func=lambda call: call.data.startswith(PREFIX)
    )
    return flow

"""Riepiloghi del mese e grafici. Leggono i fogli, non li modificano."""

from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup

from errors import UserError
from handlers.common import best_effort, guarded

CHART = "chart:"  # seguito da "<foglio>:<id del grafico>"


def format_euro(amount: float) -> str:
    """1234.5 -> "1.234,50 €"."""
    return f"{amount:,.2f} €".translate(str.maketrans(",.", ".,"))


def format_total(totals: dict) -> str:
    return format_euro(sum(totals.values()))


def format_categories(totals: dict) -> str:
    total = sum(totals.values())
    lines = [f"Totale: {format_euro(total)}"]
    for category, amount in sorted(totals.items(), key=lambda item: -item[1]):
        percent = f" ({amount / total:.0%})" if total > 0 else ""
        lines.append(f"• {category}: {format_euro(amount)}{percent}")
    return "\n".join(lines)


class Reports:
    def __init__(self, bot, store, sheets):
        self._bot = bot
        self._sheets = sheets
        # chiave breve per i pulsanti -> (etichetta, link del foglio dell'utente)
        self._sources = {
            "p": ("👤 Personale", store.get_url),
            "s": ("👥 Condiviso (spese di tutti)", store.get_shared_url),
        }

    def _month_report(self, message, title, format_totals):
        best_effort(self._bot.send_chat_action, message.chat.id, "typing")
        parts = [f"{title} - {self._sheets.current_month()}"]
        for label, get_url in self._sources.values():
            try:
                text = format_totals(self._sheets.month_totals(get_url(message.from_user.username)))
            except UserError as e:
                text = f"⚠️ {e}"  # un foglio con problemi non nasconde l'altro
            parts.append(f"{label}\n{text}")
        self._bot.send_message(message.chat.id, "\n\n".join(parts))

    def on_month(self, message):
        self._month_report(message, "💰 Spese del mese", format_total)

    def on_categories(self, message):
        self._month_report(message, "🗂 Spese per categoria", format_categories)

    def on_charts(self, message):
        best_effort(self._bot.send_chat_action, message.chat.id, "typing")
        for key, (label, get_url) in self._sources.items():
            markup = InlineKeyboardMarkup()
            try:
                charts = self._sheets.list_charts(get_url(message.from_user.username))
                text = f"{label}\n" + ("Quale grafico vuoi?" if charts else "Nessun grafico.")
            except UserError as e:
                charts, text = [], f"{label}\n⚠️ {e}"
            for chart in charts:
                markup.add(InlineKeyboardButton(chart.title, callback_data=f"{CHART}{key}:{chart.id}"))
            self._bot.send_message(message.chat.id, text, reply_markup=markup if charts else None)

    def on_chart_button(self, call):
        best_effort(self._bot.answer_callback_query, call.id, "Preparo il grafico…")
        chat_id = call.message.chat.id
        best_effort(self._bot.send_chat_action, chat_id, "upload_photo")
        key, chart_id = call.data.removeprefix(CHART).split(":")
        label, get_url = self._sources[key]
        title, image = self._sheets.chart_image(get_url(call.from_user.username), int(chart_id))
        self._bot.send_photo(chat_id, image, caption=f"{title}\n{label}")


def register(bot, store, sheets):
    reports = Reports(bot, store, sheets)
    guard = guarded(bot, store)
    bot.register_message_handler(guard(reports.on_month), commands=["mese"])
    bot.register_message_handler(guard(reports.on_categories), commands=["categorie"])
    bot.register_message_handler(guard(reports.on_charts), commands=["grafici"])
    bot.register_callback_query_handler(
        guard(reports.on_chart_button), func=lambda call: call.data.startswith(CHART)
    )

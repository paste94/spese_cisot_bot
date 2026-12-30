"""Comandi informativi, aperti a tutti."""


def register(bot):
    @bot.message_handler(commands=["help", "start"])
    def help_command(message):
        bot.send_message(
            message.chat.id,
            "ℹ️ Per aggiungere una spesa, invia un messaggio nel formato:\n\n"
            "<prezzo> <descrizione> [diviso]\n\n"
            "Esempi:\n12,50 pizza\n30 spesa diviso\n\n"
            "/mese - quanto hai speso questo mese\n"
            "/categorie - spese del mese per categoria\n"
            "/grafici - grafici del foglio\n"
            "/foglio - imposta il foglio di un anno",
        )

    @bot.message_handler(commands=["about"])
    def about_command(message):
        bot.send_message(
            message.chat.id,
            "🤖 Bot Cisottiano per la gestione delle spese in famiglia. "
            "Se non sei un Cisot non dovresti stare qui.",
        )

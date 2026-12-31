"""Costanti e percorsi. I percorsi non dipendono dalla cartella di avvio."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
CREDENTIALS_FILE = ROOT / "g-sheet-credentials.json"
USERS_FILE = ROOT / "users" / "users.json"
CHATS_FILE = ROOT / "users" / "chats.json"
REMINDER_FILE = ROOT / "users" / "reminder.json"
LOG_FILE = ROOT / "log" / "bot.log"
LOG_DAYS = 7

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

# Modello usato per suggerire la categoria (piano gratuito di Gemini).
GEMINI_MODEL = "gemini-3.5-flash-lite"

# Secondi di attesa per la risposta a "divisa?" prima di salvare come personale.
SPLIT_TIMEOUT_SECONDS = 30

# Una di queste parole in fondo al messaggio segna la spesa come divisa.
SPLIT_WORDS = {
    "diviso", "divisa", "div", "condiviso", "condivisa",
    "splittato", "splittata", "split",
}

# Nomi delle schede mensili nel foglio Google.
MONTH_NAMES = {
    1: "Gen", 2: "Feb", 3: "Mar", 4: "Apr", 5: "Mag", 6: "Giu",
    7: "Lug", 8: "Ago", 9: "Set", 10: "Ott", 11: "Nov", 12: "Dic",
}

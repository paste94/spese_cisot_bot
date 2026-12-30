"""La spesa e la lettura del messaggio che la descrive."""

import math
from dataclasses import dataclass

from config import SPLIT_WORDS
from errors import UserError

FORMAT_HELP = "Il formato corretto è: <prezzo> <descrizione> [diviso]"


@dataclass(frozen=True)
class Expense:
    price: float
    description: str
    split: bool = False

    def __str__(self):
        kind = "CONDIVISO" if self.split else "PERSONALE"
        return f"{self.description} - {self.price}€ {kind}"


def parse_expense(text: str) -> Expense:
    """Legge "<prezzo> <descrizione> [diviso]", es. "12,50 pizza diviso"."""
    price_text, *words = text.split() or [""]
    try:
        price = float(price_text.strip("€").replace(",", "."))
    except ValueError:
        price = math.nan
    if not math.isfinite(price):
        raise UserError(f"Impossibile convertire '{price_text}' in numero. {FORMAT_HELP}")

    split = bool(words) and words[-1].lower().strip(".,;!()") in SPLIT_WORDS
    if split:
        words.pop()
    description = " ".join(words).replace(",", "").strip()
    if not description:
        raise UserError(f"Descrizione mancante. {FORMAT_HELP}")
    return Expense(price, description, split)

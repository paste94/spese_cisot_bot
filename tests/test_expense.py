import pytest

from errors import UserError
from expense import Expense, parse_expense


@pytest.mark.parametrize("text, expected", [
    ("12,50 pizza", Expense(12.5, "pizza", False)),
    ("12.50 pizza al taglio", Expense(12.5, "pizza al taglio", False)),
    ("10€ pane", Expense(10, "pane", False)),
    ("30 spesa diviso", Expense(30, "spesa", True)),
    ("30 spesa, Divisa", Expense(30, "spesa", True)),
    ("30 cena split", Expense(30, "cena", True)),
    ("30 cena condiviso", Expense(30, "cena", True)),
    ("30  cena   (diviso)", Expense(30, "cena", True)),
    ("30 diviso cena", Expense(30, "diviso cena", False)),
])
def test_valid(text, expected):
    assert parse_expense(text) == expected


@pytest.mark.parametrize("text, reason", [
    ("pizza 10", "Impossibile convertire"),
    ("nan pizza", "Impossibile convertire"),
    ("", "Impossibile convertire"),
    ("10", "Descrizione mancante"),
    ("10 diviso", "Descrizione mancante"),
])
def test_invalid(text, reason):
    with pytest.raises(UserError, match=reason):
        parse_expense(text)

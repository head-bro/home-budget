"""Domain dictionaries: instrument kinds, entry types, frequencies, currencies."""

from dataclasses import dataclass
from decimal import Decimal

BASE_CURRENCY = "PLN"
CURRENCIES = ["PLN", "EUR", "USD", "CHF", "GBP"]
CURRENCY_SYMBOLS = {"PLN": "zł", "EUR": "€", "USD": "$", "CHF": "CHF", "GBP": "£"}

GOLD = "XAU"
TROY_OUNCE_G = Decimal("31.1034768")


@dataclass(frozen=True)
class Kind:
    code: str
    label: str
    group: str
    liability: bool = False
    liquid: bool = True
    metal: bool = False
    has_rate: bool = False  # whether an interest rate / installment makes sense
    hint: str = ""


GROUPS = [
    "Środki pieniężne",
    "Inwestycje",
    "Zabezpieczenie emerytalne",
    "Metale szlachetne",
    "Nieruchomości",
    "Inne aktywa",
    "Zobowiązania",
]

KINDS: dict[str, Kind] = {
    k.code: k
    for k in [
        Kind("current", "Rachunek bieżący (ROR)", "Środki pieniężne"),
        Kind("savings", "Konto oszczędnościowe", "Środki pieniężne", has_rate=True),
        Kind("term_deposit", "Lokata terminowa", "Środki pieniężne", has_rate=True),
        Kind("cash", "Gotówka", "Środki pieniężne"),
        Kind("brokerage", "Rachunek maklerski", "Inwestycje",
             hint="Wartość rachunku aktualizujesz wyceną z aplikacji domu maklerskiego."),
        Kind("fund", "Fundusz inwestycyjny (TFI)", "Inwestycje"),
        Kind("bonds", "Obligacje skarbowe", "Inwestycje", liquid=False, has_rate=True,
             hint="Wcześniejszy wykup wiąże się z opłatą – traktowane jako niepłynne."),
        Kind("ike", "IKE – Indywidualne Konto Emerytalne", "Zabezpieczenie emerytalne", liquid=False,
             hint="Zysk zwolniony z podatku Belki przy wypłacie po 60. roku życia. Roczny limit wpłat."),
        Kind("ikze", "IKZE – Indywidualne Konto Zabezpieczenia Emerytalnego", "Zabezpieczenie emerytalne",
             liquid=False, hint="Wpłaty odliczasz od podstawy opodatkowania PIT. Roczny limit wpłat."),
        Kind("ppk", "PPK – Pracownicze Plany Kapitałowe", "Zabezpieczenie emerytalne", liquid=False),
        Kind("metal", "Złoto inwestycyjne", "Metale szlachetne", liquid=False, metal=True,
             hint="Wpisujesz masę i próbę – wartość liczona codziennie z ceny złota NBP."),
        Kind("real_estate", "Nieruchomość", "Nieruchomości", liquid=False,
             hint="Wpisz szacowaną wartość rynkową; aktualizuj np. raz na pół roku."),
        Kind("other_asset", "Inne aktywo (np. samochód)", "Inne aktywa", liquid=False),
        Kind("mortgage", "Kredyt hipoteczny", "Zobowiązania", liability=True, has_rate=True),
        Kind("loan", "Kredyt gotówkowy / pożyczka", "Zobowiązania", liability=True, has_rate=True),
        Kind("credit_card", "Karta kredytowa", "Zobowiązania", liability=True, has_rate=True),
        Kind("other_liability", "Inne zobowiązanie", "Zobowiązania", liability=True, has_rate=True),
    ]
}

ENTRY_TYPES = ("deposit", "withdrawal", "valuation")


def entry_labels(kind: Kind) -> dict[str, str]:
    """Entry type labels that depend on the instrument kind (same mechanics, different wording)."""
    if kind.liability:
        return {
            "withdrawal": "Spłata (rata / nadpłata)",
            "deposit": "Zwiększenie zadłużenia (wypłata transzy, odsetki)",
            "valuation": "Aktualizacja salda zadłużenia",
        }
    if kind.metal:
        return {
            "deposit": "Zakup",
            "withdrawal": "Sprzedaż",
            "valuation": "Korekta stanu (inwentaryzacja)",
        }
    if kind.code in ("real_estate", "other_asset"):
        return {
            "valuation": "Aktualizacja wyceny",
            "deposit": "Nakłady (np. remont, ulepszenie)",
            "withdrawal": "Zmniejszenie wartości (np. sprzedaż części)",
        }
    return {
        "deposit": "Wpłata",
        "withdrawal": "Wypłata / wydatek",
        "valuation": "Aktualizacja salda (wycena)",
    }


FREQUENCIES = {
    "monthly": ("Co miesiąc", 1),
    "bimonthly": ("Co 2 miesiące", 2),
    "quarterly": ("Co kwartał", 3),
    "semiannual": ("Co pół roku", 6),
    "annual": ("Co rok", 12),
}

RECURRING_CATEGORIES = [
    "Mieszkanie i czynsz",
    "Media i energia",
    "Telefon i internet",
    "Ubezpieczenia",
    "Transport",
    "Kredyty i raty",
    "Podatki i opłaty",
    "Dzieci i edukacja",
    "Zdrowie",
    "Subskrypcje",
    "Oszczędzanie",
    "Wynagrodzenie",
    "Inne",
]


def kind(code: str) -> Kind:
    return KINDS.get(code) or KINDS["other_asset"]


def kinds_by_group() -> list[tuple[str, list[Kind]]]:
    return [(g, [k for k in KINDS.values() if k.group == g]) for g in GROUPS]


def kinds_meta() -> dict[str, dict]:
    """Kind traits for the form JS (showing/hiding fields)."""
    return {
        k.code: {"liability": k.liability, "metal": k.metal, "has_rate": k.has_rate, "liquid": k.liquid, "hint": k.hint}
        for k in KINDS.values()
    }

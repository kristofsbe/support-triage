import unicodedata

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.safety_rules import check_safety
from app.domain.text import fold

PHRASES = [
    "Ik ruik gas in de keuken",
    "ça sent le gaz",
    "odeur de gaz dans la cuisine",
    "smells like gas",
    "De CO-melder gaat af",
    "détecteur de CO",
    "carbon monoxide alarm",
    "fumée",
    "vonken",
    "étincelles",
    "geen gaslucht",
    "pas d'odeur de gaz",
    "Je boeking voor onderhoud",
]


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def add_accents(s: str) -> str:
    table = str.maketrans({"e": "é", "a": "à", "o": "ô", "u": "ü", "i": "ï"})
    return s.translate(table)


@settings(max_examples=200)
@given(st.sampled_from(PHRASES), st.lists(st.booleans(), min_size=1, max_size=200))
def test_case_insensitive(phrase: str, mask: list[bool]) -> None:
    mixed = "".join(c.upper() if mask[i % len(mask)] else c.lower() for i, c in enumerate(phrase))
    assert check_safety(mixed).triggered == check_safety(phrase).triggered


@settings(max_examples=100)
@given(st.sampled_from(PHRASES))
def test_accent_insensitive(phrase: str) -> None:
    base = check_safety(phrase).triggered
    assert check_safety(strip_accents(phrase)).triggered == base
    assert check_safety(add_accents(strip_accents(phrase))).triggered == base


@given(st.text(max_size=300))
def test_fold_idempotent(s: str) -> None:
    assert fold(fold(s)) == fold(s)


@given(st.text(max_size=300))
def test_never_crashes(s: str) -> None:
    check_safety(s)

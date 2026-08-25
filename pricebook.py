"""A local price book built from a Card Ladder export.

Card Ladder publishes no API and sits behind a login, so pulling prices live
would mean scraping a subscription service with your own session — against
their terms, a risk to the account, and liable to break the moment their markup
changes. Mid-show is the worst possible time for that.

Exporting once and indexing locally is both compliant and faster: a lookup is
an in-memory scan of an inverted index, so it returns in microseconds rather
than the second or two a network round trip costs while an auction is running.

Column names are not hard-coded — the importer guesses, and you confirm once.
"""

from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass, field
from difflib import SequenceMatcher

# Words that carry no distinguishing signal between cards.
STOPWORDS = {
    "card", "cards", "the", "a", "of", "and", "rc", "psa", "bgs", "sgc", "cgc",
}

# Header names commonly used for each role, best guess first.
COLUMN_HINTS: dict[str, tuple[str, ...]] = {
    "name": ("card", "card name", "name", "description", "title", "player card", "item"),
    "price": ("price", "sale price", "last sale", "value", "amount", "sold price", "market"),
    "date": ("date", "sale date", "sold date", "last sale date", "timestamp"),
    "grade": ("grade", "grader", "condition", "psa grade"),
    "quantity": ("qty", "quantity", "count"),
}

MONEY = re.compile(r"[-+]?\d[\d,]*\.?\d*")
TOKEN = re.compile(r"[a-z0-9#/]+")


def normalize(text: str) -> str:
    text = str(text or "").lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9#/\s-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> set[str]:
    return {token for token in TOKEN.findall(normalize(text)) if token not in STOPWORDS}


def parse_money(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if math.isfinite(float(value)) else None
    match = MONEY.search(str(value).replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def guess_columns(columns: list[str]) -> dict[str, str | None]:
    """Best-effort mapping of a CSV's headers onto the roles we need."""
    lowered = {str(column).strip().lower(): column for column in columns}
    mapping: dict[str, str | None] = {}

    for role, hints in COLUMN_HINTS.items():
        chosen = None
        for hint in hints:
            if hint in lowered:
                chosen = lowered[hint]
                break
        if chosen is None:
            for hint in hints:
                for header, original in lowered.items():
                    if hint in header:
                        chosen = original
                        break
                if chosen:
                    break
        mapping[role] = chosen
    return mapping


@dataclass
class Entry:
    name: str
    price: float
    date: str = ""
    grade: str = ""
    tokens: set[str] = field(default_factory=set)


@dataclass
class PriceBook:
    entries: list[Entry] = field(default_factory=list)
    index: dict[str, set[int]] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.entries)

    @property
    def is_empty(self) -> bool:
        return not self.entries


def build(rows: list[dict], mapping: dict[str, str | None]) -> PriceBook:
    """Index exported rows for fast lookup. Rows without a name+price are skipped."""
    name_column = mapping.get("name")
    price_column = mapping.get("price")
    if not name_column or not price_column:
        return PriceBook()

    book = PriceBook()
    for row in rows:
        name = str(row.get(name_column, "") or "").strip()
        price = parse_money(row.get(price_column))
        if not name or price is None or price <= 0:
            continue

        entry = Entry(
            name=name,
            price=price,
            date=str(row.get(mapping.get("date") or "", "") or ""),
            grade=str(row.get(mapping.get("grade") or "", "") or ""),
            tokens=tokenize(name),
        )
        position = len(book.entries)
        book.entries.append(entry)
        for token in entry.tokens:
            book.index.setdefault(token, set()).add(position)
    return book


def _cheap_score(query_tokens: set[str], entry: Entry) -> float:
    """Token-only score: fast enough to run on every candidate."""
    overlap = len(query_tokens & entry.tokens)
    if not overlap:
        return 0.0
    coverage = overlap / len(query_tokens)
    jaccard = overlap / len(query_tokens | entry.tokens)
    return 0.667 * coverage + 0.333 * jaccard


# SequenceMatcher is ~1ms per pair, so it only ever runs on this many
# already-promising candidates, not the whole index.
REFINE_TOP = 200


def lookup(
    book: PriceBook,
    query: str,
    limit: int = 25,
    threshold: float = 0.45,
    required: str = "",
) -> list[tuple[Entry, float]]:
    """Best matches for a card name, scored. Uses the inverted index to stay fast."""
    if book.is_empty:
        return []

    query_tokens = tokenize(query)
    if not query_tokens:
        return []

    # Gather candidates from the rarest tokens only: a match that shares none
    # of a query's distinctive words was never going to score, and common
    # tokens (a player, a brand) would drag in half the index.
    postings = sorted(
        (book.index.get(token, set()) for token in query_tokens), key=len
    )
    candidates: set[int] = set()
    for posting in postings[:4]:
        candidates |= posting
    if not candidates:
        return []

    required_token = normalize(required).strip()

    # Pass 1: cheap token score for every candidate.
    cheap: list[tuple[int, float]] = []
    for position in candidates:
        entry = book.entries[position]
        if required_token and required_token not in normalize(entry.name):
            continue  # A serial number is decisive — a /49 is not a /25.
        score = _cheap_score(query_tokens, entry)
        if score > 0:
            cheap.append((position, score))
    cheap.sort(key=lambda pair: pair[1], reverse=True)

    # Pass 2: refine only the top slice with sequence similarity.
    normalized_query = normalize(query)
    scored: list[tuple[Entry, float]] = []
    for position, token_score in cheap[:REFINE_TOP]:
        entry = book.entries[position]
        ratio = SequenceMatcher(None, normalized_query, normalize(entry.name)).ratio()
        score = 0.75 * token_score + 0.25 * ratio
        if score >= threshold:
            scored.append((entry, score))

    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored[:limit]


def summarize(matches: list[tuple[Entry, float]]) -> dict:
    """Turn matched sales into the comp figures the floor sheet needs."""
    prices = [entry.price for entry, _ in matches]
    if not prices:
        return {"n": 0, "low": 0.0, "high": 0.0, "median": 0.0, "best_match": "", "score": 0.0}

    return {
        "n": len(prices),
        "low": min(prices),
        "high": max(prices),
        "median": statistics.median(prices),
        "best_match": matches[0][0].name,
        "score": round(matches[0][1], 3),
        "latest": max((entry.date for entry, _ in matches if entry.date), default=""),
    }


def query_for_cert(cert: dict, serial: str = "") -> str:
    """Build the price-book query from a PSA cert record."""
    parts = [
        str(cert.get(field_name, "") or "").strip()
        for field_name in ("year", "brand", "variety", "subject")
    ]
    if serial:
        parts.append(serial)
    return re.sub(r"\s+", " ", " ".join(part for part in parts if part)).strip()

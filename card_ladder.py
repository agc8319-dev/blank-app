"""Turn a PSA cert record into something you can paste into Card Ladder.

Card Ladder publishes no public API, and neither cardladder.com nor their help
centre is reachable from this environment, so the exact query grammar and
search-URL shape could not be verified. Both are therefore templates you can
edit in the sidebar without touching code: the copy-paste string is the part
that always works, and the deep link is a convenience layered on top.
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus

# Field order follows how graded cards are normally written:
# year, brand, set/parallel, player, card number.
DEFAULT_QUERY_TEMPLATE = "{year} {brand} {variety} {subject} #{card_number}"
# Verified from the CardPulse overlay (whatnot-snap-value): sales history lives
# on the app host — www.cardladder.com is the marketing site. Newest-first,
# because the last few sales are the ones that matter.
DEFAULT_URL_TEMPLATE = (
    "https://app.cardladder.com/sales-history?sort=date&direction=desc&q={query}"
)

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def build_query(cert: dict[str, str], template: str = DEFAULT_QUERY_TEMPLATE) -> str:
    """Render a template against a cert, dropping empty fields cleanly."""

    def substitute(match: re.Match[str]) -> str:
        return str(cert.get(match.group(1), "") or "").strip()

    query = _PLACEHOLDER.sub(substitute, template)

    # A '#' with nothing after it is left over from a missing card number.
    query = re.sub(r"#(?=\s|$)", "", query)
    return re.sub(r"\s+", " ", query).strip()


def query_variants(cert: dict[str, str], template: str = DEFAULT_QUERY_TEMPLATE) -> dict[str, str]:
    """Several phrasings of the same card, broad to narrow.

    Card Ladder tracks graded and raw sales separately and its matching is
    fuzzy, so the widest query is often the one that finds the card. Start
    broad, then narrow.
    """
    base = build_query(cert, template)
    grade = str(cert.get("grade", "") or "").strip()
    grade_label = grade if grade.upper().startswith("PSA") else f"PSA {grade}" if grade else ""

    variants: dict[str, str] = {}
    if base:
        variants["Standard"] = base
    if base and grade_label:
        variants["With grade"] = f"{base} {grade_label}"

    broad_parts = [cert.get("brand", ""), cert.get("variety", ""), cert.get("subject", "")]
    broad = re.sub(r"\s+", " ", " ".join(part for part in broad_parts if part)).strip()
    if broad and broad != base:
        variants["Broad"] = broad

    player_year = " ".join(
        part for part in [str(cert.get("year", "") or ""), str(cert.get("subject", "") or "")] if part
    ).strip()
    if player_year and player_year not in variants.values():
        variants["Player only"] = player_year

    return variants


def build_url(query: str, template: str = DEFAULT_URL_TEMPLATE) -> str:
    """URL-encode a query into the configured search-URL template."""
    if not query:
        return ""
    return template.replace("{query}", quote_plus(query))

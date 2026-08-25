"""Build comp searches that can't drift onto the wrong card.

eBay silently broadens a search that returns too few exact matches — the
"Results matching fewer words" banner — which is how a Field Pass /49 search
ends up showing an Old Glory /25 at a similar price. Two sales at the same
number read as agreement when they are one data point and a coincidence.

The defence is to over-constrain: quote the phrases that must appear, force
the serial number as a required token, and explicitly exclude the sibling
parallels from the same product family. Exclusions go inline in the keyword
string as -term rather than in _ex_kw, which is widely reported as unreliable.
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus

EBAY_SOLD_BASE = "https://www.ebay.com/sch/i.html"
POINT130_URL = "https://130point.com/sales/"

# Parallels and inserts that share a product family and therefore contaminate
# each other's searches. Keyed loosely by brand token found in the card name.
PARALLEL_FAMILIES: dict[str, list[str]] = {
    "national treasures": [
        "Old Glory", "Century", "Colossal", "Booklet", "Field Pass",
        "Team Colors", "Stars", "Jumbo", "Crusade", "Timeline", "Dual",
        "Triple", "Logo", "Laundry Tag", "Brand Logo", "Nike",
    ],
    "prizm": [
        "Silver", "Gold", "Orange", "Blue", "Green", "Red", "Purple",
        "Disco", "Mojo", "Hyper", "Cracked Ice", "Wave", "Choice", "Fast Break",
    ],
    "select": [
        "Concourse", "Premier", "Field Level", "Tie-Dye", "Zebra",
        "Snakeskin", "Disco", "Scope",
    ],
    "optic": [
        "Holo", "Shock", "Velocity", "Purple", "Gold", "Orange", "Pink",
        "Rated Rookie",
    ],
    "topps chrome": [
        "Refractor", "X-Fractor", "Superfractor", "Atomic", "Prism",
        "Pulsar", "Speckle", "Wave",
    ],
    "bowman": [
        "Chrome", "Sapphire", "Refractor", "Mojo", "Atomic", "Speckle",
        "Lunar Glow", "Shimmer",
    ],
}

SERIAL_PATTERN = re.compile(r"(?:^|\s|#)(\d{1,4}\s*/\s*\d{1,4})")
PRINT_RUN_PATTERN = re.compile(r"/\s*(\d{1,4})\b")


def find_serial(*sources: str) -> str:
    """Pull a serial or print run (e.g. '24/25' or '/49') out of card text."""
    for source in sources:
        if not source:
            continue
        match = SERIAL_PATTERN.search(str(source))
        if match:
            return match.group(1).replace(" ", "")
        match = PRINT_RUN_PATTERN.search(str(source))
        if match:
            return f"/{match.group(1)}"
    return ""


def _family_for(text: str) -> list[str]:
    lowered = text.lower()
    for family, parallels in PARALLEL_FAMILIES.items():
        if family in lowered:
            return parallels
    return []


def sibling_exclusions(cert: dict[str, str], limit: int = 8) -> list[str]:
    """Parallels from this card's family that this card is NOT."""
    card_text = " ".join(
        str(cert.get(field, "") or "")
        for field in ("brand", "variety", "attributes", "subject")
    ).lower()

    excluded = [
        parallel
        for parallel in _family_for(card_text)
        if parallel.lower() not in card_text
    ]
    return excluded[:limit]


def build_ebay_query(
    cert: dict[str, str],
    serial: str = "",
    exclusions: list[str] | None = None,
) -> str:
    """A deliberately over-constrained keyword string for eBay sold search."""
    subject = str(cert.get("subject", "") or "").strip()
    variety = str(cert.get("variety", "") or "").strip()
    brand = str(cert.get("brand", "") or "").strip()
    year = str(cert.get("year", "") or "").strip()

    terms: list[str] = []
    if year:
        terms.append(year)
    if brand:
        terms.append(f'"{brand}"' if " " in brand else brand)
    if variety:
        terms.append(f'"{variety}"' if " " in variety else variety)
    if subject:
        terms.append(f'"{subject}"' if " " in subject else subject)

    serial = serial or find_serial(cert.get("attributes", ""), cert.get("variety", ""))
    if serial:
        terms.append(serial)

    if exclusions is None:
        exclusions = sibling_exclusions(cert)
    for term in exclusions:
        terms.append(f'-"{term}"' if " " in term else f"-{term}")

    return " ".join(terms).strip()


def build_ebay_sold_url(
    cert: dict[str, str],
    serial: str = "",
    exclusions: list[str] | None = None,
) -> str:
    """Sold + completed listings only, for the exact card."""
    query = build_ebay_query(cert, serial=serial, exclusions=exclusions)
    if not query:
        return ""
    return (
        f"{EBAY_SOLD_BASE}?_nkw={quote_plus(query)}"
        "&_sacat=0&LH_Sold=1&LH_Complete=1&_ipg=120"
    )


def build_point130_query(cert: dict[str, str], serial: str = "") -> str:
    """130point searches from its own form, so hand over a clean paste string."""
    parts = [
        str(cert.get(field, "") or "").strip()
        for field in ("year", "brand", "variety", "subject")
    ]
    serial = serial or find_serial(cert.get("attributes", ""), cert.get("variety", ""))
    if serial:
        parts.append(serial)
    return re.sub(r"\s+", " ", " ".join(part for part in parts if part)).strip()


def thin_comp_warning(cert: dict[str, str], serial: str = "") -> str | None:
    """Flag the card types where a single comp is most likely to mislead."""
    serial = serial or find_serial(cert.get("attributes", ""), cert.get("variety", ""))
    text = " ".join(
        str(cert.get(field, "") or "") for field in ("variety", "attributes")
    ).lower()

    if serial:
        run = PRINT_RUN_PATTERN.search(serial)
        count = int(run.group(1)) if run else None
        if count is not None and count <= 99:
            return (
                f"Serial-numbered {serial}. Low print runs sell thin — expect few "
                "or no exact comps, and treat a single sale as one data point."
            )
    if any(word in text for word in ("patch", "auto", "booklet", "logoman", "relic")):
        return (
            "Patch and auto cards vary hugely by the patch itself. Comps on "
            "other copies are a weak guide."
        )
    return None

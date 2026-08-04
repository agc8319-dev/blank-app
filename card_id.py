"""Identify a card (and its slab) from a Whatnot screenshot using Claude vision.

The slab label is the whole ballgame: grader, grade, year, set, player,
card number, and the cert number are all printed right on it. One vision
call extracts everything we need to price the card and enforce the
"graded slabs only" rule.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field

import anthropic

MODEL = "claude-sonnet-5"

_PROMPT = """You are a sports/TCG card identification expert watching a Whatnot \
live auction. Analyze this screenshot and identify the card being shown.

Respond with ONLY a JSON object (no markdown fence) with these keys:
- "card_found": bool — is a trading card visible?
- "is_graded_slab": bool — is the card in a graded slab (PSA/BGS/SGC/CGC/TAG holder \
with a label)? A raw card in a penny sleeve, top loader, or one-touch is NOT a slab.
- "grader": string|null — "PSA", "BGS", "SGC", "CGC", "TAG", etc.
- "grade": string|null — e.g. "9", "10", "9.5". Include qualifiers like "10 GEM MINT" as just the number.
- "cert_number": string|null — certification number printed on the label, digits only.
- "category": one of "nba", "nfl", "baseball", "pokemon", "other", null
- "year": string|null — e.g. "1990"
- "set_name": string|null — e.g. "Fleer", "Topps Chrome", "Prizm", "Evolving Skies"
- "player_or_character": string|null — e.g. "Michael Jordan", "Charizard"
- "card_number": string|null — e.g. "26" (without the # sign)
- "variation": string|null — parallel/insert/holo info if visible, e.g. "Silver Prizm", "Holo", "1st Edition"
- "rookie": bool — true if this appears to be a rookie card
- "confidence": one of "high", "medium", "low" — how sure you are of the identification
- "notes": string — one short sentence of anything a buyer should know (label oddities, \
possible reprint, obscured info, etc.)

Read the slab label carefully — it is the most reliable source. If part of the label \
is covered (e.g. by an app logo), reconstruct what you can from the visible portions \
and lower your confidence."""


@dataclass
class CardID:
    card_found: bool = False
    is_graded_slab: bool = False
    grader: str | None = None
    grade: str | None = None
    cert_number: str | None = None
    category: str | None = None
    year: str | None = None
    set_name: str | None = None
    player_or_character: str | None = None
    card_number: str | None = None
    variation: str | None = None
    rookie: bool = False
    confidence: str = "low"
    notes: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def display_name(self) -> str:
        bits = [self.year, self.set_name, self.player_or_character]
        if self.card_number:
            bits.append(f"#{self.card_number}")
        if self.variation:
            bits.append(self.variation)
        return " ".join(b for b in bits if b) or "Unknown card"

    @property
    def slab_label(self) -> str:
        if not self.is_graded_slab:
            return "RAW"
        return " ".join(b for b in [self.grader, self.grade] if b)

    def search_query(self) -> str:
        """Query string used against pricing sources."""
        bits = [self.year, self.set_name, self.player_or_character]
        if self.card_number:
            bits.append(f"#{self.card_number}")
        if self.variation:
            bits.append(self.variation)
        if self.is_graded_slab and self.grader and self.grade:
            bits.append(f"{self.grader} {self.grade}")
        return " ".join(b for b in bits if b)


_MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}


def identify_card(image_bytes: bytes, filename: str, api_key: str) -> CardID:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "png"
    media_type = _MEDIA_TYPES.get(ext, "image/png")

    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": base64.standard_b64encode(image_bytes).decode(),
                        },
                    },
                    {"type": "text", "text": _PROMPT},
                ],
            }
        ],
    )

    text = msg.content[0].text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.index("{"):]
    data = json.loads(text[text.index("{"): text.rindex("}") + 1])

    known = {f for f in CardID.__dataclass_fields__ if f != "raw"}
    return CardID(**{k: v for k, v in data.items() if k in known}, raw=data)

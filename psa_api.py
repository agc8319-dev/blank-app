"""Client for the PSA Public API.

Docs:     https://www.psacard.com/publicapi
Endpoint: GET https://api.psacard.com/publicapi/cert/GetByCertNumber/{certNumber}
Auth:     Authorization header, value "bearer <token>"

The free tier allows roughly 100 calls per day and returns no rate-limit
headers, so callers are expected to lean on the cache in store.py and track
usage locally. Cert data for a given cert number never changes, which makes
caching safe and permanent.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

import requests

BASE_URL = "https://api.psacard.com/publicapi"
CERT_ENDPOINT = BASE_URL + "/cert/GetByCertNumber/{cert_number}"
TIMEOUT_SECONDS = 15


class PSAError(Exception):
    """A lookup failure worth showing the user."""


class PSAAuthError(PSAError):
    """Token missing, malformed, or rejected."""


class PSARateLimitError(PSAError):
    """Daily quota exhausted (HTTP 429)."""


class PSANotFoundError(PSAError):
    """No cert matches that number."""


def normalize_cert_number(raw: str) -> str:
    """Pull a cert number out of whatever the scanner handed us.

    Barcode scanners emit either the bare number or the full psacard.com cert
    URL encoded on the label, so accept both and fall back to the longest run
    of digits in the string.
    """
    if not raw:
        return ""

    text = raw.strip()

    url_match = re.search(r"/cert/(\d+)", text)
    if url_match:
        return url_match.group(1)

    digit_runs = re.findall(r"\d+", text)
    if not digit_runs:
        return ""
    return max(digit_runs, key=len)


def _pick(payload: dict[str, Any], *names: str) -> str | None:
    """Case-insensitive field lookup.

    The official API reference is not reachable from this environment, so field
    names come from community documentation. Matching case-insensitively across
    several candidate spellings keeps a casing change from breaking the parse.
    """
    lowered = {str(key).lower(): value for key, value in payload.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value not in (None, ""):
            return str(value).strip()
    return None


@dataclass
class PSACert:
    """The subset of a PSA cert record this app cares about."""

    cert_number: str
    subject: str = ""
    year: str = ""
    brand: str = ""
    variety: str = ""
    card_number: str = ""
    category: str = ""
    grade: str = ""
    autograph_grade: str = ""
    attributes: str = ""
    label_type: str = ""
    image_url: str = ""
    total_population: str = ""
    population_higher: str = ""
    raw: dict[str, Any] | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any], cert_number: str) -> "PSACert":
        cert = payload.get("PSACert") or payload.get("psaCert") or payload
        if not isinstance(cert, dict):
            raise PSAError("Unexpected response shape from PSA — no cert object found.")

        return cls(
            cert_number=_pick(cert, "CertNumber") or cert_number,
            subject=_pick(cert, "Subject") or "",
            year=_pick(cert, "YearIssued", "Year") or "",
            brand=_pick(cert, "Brand") or "",
            variety=_pick(cert, "Variety") or "",
            card_number=_pick(cert, "CardNumber") or "",
            category=_pick(cert, "Category") or "",
            grade=_pick(cert, "CardGrade", "Grade", "GradeDescription") or "",
            autograph_grade=_pick(cert, "AutographGrade") or "",
            attributes=_pick(cert, "CardAttributes") or "",
            label_type=_pick(cert, "LabelType") or "",
            image_url=_pick(cert, "ImageURL", "ImageUrl") or "",
            total_population=_pick(cert, "TotalPopulation") or "",
            population_higher=_pick(cert, "PopulationHigher") or "",
            raw=cert,
        )

    @property
    def display_name(self) -> str:
        """A one-line human label, e.g. '2023 Panini Prizm Patrick Mahomes #290'."""
        parts = [self.year, self.brand, self.variety, self.subject]
        label = " ".join(part for part in parts if part)
        if self.card_number:
            label = f"{label} #{self.card_number}".strip()
        return label or f"Cert {self.cert_number}"

    @property
    def grade_label(self) -> str:
        if not self.grade:
            return ""
        return self.grade if self.grade.upper().startswith("PSA") else f"PSA {self.grade}"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("raw", None)
        return data


def lookup_cert(cert_number: str, token: str) -> PSACert:
    """Fetch one cert from PSA. Always a live call — caching is the caller's job."""
    cert_number = normalize_cert_number(cert_number)
    if not cert_number:
        raise PSAError("That doesn't contain a cert number.")
    if not token:
        raise PSAAuthError("No PSA API token configured.")

    url = CERT_ENDPOINT.format(cert_number=cert_number)
    headers = {"Authorization": f"bearer {token}", "Accept": "application/json"}

    try:
        response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
    except requests.Timeout as exc:
        raise PSAError("PSA timed out. Try again.") from exc
    except requests.RequestException as exc:
        raise PSAError(f"Could not reach PSA: {exc}") from exc

    if response.status_code in (401, 403):
        raise PSAAuthError("PSA rejected the token. Regenerate it at psacard.com/publicapi.")
    if response.status_code == 429:
        raise PSARateLimitError("Daily PSA quota is used up (HTTP 429). Resets tomorrow.")
    if response.status_code == 404:
        raise PSANotFoundError(f"PSA has no record of cert {cert_number}.")
    if not response.ok:
        raise PSAError(f"PSA returned HTTP {response.status_code}.")

    try:
        payload = response.json()
    except ValueError as exc:
        raise PSAError("PSA returned a response that wasn't JSON.") from exc

    # A valid HTTP 200 can still carry a logical failure.
    if payload.get("IsValidRequest") is False:
        message = payload.get("ServerMessage") or "PSA rejected the request."
        raise PSANotFoundError(str(message))

    cert = PSACert.from_payload(payload, cert_number)
    if not cert.subject and not cert.brand and not cert.year:
        raise PSANotFoundError(f"PSA returned an empty record for cert {cert_number}.")
    return cert

"""Market-value lookups for graded cards.

Sources, in order of usefulness:

1. eBay Browse API (free dev keys) — live fixed-price listings. Active asks run
   a bit above true market, so we estimate market from the cheap end of the
   distribution after outlier trimming.
2. PriceCharting API (paid key, optional) — tracks eBay SOLD prices for sports
   cards and Pokémon, including per-grade values. Best single number when
   available.
3. Deep links to eBay sold-listings and 130point.com for a human double-check.

True eBay sold-comp data via API requires the restricted Marketplace Insights
program; until you have that, PriceCharting is the closest legal equivalent.
"""

from __future__ import annotations

import base64
import statistics
import urllib.parse
from dataclasses import dataclass, field

import requests

EBAY_OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"
EBAY_BROWSE_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
PRICECHARTING_URL = "https://www.pricecharting.com/api/products"

# PriceCharting's condition columns map to grades for trading cards.
PC_GRADE_FIELDS = {
    "loose-price": "Ungraded",
    "graded-price": "Grade 9",
    "manual-only-price": "PSA 10",
    "new-price": "Grade 8",
    "box-only-price": "BGS 9.5",
}


@dataclass
class PriceEstimate:
    market_value: float | None = None
    source: str = ""
    sample_size: int = 0
    low: float | None = None
    high: float | None = None
    per_grade: dict[str, float] = field(default_factory=dict)
    comps: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def get_ebay_token(client_id: str, client_secret: str) -> str:
    auth = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    resp = requests.post(
        EBAY_OAUTH_URL,
        headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def ebay_active_listings(query: str, token: str, limit: int = 25) -> list[dict]:
    resp = requests.get(
        EBAY_BROWSE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
        },
        params={
            "q": query,
            "filter": "buyingOptions:{FIXED_PRICE},priceCurrency:USD",
            "sort": "price",
            "limit": str(limit),
        },
        timeout=10,
    )
    resp.raise_for_status()
    items = resp.json().get("itemSummaries", [])
    comps = []
    for it in items:
        price = it.get("price", {})
        if price.get("currency") != "USD":
            continue
        comps.append(
            {
                "title": it.get("title", ""),
                "price": float(price.get("value", 0)),
                "url": it.get("itemWebUrl", ""),
            }
        )
    return comps


def _trim_outliers(prices: list[float]) -> list[float]:
    """Drop junk (empty slabs, wrong cards, $9999 troll asks) via IQR fence."""
    if len(prices) < 4:
        return prices
    q1, _, q3 = statistics.quantiles(prices, n=4)
    iqr = q3 - q1
    return [p for p in prices if q1 - 1.5 * iqr <= p <= q3 + 1.5 * iqr] or prices


def estimate_from_active(comps: list[dict]) -> tuple[float | None, float | None, float | None, int]:
    """Market estimate from active asks: median of the cheapest half after trimming.

    Sold prices cluster near the low end of active asks, so the cheap half's
    median is a decent proxy when no sold-comp source is configured.
    """
    prices = _trim_outliers(sorted(c["price"] for c in comps if c["price"] > 0))
    if not prices:
        return None, None, None, 0
    cheap_half = prices[: max(1, len(prices) // 2)]
    return statistics.median(cheap_half), prices[0], prices[-1], len(prices)


def pricecharting_lookup(query: str, api_key: str) -> tuple[dict[str, float], str | None]:
    resp = requests.get(
        PRICECHARTING_URL,
        params={"t": api_key, "q": query},
        timeout=10,
    )
    resp.raise_for_status()
    products = resp.json().get("products", [])
    if not products:
        return {}, None
    top = products[0]
    per_grade = {
        label: top[f] / 100.0
        for f, label in PC_GRADE_FIELDS.items()
        if top.get(f)
    }
    return per_grade, top.get("product-name")


def match_grade(per_grade: dict[str, float], grader: str | None, grade: str | None) -> float | None:
    """Pick the PriceCharting column that matches this slab's grade."""
    if not grade:
        return None
    g = grade.strip()
    if grader == "PSA" and g == "10":
        return per_grade.get("PSA 10")
    if g in ("9.5", "10") and grader in ("BGS", "CGC"):
        return per_grade.get("BGS 9.5") or per_grade.get("PSA 10")
    if g == "9":
        return per_grade.get("Grade 9")
    if g in ("8", "8.5"):
        return per_grade.get("Grade 8")
    try:
        if float(g) < 8:
            return per_grade.get("Ungraded")
    except ValueError:
        pass
    return per_grade.get("Grade 9")


def get_estimate(
    query: str,
    grader: str | None = None,
    grade: str | None = None,
    ebay_client_id: str = "",
    ebay_client_secret: str = "",
    pricecharting_key: str = "",
) -> PriceEstimate:
    est = PriceEstimate()

    if pricecharting_key:
        try:
            per_grade, name = pricecharting_lookup(query, pricecharting_key)
            est.per_grade = per_grade
            matched = match_grade(per_grade, grader, grade)
            if matched:
                est.market_value = matched
                est.source = f"PriceCharting sold-price history ({name})"
        except Exception as e:  # noqa: BLE001 — degrade to next source
            est.errors.append(f"PriceCharting: {e}")

    if ebay_client_id and ebay_client_secret:
        try:
            token = get_ebay_token(ebay_client_id, ebay_client_secret)
            est.comps = ebay_active_listings(query, token)
            market, low, high, n = estimate_from_active(est.comps)
            est.low, est.high, est.sample_size = low, high, n
            if est.market_value is None and market is not None:
                est.market_value = market
                est.source = f"eBay active listings (median of cheapest half, n={n})"
        except Exception as e:  # noqa: BLE001
            est.errors.append(f"eBay: {e}")

    return est


def sold_links(query: str) -> dict[str, str]:
    q = urllib.parse.quote_plus(query)
    return {
        "eBay sold listings": f"https://www.ebay.com/sch/i.html?_nkw={q}&LH_Sold=1&LH_Complete=1",
        "130point sales search": f"https://130point.com/sales/?query={q}",
    }


def psa_cert_link(cert_number: str) -> str:
    return f"https://www.psacard.com/cert/{cert_number}"

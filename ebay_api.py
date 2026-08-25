"""eBay Marketplace Insights client — dormant until credentials exist.

Sold-item data lives in the Marketplace Insights API, which is limited-release:
you apply at developer.ebay.com, and until keys are granted this module simply
reports itself unavailable and the app falls back to the one-click sold-search
links. Drop credentials into .streamlit/secrets.toml (gitignored) or the
environment and it activates — no code change.

    EBAY_CLIENT_ID     = "..."
    EBAY_CLIENT_SECRET = "..."
"""

from __future__ import annotations

import base64
import os
import time
from typing import Any

import requests

OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"
INSIGHTS_URL = "https://api.ebay.com/buy/marketplace_insights/v1_beta/item_sales/search"
SCOPE = "https://api.ebay.com/oauth/api_scope/buy.marketplace.insights"
TIMEOUT = 12

_token_cache: dict[str, Any] = {"token": None, "expires": 0.0}


class EbayError(Exception):
    pass


class EbayNotEnabledError(EbayError):
    """Credentials exist but the account lacks Marketplace Insights access."""


def credentials(secrets: Any = None) -> tuple[str, str] | None:
    """(client_id, client_secret) from secrets or env, or None if absent."""
    client_id = os.environ.get("EBAY_CLIENT_ID", "")
    secret = os.environ.get("EBAY_CLIENT_SECRET", "")
    if secrets is not None:
        try:
            client_id = str(secrets.get("EBAY_CLIENT_ID", client_id) or client_id)
            secret = str(secrets.get("EBAY_CLIENT_SECRET", secret) or secret)
        except Exception:
            pass
    client_id, secret = client_id.strip(), secret.strip()
    return (client_id, secret) if client_id and secret else None


def is_configured(secrets: Any = None) -> bool:
    return credentials(secrets) is not None


def _access_token(client_id: str, secret: str) -> str:
    if _token_cache["token"] and time.time() < _token_cache["expires"] - 60:
        return _token_cache["token"]

    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    response = requests.post(
        OAUTH_URL,
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={"grant_type": "client_credentials", "scope": SCOPE},
        timeout=TIMEOUT,
    )
    if response.status_code in (401, 403):
        raise EbayNotEnabledError(
            "eBay rejected the credentials or the Marketplace Insights scope. "
            "Insights is limited-release — check your application status."
        )
    response.raise_for_status()
    payload = response.json()
    _token_cache["token"] = payload["access_token"]
    _token_cache["expires"] = time.time() + int(payload.get("expires_in", 7200))
    return _token_cache["token"]


def sold_search(query: str, secrets: Any = None, limit: int = 25) -> list[dict[str, Any]]:
    """Recent sold items for a query. Raises EbayError family on any failure."""
    creds = credentials(secrets)
    if not creds:
        raise EbayError("No eBay credentials configured.")

    token = _access_token(*creds)
    response = requests.get(
        INSIGHTS_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
        },
        params={"q": query, "limit": limit},
        timeout=TIMEOUT,
    )
    if response.status_code == 403:
        raise EbayNotEnabledError(
            "This keyset lacks Marketplace Insights access (HTTP 403)."
        )
    response.raise_for_status()

    sales = []
    for item in response.json().get("itemSales", []):
        price = (item.get("lastSoldPrice") or {}).get("value")
        sales.append(
            {
                "title": item.get("title", ""),
                "price": float(price) if price else None,
                "date": item.get("lastSoldDate", ""),
                "condition": item.get("condition", ""),
            }
        )
    return [sale for sale in sales if sale["price"]]

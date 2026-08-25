"""Work out Card Ladder's real search URL without anyone having to look it up.

The app runs on your machine, where cardladder.com is reachable, so it can
probe for the working URL pattern itself rather than relying on a guess baked
in at build time.

Two routes, both one click:
  probe_templates()          - try known patterns, rank by what responds
  derive_template_from_url() - paste any Card Ladder search URL, get a template
"""

from __future__ import annotations

from urllib.parse import parse_qs, quote_plus, urlencode, urlparse, urlunparse

import requests

SAMPLE_QUERY = "2023 Panini Prizm Patrick Mahomes"
USER_AGENT = "Mozilla/5.0 (compatible; SlabScanner/1.0)"
PROBE_TIMEOUT = 8

CANDIDATE_TEMPLATES = [
    "https://app.cardladder.com/sales-history?sort=date&direction=desc&q={query}",
    "https://www.cardladder.com/search?q={query}",
    "https://www.cardladder.com/search?query={query}",
    "https://www.cardladder.com/search?search={query}",
    "https://www.cardladder.com/search/{query}",
    "https://www.cardladder.com/cards?search={query}",
    "https://www.cardladder.com/sales-history?q={query}",
    "https://cardladder.com/search?q={query}",
]

# Query-string keys a search term usually hides behind, best guess first.
SEARCH_KEYS = ("q", "query", "search", "term", "keyword", "s")


def fill(template: str, query: str) -> str:
    return template.replace("{query}", quote_plus(query))


def probe_templates(
    templates: list[str] | None = None, sample_query: str = SAMPLE_QUERY
) -> list[dict]:
    """Request each candidate and report what came back, best first.

    Ranking favours a 2xx whose final URL still carries the search term: a
    redirect that strips the query means the pattern was not understood.
    """
    results: list[dict] = []
    encoded = quote_plus(sample_query)

    for template in templates or CANDIDATE_TEMPLATES:
        url = fill(template, sample_query)
        entry: dict = {"template": template, "url": url}
        try:
            response = requests.get(
                url,
                timeout=PROBE_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
                allow_redirects=True,
            )
        except requests.RequestException as exc:
            entry.update(status=None, ok=False, error=str(exc)[:120], kept_query=False, score=-1)
        else:
            final = response.url or url
            # Compare loosely: servers re-encode spaces as '+' or '%20'.
            normalized = final.replace("%20", "+")
            kept = encoded in normalized or sample_query.split()[0].lower() in normalized.lower()
            entry.update(
                status=response.status_code,
                ok=response.ok,
                final_url=final,
                kept_query=kept,
                length=len(response.content),
                error=None,
                score=(2 if response.ok else 0) + (1 if kept else 0),
            )
        results.append(entry)

    return sorted(results, key=lambda item: item["score"], reverse=True)


def derive_template_from_url(url: str) -> str | None:
    """Turn a real Card Ladder search URL into a reusable template.

    Finds whichever part of the URL holds the search term and swaps it for
    {query}, so you can paste a URL straight from the address bar without
    having to say which bit is the search.
    """
    url = (url or "").strip()
    if not url:
        return None
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    parsed = urlparse(url)
    params = parse_qs(parsed.query, keep_blank_values=True)

    if params:
        key = next((candidate for candidate in SEARCH_KEYS if candidate in params), None)
        if key is None:
            # Fall back to whichever parameter carries the most text.
            key = max(params, key=lambda name: len(params[name][0] if params[name] else ""))
        if key and params.get(key):
            rebuilt = {name: values[0] for name, values in params.items()}
            rebuilt[key] = "__QUERY__"
            query_string = urlencode(rebuilt)
            template = urlunparse(parsed._replace(query=query_string, fragment=""))
            return template.replace("__QUERY__", "{query}")

    # No query string, so assume the last path segment is the search term.
    segments = [segment for segment in parsed.path.split("/") if segment]
    if segments:
        segments[-1] = "{query}"
        path = "/" + "/".join(segments)
        return urlunparse(parsed._replace(path=path, query="", fragment=""))

    return None

"""Scan a PSA slab, get the cert details, paste it straight into Card Ladder."""

from __future__ import annotations

import os

import streamlit as st

import card_ladder
import store
from psa_api import (
    PSAAuthError,
    PSACert,
    PSAError,
    PSANotFoundError,
    PSARateLimitError,
    lookup_cert,
    normalize_cert_number,
)

FREE_TIER_DAILY_CALLS = 100

st.set_page_config(page_title="Slab Scanner", page_icon="🏈", layout="wide")
store.init_db()


def resolve_token() -> str:
    """Session override first, then secrets.toml, then the environment."""
    if st.session_state.get("token_override"):
        return str(st.session_state["token_override"]).strip()
    try:
        secret = st.secrets.get("PSA_API_TOKEN", "")
        if secret:
            return str(secret).strip()
    except Exception:
        # No secrets.toml present — fall through to the environment.
        pass
    return os.environ.get("PSA_API_TOKEN", "").strip()


def fetch_cert(cert_number: str, token: str) -> tuple[PSACert, bool]:
    """Return (cert, came_from_cache). Cache first — the free tier is small."""
    cached = store.get_cached_cert(cert_number)
    if cached:
        return PSACert(**cached), True

    cert = lookup_cert(cert_number, token)
    store.cache_cert(cert_number, cert.to_dict())
    store.increment_usage()
    return cert, False


# --- Sidebar ----------------------------------------------------------------

with st.sidebar:
    st.header("Setup")

    token = resolve_token()
    if token:
        st.success("PSA token loaded", icon="✅")
    else:
        st.warning("No PSA token yet", icon="⚠️")
        st.caption(
            "Generate one at psacard.com/publicapi, then add it to "
            "`.streamlit/secrets.toml` or paste it below for this session."
        )
    st.text_input(
        "PSA API token (session only)",
        type="password",
        key="token_override",
        help="Kept in memory for this session only — never written to disk.",
    )

    used = store.usage_today()
    st.metric("PSA calls today", f"{used} / {FREE_TIER_DAILY_CALLS}")
    st.progress(min(used / FREE_TIER_DAILY_CALLS, 1.0))
    st.caption(f"{store.cached_cert_count()} certs cached — repeat scans are free.")

    st.divider()
    st.subheader("Card Ladder")
    st.caption(
        "Card Ladder's query grammar and search URL could not be verified from "
        "here, so both are editable. Tune them once against your account."
    )
    st.text_area(
        "Query template",
        value=card_ladder.DEFAULT_QUERY_TEMPLATE,
        key="query_template",
        height=68,
        help="Placeholders: {year} {brand} {variety} {subject} {card_number} "
        "{grade} {category} {attributes} {cert_number}",
    )
    st.text_input("Search URL template", value=card_ladder.DEFAULT_URL_TEMPLATE, key="url_template")

    st.divider()
    if st.button("Clear cert cache", use_container_width=True):
        store.clear_cert_cache()
        st.toast("Cert cache cleared")


# --- Scan -------------------------------------------------------------------

st.title("🏈 Slab Scanner")
st.caption("Scan a PSA cert barcode → verified card details → paste into Card Ladder.")

with st.form("scan", clear_on_submit=True):
    columns = st.columns([4, 1])
    raw_input = columns[0].text_input(
        "Cert number",
        placeholder="Scan the slab barcode or type the cert number, then press Enter",
        label_visibility="collapsed",
    )
    submitted = columns[1].form_submit_button("Look up", use_container_width=True, type="primary")

if submitted:
    cert_number = normalize_cert_number(raw_input)
    if not cert_number:
        st.error("No cert number found in that input.")
    elif not resolve_token():
        st.error("Add a PSA API token in the sidebar first.")
    else:
        try:
            cert, from_cache = fetch_cert(cert_number, resolve_token())
        except PSARateLimitError as exc:
            st.error(f"{exc} Cached certs still work.")
        except PSAAuthError as exc:
            st.error(str(exc))
        except PSANotFoundError as exc:
            st.warning(str(exc))
        except PSAError as exc:
            st.error(str(exc))
        else:
            query = card_ladder.build_query(cert.to_dict(), st.session_state["query_template"])
            store.record_scan(cert.to_dict(), query)
            st.session_state["current"] = cert.to_dict()
            st.session_state["from_cache"] = from_cache


# --- Result -----------------------------------------------------------------

current = st.session_state.get("current")

if current:
    cert = PSACert(**current)
    st.divider()

    header, badge = st.columns([5, 1])
    header.subheader(cert.display_name)
    if cert.grade_label:
        badge.metric("Grade", cert.grade_label)

    if st.session_state.get("from_cache"):
        st.caption("From cache — no PSA call used.")

    left, right = st.columns([1, 2])

    with left:
        if cert.image_url:
            try:
                st.image(cert.image_url, use_container_width=True)
            except Exception:
                st.caption("Image unavailable.")
        else:
            st.caption("No image returned for this cert.")

    with right:
        details = {
            "Cert": cert.cert_number,
            "Player": cert.subject,
            "Year": cert.year,
            "Brand": cert.brand,
            "Set / parallel": cert.variety,
            "Card #": cert.card_number,
            "Sport": cert.category,
            "Attributes": cert.attributes,
            "Label": cert.label_type,
        }
        if cert.autograph_grade:
            details["Auto grade"] = cert.autograph_grade
        st.table({"Field": list(details), "Value": [value or "—" for value in details.values()]})

    st.markdown("#### Paste into Card Ladder")
    st.caption("Hover a box and hit the copy icon. Start broad if the exact string misses.")

    variants = card_ladder.query_variants(current, st.session_state["query_template"])
    url_template = st.session_state["url_template"]

    for label, query in variants.items():
        query_column, link_column = st.columns([4, 1])
        with query_column:
            st.caption(label)
            st.code(query, language=None)
        with link_column:
            st.caption("​")
            st.link_button("Open ↗", card_ladder.build_url(query, url_template), use_container_width=True)

    if not cert.total_population:
        st.info(
            "PSA's public API returns population fields as null, so pop counts "
            "aren't available here — check the pop report on Card Ladder.",
            icon="ℹ️",
        )


# --- History ----------------------------------------------------------------

st.divider()
st.markdown("#### Scan history")

rows = store.list_scans()
if not rows:
    st.caption("Nothing scanned yet.")
else:
    st.dataframe(
        [
            {
                "Cert": row["cert_number"],
                "Card": " ".join(
                    part
                    for part in [row["year"], row["brand"], row["variety"], row["subject"]]
                    if part
                ),
                "#": row["card_number"],
                "Grade": row["grade"],
                "Query": row["query"],
                "Scanned": row["scanned_at"],
            }
            for row in rows
        ],
        use_container_width=True,
        hide_index=True,
    )

    actions = st.columns([2, 2, 3])
    actions[0].download_button(
        "Download CSV",
        data=store.scans_to_csv(rows),
        file_name="slab-scans.csv",
        mime="text/csv",
        use_container_width=True,
    )
    if actions[1].button("Clear history", use_container_width=True):
        store.clear_scans()
        st.rerun()

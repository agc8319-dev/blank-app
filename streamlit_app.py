"""Scan PSA slabs, get Card Ladder-ready search strings. Single or in bulk."""

from __future__ import annotations

import os

import streamlit as st

import card_ladder
import comps
import comps_ui
import detect
import show_ui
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
        pass  # No secrets.toml — fall through to the environment.
    return os.environ.get("PSA_API_TOKEN", "").strip()


def query_template() -> str:
    return store.get_setting("query_template", card_ladder.DEFAULT_QUERY_TEMPLATE)


def url_template() -> str:
    return store.get_setting("url_template", card_ladder.DEFAULT_URL_TEMPLATE)


def fetch_cert(cert_number: str, token: str) -> tuple[PSACert, bool]:
    """Return (cert, came_from_cache). Cache first — the free tier is small."""
    cached = store.get_cached_cert(cert_number)
    if cached:
        return PSACert(**cached), True

    cert = lookup_cert(cert_number, token)
    store.cache_cert(cert_number, cert.to_dict())
    store.increment_usage()
    return cert, False


def process_cert(cert_number: str, token: str) -> tuple[PSACert, bool]:
    """Look a cert up and log the scan. Raises PSAError subclasses on failure."""
    cert, from_cache = fetch_cert(cert_number, token)
    query = card_ladder.build_query(cert.to_dict(), query_template())
    store.record_scan(cert.to_dict(), query)
    return cert, from_cache


# --- Sidebar ----------------------------------------------------------------

with st.sidebar:
    st.header("Setup")

    if resolve_token():
        st.success("PSA token loaded", icon="✅")
    else:
        st.warning("No PSA token yet", icon="⚠️")
        st.caption("Generate one at psacard.com/publicapi.")
    st.text_input(
        "PSA API token (session only)",
        type="password",
        key="token_override",
        help="Held in memory for this session only — never written to disk.",
    )

    used = store.usage_today()
    remaining = max(FREE_TIER_DAILY_CALLS - used, 0)
    st.metric("PSA calls today", f"{used} / {FREE_TIER_DAILY_CALLS}")
    st.progress(min(used / FREE_TIER_DAILY_CALLS, 1.0))
    st.caption(f"{store.cached_cert_count()} certs cached — repeat scans are free.")

    st.divider()
    st.subheader("Price book")
    comps_ui.render_import()

    st.divider()
    st.subheader("Card Ladder link")
    st.caption(f"Current: `{url_template()}`")

    pasted = st.text_input(
        "Paste any Card Ladder search URL",
        placeholder="https://www.cardladder.com/...",
        help="Search for anything on Card Ladder, paste the address bar here. "
        "The search term is detected and turned into a reusable template.",
    )
    if pasted:
        derived = detect.derive_template_from_url(pasted)
        if derived:
            if derived != url_template():
                store.set_setting("url_template", derived)
                st.success("Saved.")
                st.rerun()
        else:
            st.error("Couldn't find a search term in that URL.")

    if st.button("Auto-detect instead", width="stretch"):
        with st.spinner("Probing Card Ladder…"):
            st.session_state["probe"] = detect.probe_templates()

    probe = st.session_state.get("probe")
    if probe:
        best = probe[0]
        if best["score"] > 0:
            st.success(f"Best match: HTTP {best['status']}")
            if st.button(f"Use {best['template']}", width="stretch"):
                store.set_setting("url_template", best["template"])
                del st.session_state["probe"]
                st.rerun()
        else:
            st.warning("Nothing responded. Paste a URL above instead.")
        with st.expander("All probe results"):
            st.dataframe(
                [
                    {
                        "Template": row["template"],
                        "Status": row.get("status") or row.get("error", "—"),
                        "Kept query": "yes" if row.get("kept_query") else "no",
                    }
                    for row in probe
                ],
                hide_index=True,
                width="stretch",
            )

    st.divider()
    current_query_template = st.text_area(
        "Query template",
        value=query_template(),
        height=68,
        help="Placeholders: {year} {brand} {variety} {subject} {card_number} "
        "{grade} {category} {attributes} {cert_number}",
    )
    if current_query_template != query_template():
        store.set_setting("query_template", current_query_template)
        st.rerun()

    if st.button("Clear cert cache", width="stretch"):
        store.clear_cert_cache()
        st.toast("Cert cache cleared")


# --- Tabs -------------------------------------------------------------------

st.title("🏈 Slab Scanner")
scan_tab, bulk_tab, sheet_tab, live_tab, history_tab = st.tabs(
    ["Scan", "Bulk", "Floor sheet", "Live", "History"]
)


with scan_tab:
    st.caption("Scan a slab barcode, press Enter, repeat. The box clears itself.")

    with st.form("scan", clear_on_submit=True):
        columns = st.columns([4, 1])
        raw_input = columns[0].text_input(
            "Cert number",
            placeholder="Scan the barcode or type a cert number, then press Enter",
            label_visibility="collapsed",
        )
        submitted = columns[1].form_submit_button(
            "Look up", width="stretch", type="primary"
        )

    if submitted:
        cert_number = normalize_cert_number(raw_input)
        if not cert_number:
            st.error("No cert number found in that input.")
        elif not resolve_token():
            st.error("Add a PSA API token in the sidebar first.")
        else:
            try:
                cert, from_cache = process_cert(cert_number, resolve_token())
            except PSARateLimitError as exc:
                st.error(f"{exc} Cached certs still work.")
            except (PSAAuthError, PSAError) as exc:
                message = str(exc)
                st.warning(message) if isinstance(exc, PSANotFoundError) else st.error(message)
            else:
                st.session_state["current"] = cert.to_dict()
                st.session_state["from_cache"] = from_cache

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
                    st.image(cert.image_url, width="stretch")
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
            }
            if cert.autograph_grade:
                details["Auto grade"] = cert.autograph_grade
            st.table(
                {"Field": list(details), "Value": [value or "—" for value in details.values()]}
            )

        st.markdown("#### Instant comps")
        instant_serial = comps.find_serial(cert.attributes, cert.variety)
        comps_ui.render_instant(
            comps.build_point130_query(current, instant_serial), instant_serial
        )

        st.markdown("#### Paste into Card Ladder")
        for label, query in card_ladder.query_variants(current, query_template()).items():
            query_column, link_column = st.columns([4, 1])
            with query_column:
                st.caption(label)
                st.code(query, language=None)
            with link_column:
                st.caption("​")
                st.link_button(
                    "Open ↗",
                    card_ladder.build_url(query, url_template()),
                    width="stretch",
                )

        st.markdown("#### Comps")
        serial = st.text_input(
            "Serial / print run",
            value=comps.find_serial(cert.attributes, cert.variety),
            placeholder="e.g. 24/49 or /49",
            help="Forced into the eBay search as a required token so results "
            "can't drift onto a different parallel.",
        )

        warning = comps.thin_comp_warning(current, serial)
        if warning:
            st.warning(warning, icon="⚠️")

        excluded = comps.sibling_exclusions(current)
        comp_columns = st.columns(2)
        comp_columns[0].link_button(
            "eBay sold ↗",
            comps.build_ebay_sold_url(current, serial, excluded),
            width="stretch",
        )
        comp_columns[1].link_button(
            "130point ↗", comps.POINT130_URL, width="stretch"
        )

        st.caption("Paste into 130point:")
        st.code(comps.build_point130_query(current, serial), language=None)

        if excluded:
            with st.expander(f"Excluding {len(excluded)} sibling parallels"):
                st.caption(
                    "eBay broadens a search that finds too few exact matches "
                    "(\"Results matching fewer words\"), which is how a different "
                    "parallel ends up looking like a comp. These are excluded:"
                )
                st.write(", ".join(excluded))


with bulk_tab:
    st.caption(
        "Scan a whole stack into the box below — one cert per line. Scanners "
        "send Enter after each, so just keep scanning, then run them all at once."
    )

    pasted_certs = st.text_area(
        "Cert numbers",
        height=200,
        placeholder="12345678\n87654321\nhttps://www.psacard.com/cert/11223344",
        label_visibility="collapsed",
    )

    cert_numbers: list[str] = []
    for line in pasted_certs.splitlines():
        normalized = normalize_cert_number(line)
        if normalized and normalized not in cert_numbers:
            cert_numbers.append(normalized)

    if cert_numbers:
        already_cached = store.cached_cert_numbers(cert_numbers)
        needed = [number for number in cert_numbers if number not in already_cached]
        stats = st.columns(3)
        stats[0].metric("Certs", len(cert_numbers))
        stats[1].metric("Cached (free)", len(already_cached))
        stats[2].metric("API calls needed", len(needed))

        if len(needed) > remaining:
            st.warning(
                f"That needs {len(needed)} calls but only {remaining} remain today. "
                "Cached certs still resolve; the rest will stop at the limit.",
                icon="⚠️",
            )

        if st.button("Look up all", type="primary", disabled=not resolve_token()):
            token = resolve_token()
            progress = st.progress(0.0)
            rows: list[dict] = []
            for index, number in enumerate(cert_numbers, start=1):
                try:
                    cert, from_cache = process_cert(number, token)
                except PSARateLimitError as exc:
                    st.error(f"Stopped at {number}: {exc}")
                    break
                except PSAError as exc:
                    rows.append({"Cert": number, "Card": "—", "Error": str(exc)})
                else:
                    query = card_ladder.build_query(cert.to_dict(), query_template())
                    rows.append(
                        {
                            "Cert": cert.cert_number,
                            "Card": cert.display_name,
                            "Grade": cert.grade_label,
                            "Query": query,
                            "Card Ladder": card_ladder.build_url(query, url_template()),
                            "eBay sold": comps.build_ebay_sold_url(cert.to_dict()),
                            "Source": "cache" if from_cache else "PSA",
                            "Error": "",
                        }
                    )
                progress.progress(index / len(cert_numbers))
            progress.empty()
            st.session_state["bulk_rows"] = rows

    bulk_rows = st.session_state.get("bulk_rows")
    if bulk_rows:
        failures = [row for row in bulk_rows if row.get("Error")]
        st.success(f"{len(bulk_rows) - len(failures)} resolved, {len(failures)} failed.")
        st.dataframe(
            bulk_rows,
            hide_index=True,
            width="stretch",
            column_config={
                "Card Ladder": st.column_config.LinkColumn(
                    "Card Ladder", display_text="Open ↗"
                ),
                "eBay sold": st.column_config.LinkColumn("eBay sold", display_text="Solds ↗"),
            },
        )
        st.download_button(
            "Download CSV",
            data=store.scans_to_csv(store.list_scans(limit=len(bulk_rows))),
            file_name="slab-batch.csv",
            mime="text/csv",
        )


with sheet_tab:
    show_ui.render_prep()


with live_tab:
    show_ui.render_live()


with history_tab:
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
            width="stretch",
            hide_index=True,
        )
        actions = st.columns([2, 2, 4])
        actions[0].download_button(
            "Download CSV",
            data=store.scans_to_csv(rows),
            file_name="slab-scans.csv",
            mime="text/csv",
            width="stretch",
        )
        if actions[1].button("Clear history", width="stretch"):
            store.clear_scans()
            st.rerun()

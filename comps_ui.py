"""Instant comps: the local price book, plus live eBay when keys exist."""

from __future__ import annotations

import csv
import io

import streamlit as st

import ebay_api
import pricebook
import store

EXPORT_INSTRUCTIONS = """
**Getting your data out of Card Ladder** (Pro):

1. Log in at cardladder.com.
2. **Sales history for a card:** open the card's page → sales table → look for
   the **export / download CSV** control near the table.
3. **Your portfolio:** Portfolio → the export control above your holdings list.
4. Save the CSV and drop it on the uploader here.

Their UI moves around; if you can't find an export on a page, their help centre
(help via cardladder.com) documents the current location. Re-import any time —
each import replaces the book, so the freshest export wins.
"""


@st.cache_resource(show_spinner=False)
def _load_book(version: str) -> pricebook.PriceBook:
    """Build the in-memory index once per import (version busts the cache)."""
    rows = store.load_pricebook_rows()
    return pricebook.build(
        rows, {"name": "name", "price": "price", "date": "date", "grade": "grade"}
    )


def current_book() -> pricebook.PriceBook:
    return _load_book(store.pricebook_meta()["version"])


def render_import() -> None:
    """Sidebar section: import a Card Ladder export into the price book."""
    meta = store.pricebook_meta()
    if meta["count"]:
        st.success(f"Price book: {meta['count']:,} sales ({meta['source']})", icon="📗")
    else:
        st.warning("No price book yet — import a Card Ladder export.", icon="📕")

    with st.expander("How to export from Card Ladder"):
        st.markdown(EXPORT_INSTRUCTIONS)

    uploaded = st.file_uploader("Card Ladder CSV", type=["csv"], key="cl_csv")
    if uploaded is None:
        return

    try:
        text = uploaded.getvalue().decode("utf-8-sig", errors="replace")
        rows = list(csv.DictReader(io.StringIO(text)))
    except Exception as exc:
        st.error(f"Couldn't read that CSV: {exc}")
        return
    if not rows:
        st.error("That CSV has no data rows.")
        return

    columns = list(rows[0])
    guessed = pricebook.guess_columns(columns)
    st.caption(f"{len(rows):,} rows. Confirm which column is which:")

    pick_columns = st.columns(3)
    options = ["(none)"] + columns

    def _pick(role: str, column, label: str) -> str | None:
        default = guessed.get(role)
        index = options.index(default) if default in options else 0
        chosen = column.selectbox(label, options, index=index, key=f"map_{role}")
        return None if chosen == "(none)" else chosen

    mapping = {
        "name": _pick("name", pick_columns[0], "Card name"),
        "price": _pick("price", pick_columns[1], "Price"),
        "date": _pick("date", pick_columns[2], "Date (optional)"),
        "grade": guessed.get("grade"),
    }

    if not mapping["name"] or not mapping["price"]:
        st.error("Card name and price columns are required.")
        return

    book = pricebook.build(rows, mapping)
    st.caption(f"→ {len(book):,} usable sales (rows without a name and price are skipped).")
    if book.is_empty:
        st.error("No usable rows with that mapping — check the columns.")
        return

    if st.button("Import price book", type="primary", width="stretch"):
        stored = store.replace_pricebook(
            [
                {"name": entry.name, "price": entry.price, "date": entry.date, "grade": entry.grade}
                for entry in book.entries
            ],
            source=uploaded.name,
        )
        st.success(f"Imported {stored:,} sales.")
        st.rerun()


def render_instant(query: str, serial: str = "") -> dict | None:
    """Card Ladder price book + live eBay, side by side. Returns CL summary."""
    book = current_book()
    summary = None

    cl_column, ebay_column = st.columns(2)

    with cl_column:
        st.markdown("**Card Ladder** (local price book)")
        if book.is_empty:
            st.caption("Import your Card Ladder export in the sidebar for instant comps.")
        else:
            matches = pricebook.lookup(book, query, required=serial)
            summary = pricebook.summarize(matches)
            if summary["n"] == 0:
                st.caption("No matches in the price book for this card.")
            else:
                stat = st.columns(3)
                stat[0].metric("Sales", summary["n"])
                stat[1].metric("Range", f"${summary['low']:,.0f}–${summary['high']:,.0f}")
                stat[2].metric("Median", f"${summary['median']:,.0f}")
                with st.expander(f"Matched sales ({summary['n']})"):
                    st.dataframe(
                        [
                            {
                                "Card": entry.name,
                                "Price": f"${entry.price:,.2f}",
                                "Date": entry.date,
                                "Match": f"{score:.0%}",
                            }
                            for entry, score in matches
                        ],
                        hide_index=True,
                        width="stretch",
                    )

    with ebay_column:
        st.markdown("**eBay sold**")
        secrets = getattr(st, "secrets", None)
        if ebay_api.is_configured(secrets):
            try:
                sales = ebay_api.sold_search(query, secrets)
            except ebay_api.EbayNotEnabledError as exc:
                st.warning(str(exc), icon="🔒")
            except Exception as exc:
                st.error(f"eBay lookup failed: {exc}")
            else:
                if not sales:
                    st.caption("No sold matches from eBay.")
                else:
                    prices = [sale["price"] for sale in sales]
                    stat = st.columns(2)
                    stat[0].metric("Sales", len(prices))
                    stat[1].metric("Range", f"${min(prices):,.0f}–${max(prices):,.0f}")
                    with st.expander(f"eBay sales ({len(sales)})"):
                        st.dataframe(sales, hide_index=True, width="stretch")
        else:
            st.caption(
                "Live eBay needs Marketplace Insights keys (apply at "
                "developer.ebay.com, add to secrets.toml). Until then, the "
                "one-click sold-search link below is the fast path."
            )

    return summary

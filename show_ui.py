"""The floor sheet: build it before the show, read it during."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import comps
import comps_ui
import floor
import pricebook
import store

EDITABLE = [
    "title", "serial", "cost_basis", "comp_low", "comp_high", "comp_n",
    "floor_override", "airtime_seconds", "notes",
]
COMPUTED = ["Break-even", "Floor", "Comps"]

CONFIDENCE_LABEL = {
    "none": "⚠️ none",
    "single": "⚠️ n=1",
    "wide": "⚠️ wide",
    "ok": "ok",
}


def fee_model(show: dict) -> floor.FeeModel:
    return floor.FeeModel(
        commission_pct=float(show.get("commission_pct") or floor.DEFAULT_COMMISSION_PCT),
        payment_pct=float(show.get("payment_pct") or floor.DEFAULT_PAYMENT_PCT),
        payment_flat=float(show.get("payment_flat") or floor.DEFAULT_PAYMENT_FLAT),
    )


def pick_show(key: str) -> dict | None:
    """Show selector shared by both tabs."""
    shows = store.list_shows()
    if not shows:
        return None
    labels = {f"{show['name']} (#{show['id']})": show for show in shows}
    chosen = st.selectbox("Show", list(labels), key=key, label_visibility="collapsed")
    return labels[chosen]


def decorate(lots: list[dict], fees: floor.FeeModel, comp_floor_pct: float) -> pd.DataFrame:
    """Add the computed columns that make the sheet readable at a glance."""
    rows = []
    for lot in lots:
        cost = float(lot.get("cost_basis") or 0.0)
        rows.append(
            {
                "id": lot.get("id"),
                **{field: lot.get(field) for field in EDITABLE},
                "Break-even": round(floor.break_even(cost, fees), 2),
                "Floor": round(floor.effective_floor(lot, fees, comp_floor_pct), 2),
                "Comps": CONFIDENCE_LABEL[
                    floor.comp_confidence(lot.get("comp_n"), lot.get("comp_low"), lot.get("comp_high"))
                ],
                "comp_url": lot.get("comp_url"),
                "status": lot.get("status") or "pending",
                "sold_price": lot.get("sold_price"),
            }
        )
    return pd.DataFrame(rows)


# --- Prep -------------------------------------------------------------------


def render_prep() -> None:
    st.caption(
        "Set every floor before you go live. Mid-auction is the worst possible "
        "moment to work out what a card is worth."
    )

    creator, picker = st.columns([2, 3])
    with creator:
        new_name = st.text_input("New show name", placeholder="Tuesday Night Rips")
        if st.button("Create show", disabled=not new_name, width="stretch"):
            store.create_show(new_name)
            st.rerun()

    with picker:
        show = pick_show("prep_show")

    if not show:
        st.info("Create a show to start building a sheet.", icon="📋")
        return

    fees = fee_model(show)
    comp_floor_pct = float(show.get("comp_floor_pct") or floor.DEFAULT_COMP_FLOOR_PCT)

    with st.expander("Fees and floor rule"):
        st.caption(
            "Defaults reflect Whatnot commission plus payment processing. Rates "
            "change and vary — check these against your own payouts."
        )
        fee_columns = st.columns(4)
        commission = fee_columns[0].number_input(
            "Commission %", value=float(show.get("commission_pct") or 8.0), step=0.1
        )
        payment = fee_columns[1].number_input(
            "Payment %", value=float(show.get("payment_pct") or 2.9), step=0.1
        )
        flat = fee_columns[2].number_input(
            "Flat fee $", value=float(show.get("payment_flat") or 0.30), step=0.05
        )
        floor_pct = fee_columns[3].number_input(
            "Floor as % of low comp", value=comp_floor_pct, step=5.0,
            help="Floor is the higher of this and break-even, so a cheap card "
            "with an expensive comp can't go for pennies.",
        )
        if (commission, payment, flat, floor_pct) != (
            show.get("commission_pct"), show.get("payment_pct"),
            show.get("payment_flat"), comp_floor_pct,
        ):
            if st.button("Save fees"):
                store.update_show(
                    show["id"], commission_pct=commission, payment_pct=payment,
                    payment_flat=flat, comp_floor_pct=floor_pct,
                )
                st.rerun()

    lots = store.list_lots(show["id"])

    # Pull cards straight from what you already scanned.
    scans = store.list_scans(limit=200)
    if scans:
        with st.expander(f"Add from scan history ({len(scans)} scanned)"):
            options = {
                f"{row['cert_number']} · "
                + " ".join(
                    part for part in [row["year"], row["brand"], row["variety"], row["subject"]] if part
                ): row
                for row in scans
            }
            picked = st.multiselect("Cards", list(options), label_visibility="collapsed")
            if st.button("Add to sheet", disabled=not picked):
                book = comps_ui.current_book()
                filled = 0
                for label in picked:
                    row = options[label]
                    cert = {
                        "subject": row["subject"], "year": row["year"], "brand": row["brand"],
                        "variety": row["variety"], "attributes": row["attributes"],
                    }
                    serial = comps.find_serial(row["attributes"], row["variety"])
                    fields = dict(
                        cert_number=row["cert_number"],
                        title=label.split(" · ", 1)[-1],
                        serial=serial,
                        comp_url=comps.build_ebay_sold_url(cert),
                    )
                    # Price book fills the comps the moment the lot is created.
                    if not book.is_empty:
                        matches = pricebook.lookup(
                            book, pricebook.query_for_cert(cert, serial), required=serial
                        )
                        summary = pricebook.summarize(matches)
                        if summary["n"]:
                            fields.update(
                                comp_low=summary["low"], comp_high=summary["high"],
                                comp_n=summary["n"], comp_source="cardladder",
                            )
                            filled += 1
                    store.add_lot(show["id"], **fields)
                if filled:
                    st.toast(f"Comps auto-filled from price book for {filled} lot(s)")
                st.rerun()

    if st.button("Add blank lot"):
        store.add_lot(show["id"], title="")
        st.rerun()

    if not lots:
        st.info("No lots yet. Add from scan history or start a blank lot.", icon="🎴")
        return

    summary = floor.show_summary(lots, fees, comp_floor_pct)
    metrics = st.columns(5)
    metrics[0].metric("Lots", summary["lots"])
    metrics[1].metric("Cost at risk", f"${summary['total_cost']:,.0f}")
    metrics[2].metric("Floor value", f"${summary['total_floor']:,.0f}")
    metrics[3].metric("Est. runtime", floor.format_runtime(summary["runtime_seconds"]))
    metrics[4].metric(
        "Floor $/hour", f"${summary['floor_per_hour']:,.0f}",
        help="Airtime is the scarce input on a live show — a $5 card costs the "
        "same 45 seconds as a $500 one.",
    )

    st.caption("Edit inline. Row order is the run of show — reorder before saving.")
    edited = st.data_editor(
        decorate(lots, fees, comp_floor_pct),
        key="lot_editor",
        num_rows="dynamic",
        width="stretch",
        hide_index=True,
        disabled=["id", "comp_url", "status", "sold_price", *COMPUTED],
        column_config={
            "id": None,
            "comp_url": st.column_config.LinkColumn("Solds", display_text="eBay ↗"),
            "title": st.column_config.TextColumn("Card", width="large"),
            "serial": st.column_config.TextColumn("Serial", width="small"),
            "cost_basis": st.column_config.NumberColumn("Cost", format="$%.2f"),
            "comp_low": st.column_config.NumberColumn("Comp low", format="$%.2f"),
            "comp_high": st.column_config.NumberColumn("Comp high", format="$%.2f"),
            "comp_n": st.column_config.NumberColumn("n", width="small"),
            "floor_override": st.column_config.NumberColumn("Floor override", format="$%.2f"),
            "airtime_seconds": st.column_config.NumberColumn("Sec", width="small"),
            "Break-even": st.column_config.NumberColumn("Break-even", format="$%.2f"),
            "Floor": st.column_config.NumberColumn("FLOOR", format="$%.2f"),
        },
    )

    actions = st.columns([2, 2, 4])
    if actions[0].button("Save sheet", type="primary", width="stretch"):
        store.save_lots(show["id"], edited.to_dict("records"))
        st.success("Saved.")
        st.rerun()

    actions[1].download_button(
        "Download sheet",
        data=decorate(lots, fees, comp_floor_pct).to_csv(index=False),
        file_name=f"floor-sheet-{show['name'].replace(' ', '-').lower()}.csv",
        mime="text/csv",
        width="stretch",
    )

    thin = [
        lot for lot in lots
        if floor.comp_confidence(lot.get("comp_n"), lot.get("comp_low"), lot.get("comp_high"))
        in ("none", "single")
    ]
    if thin:
        st.warning(
            f"{len(thin)} lot(s) priced off no comps or a single sale. One sale is "
            "a data point, not a price — set those floors conservatively.",
            icon="⚠️",
        )


# --- Live -------------------------------------------------------------------


def render_live() -> None:
    show = pick_show("live_show")
    if not show:
        st.info("No shows yet — build a sheet first.", icon="📋")
        return

    lots = store.list_lots(show["id"])
    if not lots:
        st.info("This show has no lots.", icon="🎴")
        return

    fees = fee_model(show)
    comp_floor_pct = float(show.get("comp_floor_pct") or floor.DEFAULT_COMP_FLOOR_PCT)

    index_key = f"live_index_{show['id']}"
    index = min(st.session_state.get(index_key, 0), len(lots) - 1)
    lot = lots[index]

    cost = float(lot.get("cost_basis") or 0.0)
    floor_price = floor.effective_floor(lot, fees, comp_floor_pct)

    nav = st.columns(2)
    if nav[0].button("← Prev", disabled=index == 0, width="stretch"):
        st.session_state[index_key] = index - 1
        st.rerun()
    if nav[1].button("Next →", disabled=index >= len(lots) - 1, width="stretch"):
        st.session_state[index_key] = index + 1
        st.rerun()
    st.progress((index + 1) / len(lots), text=f"Lot {index + 1} of {len(lots)}")

    st.subheader(lot.get("title") or f"Lot {index + 1}")
    if lot.get("serial"):
        st.caption(f"Serial {lot['serial']}")

    # Phone-first: the floor is the whole point, so it gets the whole width.
    st.markdown(
        f"<div style='text-align:center; padding:0.2em 0;'>"
        f"<div style='font-size:0.9em; opacity:0.7;'>FLOOR</div>"
        f"<div style='font-size:3.4em; font-weight:800; line-height:1.1;'>"
        f"${floor_price:,.0f}</div></div>",
        unsafe_allow_html=True,
    )

    confidence = floor.comp_confidence(
        lot.get("comp_n"), lot.get("comp_low"), lot.get("comp_high")
    )
    comp_low = float(lot.get("comp_low") or 0)
    comp_high = float(lot.get("comp_high") or 0)
    comp_text = f"${comp_low:,.0f}" + (f"–${comp_high:,.0f}" if comp_high > comp_low else "")
    headline = st.columns(3)
    headline[0].metric("Break-even", f"${floor.break_even(cost, fees):,.0f}")
    headline[1].metric("Cost", f"${cost:,.0f}")
    headline[2].metric("Comp", comp_text or "—", help=f"Confidence: {confidence}")

    if confidence in ("none", "single"):
        st.warning(
            "Comp is a single sale or none at all. Treat the floor as the whole "
            "decision — there is no range to lean on.",
            icon="⚠️",
        )

    bid = st.number_input(
        "Current bid", min_value=0.0, step=5.0, key=f"bid_{show['id']}_{lot['id']}"
    )
    verdict = floor.bid_verdict(bid, floor_price, cost, fees)

    if verdict["state"] == "waiting":
        st.info(f"Need **${floor_price:,.2f}** to clear the floor.", icon="⏳")
    elif verdict["state"] == "losing":
        st.error(
            f"**LOSING MONEY** — nets ${verdict['net']:,.2f} against ${cost:,.2f} cost. "
            f"Break-even is ${verdict['break_even']:,.2f}.",
            icon="🛑",
        )
    elif verdict["state"] == "under_floor":
        st.warning(
            f"**UNDER FLOOR** by ${verdict['to_floor']:,.2f} — profitable "
            f"(+${verdict['profit']:,.2f}) but below what you set.",
            icon="⚠️",
        )
    else:
        st.success(
            f"**CLEAR** — nets ${verdict['net']:,.2f}, profit ${verdict['profit']:,.2f}.",
            icon="✅",
        )

    if lot.get("comp_url"):
        st.link_button("Check solds ↗", lot["comp_url"])

    sold_columns = st.columns([2, 2, 4])
    if sold_columns[0].button("Mark sold", type="primary", width="stretch"):
        store.update_lot(lot["id"], status="sold", sold_price=bid)
        if index < len(lots) - 1:
            st.session_state[index_key] = index + 1
        st.rerun()
    if sold_columns[1].button("Mark passed", width="stretch"):
        store.update_lot(lot["id"], status="passed")
        if index < len(lots) - 1:
            st.session_state[index_key] = index + 1
        st.rerun()

    if lot.get("status") != "pending":
        st.caption(f"Marked **{lot['status']}**" + (
            f" at ${float(lot['sold_price'] or 0):,.2f}" if lot.get("sold_price") else ""
        ))

    st.divider()
    summary = floor.show_summary(lots, fees, comp_floor_pct)
    running = st.columns(4)
    running[0].metric("Sold", f"{summary['sold_count']} / {summary['lots']}")
    running[1].metric("Gross", f"${summary['realized']:,.2f}")
    running[2].metric("Net after fees", f"${summary['realized_net']:,.2f}")
    running[3].metric("Profit", f"${summary['realized_profit']:,.2f}")

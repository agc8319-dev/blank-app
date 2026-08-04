"""Whatnot Snap-Value — instant graded-card buy/pass decisions.

Workflow: screenshot the Whatnot stream → share/upload it here → the app reads
the slab label, pulls market value, and flashes your max bid (default 70% of
market) in seconds. Raw cards trigger a loud DON'T-BUY alarm.
"""

import streamlit as st

from card_id import identify_card
from pricing import get_estimate, psa_cert_link, sold_links

st.set_page_config(page_title="Whatnot Snap-Value", page_icon="⚡", layout="centered")

# ---------------------------------------------------------------- secrets/config


def _secret(name: str) -> str:
    try:
        return st.secrets.get(name, "")
    except Exception:  # no secrets.toml present
        return ""


with st.sidebar:
    st.header("⚙️ Settings")
    target_pct = st.slider("Target % of market value", 40, 100, 70, step=5)
    st.caption("Your max bid = market value × this percentage.")

    with st.expander("API keys", expanded=False):
        anthropic_key = st.text_input(
            "Anthropic API key (required)", value=_secret("ANTHROPIC_API_KEY"), type="password"
        )
        ebay_client_id = st.text_input(
            "eBay client ID", value=_secret("EBAY_CLIENT_ID"), type="password"
        )
        ebay_client_secret = st.text_input(
            "eBay client secret", value=_secret("EBAY_CLIENT_SECRET"), type="password"
        )
        pricecharting_key = st.text_input(
            "PriceCharting API key (optional)", value=_secret("PRICECHARTING_KEY"), type="password"
        )
        st.caption(
            "Keys can also live in `.streamlit/secrets.toml` — see README. "
            "PriceCharting gives true sold-comp values; eBay gives live-listing comps."
        )

st.title("⚡ Whatnot Snap-Value")
st.caption("Screenshot the stream → drop it here → get a buy/pass verdict in seconds.")

# ---------------------------------------------------------------- input

tab_shot, tab_manual = st.tabs(["📸 Screenshot", "⌨️ Type it"])

image_bytes = None
filename = ""
manual_query = ""
manual_graded = True
manual_grader = "PSA"
manual_grade = "9"

with tab_shot:
    upload = st.file_uploader(
        "Whatnot screenshot", type=["png", "jpg", "jpeg", "webp"], label_visibility="collapsed"
    )
    if upload is not None:
        image_bytes, filename = upload.getvalue(), upload.name
        st.image(image_bytes, width=260)

with tab_manual:
    manual_query = st.text_input(
        "Card description", placeholder="1990 Fleer Michael Jordan #26 PSA 9"
    )
    c1, c2, c3 = st.columns(3)
    manual_graded = c1.toggle("Graded slab", value=True)
    manual_grader = c2.selectbox("Grader", ["PSA", "BGS", "SGC", "CGC", "TAG"])
    manual_grade = c3.selectbox("Grade", ["10", "9.5", "9", "8.5", "8", "7", "6 or lower"])

go = st.button("🔍 Value it", type="primary", use_container_width=True)

# ---------------------------------------------------------------- verdict helpers


def flash_banner(text: str, sub: str, color: str) -> None:
    st.markdown(
        f"""
        <div style="background:{color};border-radius:16px;padding:28px 16px;text-align:center;
                    animation:pulse 1s ease-in-out infinite alternate;">
          <div style="font-size:44px;font-weight:800;color:white;line-height:1.1;">{text}</div>
          <div style="font-size:20px;color:rgba(255,255,255,.92);margin-top:6px;">{sub}</div>
        </div>
        <style>@keyframes pulse {{ from {{filter:brightness(1);}} to {{filter:brightness(1.25);}} }}</style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- main flow

if go:
    if image_bytes is None and not manual_query.strip():
        st.warning("Upload a screenshot or type a card description first.")
        st.stop()

    # --- 1. Identify -----------------------------------------------------
    if image_bytes is not None:
        if not anthropic_key:
            st.error("Add your Anthropic API key in the sidebar to use screenshot mode.")
            st.stop()
        with st.spinner("Reading the slab label…"):
            try:
                card = identify_card(image_bytes, filename, anthropic_key)
            except Exception as e:  # noqa: BLE001
                st.error(f"Couldn't identify the card: {e}")
                st.stop()
        if not card.card_found:
            st.warning("No card detected in that screenshot — try a clearer frame.")
            st.stop()
        query = card.search_query()
        is_graded, grader, grade = card.is_graded_slab, card.grader, card.grade
        st.subheader(card.display_name)
        meta = f"**{card.slab_label}**"
        if card.rookie:
            meta += " · 🌟 Rookie"
        if card.category:
            meta += f" · {card.category.upper()}"
        meta += f" · ID confidence: {card.confidence}"
        st.markdown(meta)
        if card.cert_number:
            st.markdown(f"Cert #{card.cert_number} → [verify on grader site]({psa_cert_link(card.cert_number)})")
        if card.notes:
            st.caption(card.notes)
        if card.confidence == "low":
            st.warning("Low-confidence read — double-check the comps before bidding.")
    else:
        query = manual_query.strip()
        is_graded, grader, grade = manual_graded, manual_grader, manual_grade.split()[0]
        if is_graded and grader.lower() not in query.lower():
            query = f"{query} {grader} {grade}"
        st.subheader(query)

    # --- 2. Raw-card alarm ----------------------------------------------
    if not is_graded:
        flash_banner("🚫 RAW CARD", "Not a graded slab — outside your buy criteria. PASS.", "#c62828")
        st.stop()

    # --- 3. Price --------------------------------------------------------
    with st.spinner("Pulling market comps…"):
        est = get_estimate(
            query,
            grader=grader,
            grade=grade,
            ebay_client_id=ebay_client_id,
            ebay_client_secret=ebay_client_secret,
            pricecharting_key=pricecharting_key,
        )

    for err in est.errors:
        st.caption(f"⚠️ {err}")

    links = sold_links(query)

    if est.market_value is None:
        flash_banner("❓ NO COMPS", "No automatic price found — check sold links below.", "#ef6c00")
    else:
        market = est.market_value
        target = market * target_pct / 100

        flash_banner(
            f"MAX BID ${target:,.0f}",
            f"{target_pct}% of ${market:,.0f} market · {est.source}",
            "#2e7d32",
        )

        c1, c2, c3 = st.columns(3)
        c1.metric("Market value", f"${market:,.0f}")
        c2.metric(f"Your {target_pct}% target", f"${target:,.0f}")
        if est.low is not None:
            c3.metric("Cheapest live listing", f"${est.low:,.0f}")

        if est.per_grade:
            with st.expander("Value by grade (PriceCharting sold data)"):
                for label, val in sorted(est.per_grade.items(), key=lambda kv: -kv[1]):
                    st.markdown(f"- **{label}**: ${val:,.2f}")

        if est.comps:
            with st.expander(f"Live eBay comps ({len(est.comps)})"):
                for c in est.comps[:10]:
                    st.markdown(f"- [${c['price']:,.2f} — {c['title']}]({c['url']})")

    st.markdown("**Double-check sold prices:** " + " · ".join(f"[{k}]({v})" for k, v in links.items()))
    st.caption(
        "Estimates are decision support, not gospel — for cards over a few hundred bucks, "
        "eyeball the sold comps before you commit."
    )

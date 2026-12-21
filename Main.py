"""Streamlit entry point. Search never starts a price request or model fit."""

import os
import time
from pathlib import Path

import streamlit as st
from ledger import forecast, market, views

os.environ.setdefault("TF_NUM_INTRAOP_THREADS", "1")
os.environ.setdefault("TF_NUM_INTEROP_THREADS", "1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
st.set_page_config(
    page_title="GE Ledger · OSRS", layout="wide", initial_sidebar_state="collapsed"
)


@st.cache_data(max_entries=128, ttl=market.PRICE_TTL, show_spinner=False)
def fit_snapshot(raw):
    return forecast.analyze(raw)


@st.cache_data(ttl=1800, show_spinner=False)
def items():
    data, stale = market.catalog()
    lookup = {v["name"]: (key, v) for key, v in data.items()}
    return lookup, sorted(lookup, key=str.casefold), stale


def main():
    st.html(Path(__file__).parent / "assets" / "style.css")
    views.header()
    try:
        lookup, names, stale = items()
    except market.Unavailable as exc:
        st.error(str(exc))
        return
    if stale:
        st.caption("Using the last saved item catalog while the Wiki is unavailable.")

    with st.container(key="ticket"):
        st.html('<div class="label">TRADE SETUP</div>')
        selected = st.selectbox(
            "Search items",
            names,
            index=None,
            placeholder="Search the Grand Exchange by item name…",
            label_visibility="collapsed",
        )
        key, item = lookup.get(selected, (None, {}))
        if st.session_state.get("active_id") != key:
            st.session_state.active_id = key
            st.session_state.pop("report", None)
            st.session_state.units = 1
        limit = item.get("limit") or None
        if selected:
            views.selection(item, market.icon(item.get("icon")))
        with st.container(horizontal=True, vertical_alignment="bottom", gap="medium"):
            units = st.number_input(
                "Quantity",
                1,
                limit or 2_147_483_647,
                step=1,
                key="units",
                disabled=not selected,
            )
            target = st.number_input(
                "Target margin (%)", min_value=0.0, value=3.0, step=0.5, format="%.1f"
            )
            clicked = st.button(
                "Analyze", type="primary", width="stretch", disabled=not selected
            )
    if clicked and key:
        st.session_state.pop("report", None)
        try:
            with st.spinner("Checking the price snapshot and fitting the forecast…"):
                raw, saved, old = market.history(key)
                result = fit_snapshot(raw)
                st.session_state.report = result, saved, old
        except (market.Unavailable, forecast.ThinMarket) as exc:
            st.warning(str(exc))
    if "report" in st.session_state:
        result, saved, old = st.session_state.report
        last = result["rows"][-1]["timestamp"]
        now = time.time()
        outdated = (
            old or now - saved >= market.PRICE_TTL or now - last > 3 * result["step"]
        )
        if outdated:
            st.warning(
                "Older snapshot. Check the trade timestamp before relying on this estimate."
            )
        views.report(selected, result, saved, units, target, outdated)
    elif not clicked:
        views.guide(bool(selected))
    st.markdown(
        "Prices & item icons · [OSRS Wiki](https://oldschool.runescape.wiki/w/RuneScape:Real-time_Prices) "
        " / [RuneLite](https://runelite.net/) · [Source code](https://github.com/MarcusBullock22/ge-ledger)"
    )


if __name__ == "__main__":
    main()

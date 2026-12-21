"""The presentation layer never requests market data."""

import base64
import re
from datetime import UTC, datetime
from html import escape

import streamlit as st

from ledger.trading import gp, trade


def show(html):
    """Streamlit sanitizes inline SVG, so render our graphics as embedded images."""

    def embed(match):
        svg = match.group().replace(
            "<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1
        )
        data = base64.b64encode(svg.encode()).decode()
        chart = 'class="plot"' in svg
        css = "plot" if chart else "logo" if 'class="logo"' in svg else "coins"
        alt = "High prices, historical model estimates and volume" if chart else ""
        return f'<img class="{css}" alt="{alt}" src="data:image/svg+xml;base64,{data}">'

    st.html(re.sub(r"<svg .*?</svg>", embed, html, flags=re.DOTALL))


def stamp(seconds):
    return datetime.fromtimestamp(seconds, UTC).strftime("%d %b, %H:%M UTC")


def header():
    # A small stack of coins in front of a decorative price trace.
    coins = ""
    for x, count in [(63, 3), (120, 7), (173, 4)]:
        for i in range(count):
            y = 122 - 10 * i
            coins += f'<path d="M{x - 31} {y}v6a31 12 0 0 0 62 0v-6" fill="#a36b2e" stroke="#f2bd62"/><ellipse cx="{x}" cy="{y}" rx="31" ry="12" fill="#d69a44" stroke="#ffdc8b" stroke-width="2"/>'
        coins += f'<ellipse cx="{x}" cy="{y}" rx="22" ry="7" fill="#b8782a"/><path d="M{x - 10} {y}l10 -5 10 5 -10 5Z" fill="#ffe5a1"/>'
    show(f"""
    <div class="mast"><div class="meta"><svg class="logo" viewBox="0 0 32 32"><path d="M16 1L31 16 16 31 1 16Z" fill="#eac073"/><path d="M16 7L24 16 16 25 8 16Z" fill="#111c29"/><path d="M16 10V22L21 16Z" fill="#eac073"/></svg><b>GE LEDGER</b></div>
    <div class="status">OLD SCHOOL RUNESCAPE</div></div>
    <div class="hero"><div class="label">GRAND EXCHANGE</div>
    <h1>Price &amp; profit analyzer</h1>
    <span>Compare a price forecast with your target after exchange tax.</span>
    <svg viewBox="0 0 240 156" aria-hidden="true"><path d="M2 90L42 51 65 70 108 28 143 44 170 20 198 38 231 8" fill="none" stroke="#4ab89b" stroke-width="3"/><circle cx="231" cy="8" r="5" fill="#87f5ce"/>{coins}</svg></div>
    """)


def selection(item, icon):
    image = '<div class="placeholder">◆</div>'
    if icon:
        data = base64.b64encode(icon).decode()
        image = f'<img src="data:image/png;base64,{data}" alt="Item icon">'
    limit = f"{item['limit']:,}" if item.get("limit") else "Unknown"
    alch = gp(item["highalch"]) if item.get("highalch") else "N/A"
    access = "Members" if item.get("members") else "Free to play"
    show(
        f'<div class="identity">{image}<div><b>{escape(item["name"])}</b><div class="details">{access} &nbsp; · &nbsp; Buy limit {limit} &nbsp; · &nbsp; High alch {alch}</div></div></div>'
    )


def guide(selected):
    show(f"""<div class="guide">
    <div><i>01</i><b>{"Item selected" if selected else "Find an item"}</b><p>Search by name. Check the item icon and buy limit.</p></div>
    <div><i>02</i><b>Set your target</b><p>Enter a quantity and the net percentage you want to earn.</p></div>
    <div><i>03</i><b>Run analysis</b><p>Analyze loads a shared snapshot and estimates the next price.</p></div></div>""")


def plot(result):
    rows = result["rows"]
    prices = [r["avgHighPrice"] for r in rows]
    estimates = result["predicted"]
    volume = [r.get("highPriceVolume") or 0 for r in rows]
    lo, hi = min(prices + estimates), max(prices + estimates)
    delta = max(1, hi - lo)
    dx = 650 / (len(rows) - 1)
    svg = '<svg class="plot" viewBox="0 0 810 260" role="img" aria-label="Average high price, historical model estimates and volume">'
    for i in range(4):
        y = 20 + i * 50
        svg += f'<path d="M135 {y}h650" stroke="#354254"/><text x="126" y="{y + 5}" text-anchor="end" fill="#a0b2c7" font-size="14">{hi - delta * i / 3:,.0f}</text>'
    for i, v in enumerate(volume):
        h = 38 * v / max(1, max(volume))
        svg += f'<rect x="{135 + dx * i}" y="{222 - h}" width="{dx * 0.75}" height="{h}" fill="#526b92"/>'
    for series, color in [(prices, "#71eac7"), (estimates, "#f2be65")]:
        points = " ".join(
            f"{135 + dx * i:.1f},{170 - 150 * (v - lo) / delta:.1f}"
            for i, v in enumerate(series, len(rows) - len(series))
        )
        svg += f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.5"/>'
    return (
        svg
        + f'<text x="135" y="247" fill="#acbccc">{stamp(rows[0]["timestamp"])}</text><text x="785" y="247" text-anchor="end" fill="#acbccc">{stamp(rows[-1]["timestamp"])}</text></svg>'
    )


def report(name, result, saved, units, target, outdated):
    last = result["rows"][-1]
    buy = round(last["avgHighPrice"])
    sell = result["forecast"]
    t = trade(name, buy, sell, units)
    color = "up" if t.net > 0 else "down"
    meets = t.net > 0 and t.margin >= target
    label = "Older data" if outdated else ("Target met" if meets else "Below target")
    step = result["step"]
    period = f"{step // 3600}h" if step % 3600 == 0 else f"{step // 60}m"
    show(f"""<div class="sheet"><div class="meta"><h3>{escape(name)}</h3>
    <span class="badge {"" if outdated else "up" if meets else "down"}">{label} · {t.margin:+.2f}%</span></div>
    <div class="details">Last interval {stamp(last["timestamp"])} · Retrieved {stamp(saved)}</div>
    <div class="metrics">
    <div><div class="micro">LAST HIGH AVG</div><strong>{gp(buy)}</strong></div>
    <div><div class="micro">NEXT {period.upper()} ESTIMATE</div><strong>{gp(sell)}</strong></div>
    <div><div class="micro">NET PER ITEM</div><strong class="{color}">{gp(t.net)}</strong></div>
    <div><div class="micro">NET FOR {units:,}</div><strong class="{color}">{gp(t.total)}</strong></div></div>
    <div class="details">Cost {gp(units * buy)} &nbsp; · &nbsp; Estimated GE tax {gp(t.tax * units)} &nbsp; · &nbsp; Target {target:.1f}%</div>
    <hr class="rule"><div class="legend"><span class="up">● High-side average (GP)</span><span style="color:#efc277">● LSTM backtest</span>■ High-side volume</div>
    {plot(result)}
    <div class="hint">Mean absolute error over {len(result["predicted"])} held-out intervals &nbsp; · &nbsp; LSTM {gp(round(result["mae"]))} &nbsp; · &nbsp; Last-price baseline {gp(round(result["baseline"]))}</div>
    <div class="hint">Mean squared error {result["mse"]:,.0f} GP² · Latest high-side volume {last.get("highPriceVolume") or 0:,}</div></div>""")
    if result["mae"] >= result["baseline"]:
        st.caption(
            "The last-price baseline was at least as accurate as the LSTM on this sample."
        )
    st.caption(
        "This estimate uses the latest observed high-side average as the entry price. Actual fills can differ. Analyze again to check for a newer snapshot."
    )

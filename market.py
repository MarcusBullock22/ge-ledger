"""Small shared, on-demand cache. No background jobs or catalog-wide price scans."""

import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

import requests

DAY = 86400
API = "https://prices.runescape.wiki/api/v2/osrs/"
AGENT = "RuneScapeItemMercher/2.0 (https://github.com/MarcusBullock22/ge-ledger)"
DB = Path(
    os.environ.get("MERCH_DB", Path.home() / ".cache" / "mercher" / "wiki.sqlite3")
)
PRICE_TTL = max(3600, int(os.environ.get("MERCH_PRICE_HOURS", "1")) * 3600)


class Unavailable(Exception):
    """A safe message for the app when no usable data is available."""


def cached(key, ttl, load):
    """A short lease prevents identical concurrent downloads across local workers."""
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=10, isolation_level=None)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
            key TEXT PRIMARY KEY, value BLOB, saved REAL DEFAULT 0, retry REAL DEFAULT 0)""")
        for _ in range(80):
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            db.execute("INSERT OR IGNORE INTO snapshots(key) VALUES (?)", (key,))
            value, saved, retry = db.execute(
                "SELECT value, saved, retry FROM snapshots WHERE key=?", (key,)
            ).fetchone()
            if value is not None and now - saved < ttl:
                db.commit()
                return value, saved, False
            if retry <= now:
                db.execute("UPDATE snapshots SET retry=? WHERE key=?", (now + 60, key))
                db.commit()
                break
            db.commit()
            if value is not None:
                return value, saved, True
            if retry - now > 60:
                raise Unavailable("The Wiki is unavailable. Please try again later.")
            time.sleep(0.15)
        else:
            raise Unavailable("A refresh is in progress. Try again shortly.")
        try:
            fresh = load()
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            # Cool down failed requests, including a server-specified Retry-After.
            response = getattr(exc, "response", None)
            delay = (
                response.headers.get("Retry-After", "") if response is not None else ""
            )
            cooldown = max(900, int(delay) if delay.isdigit() else 0)
            db.execute(
                "UPDATE snapshots SET retry=? WHERE key=?",
                (time.time() + cooldown, key),
            )
            if value is None:
                raise Unavailable("No cached data available. Try again later.") from exc
            return value, saved, True
        saved = time.time()
        db.execute(
            "UPDATE snapshots SET value=?, saved=?, retry=0 WHERE key=?",
            (fresh, saved, key),
        )
        return fresh, saved, False


# Bound cold-cache bursts even when different visitors pick different items.
_gate = threading.Lock()
_next_call = 0.0


def get(url, **params):
    global _next_call
    with _gate:
        now = time.monotonic()
        delay = _next_call - now
        if delay > 2:
            raise requests.RequestException("Upstream cooldown")
        if delay > 0:
            time.sleep(delay)
        _next_call = time.monotonic() + 0.75
    r = requests.get(url, params=params, timeout=(4, 9), headers={"User-Agent": AGENT})
    if r.status_code == 429:
        retry = r.headers.get("Retry-After", "")
        with _gate:
            _next_call = max(
                _next_call,
                time.monotonic() + max(900, int(retry) if retry.isdigit() else 0),
            )
    r.raise_for_status()
    return r


def catalog():
    def load():
        rows = get(API + "mapping").json()
        items = {
            int(r["id"]): {
                k: r.get(k) for k in ("name", "icon", "limit", "members", "highalch")
            }
            for r in rows
            if r.get("name")
        }
        if not items:
            raise ValueError("Empty catalog")
        return json.dumps(items).encode()

    data, _, stale = cached("catalog-v2", DAY * 7, load)
    return json.loads(data), stale


def history(item_id):
    def load():
        payload = get(API + "timeseries", id=int(item_id), lookback="7d").json()
        if (
            payload["itemId"] != int(item_id)
            or not isinstance(payload["data"], list)
            or not isinstance(payload["timestep"], int)
            or payload["timestep"] <= 0
        ):
            raise ValueError("Unexpected data")
        # Empty histories are cached too, so thinly traded items do not cause retries.
        for row in payload["data"]:
            if not isinstance(row["timestamp"], int) or "avgHighPrice" not in row:
                raise ValueError("Bad price row")
        return json.dumps(payload).encode()

    return cached(f"history-v2-{int(item_id)}", PRICE_TTL, load)


def icon(filename):
    if not filename:
        return None

    def load():
        url = "https://oldschool.runescape.wiki/images/" + quote(
            filename.replace(" ", "_"), safe=""
        )
        data = get(url).content
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 500000:
            raise ValueError("Unexpected image")
        return data

    try:
        return cached("icon-" + filename, 30 * DAY, load)[0]
    except Unavailable:
        return None

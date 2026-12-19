# GE Ledger · RuneScape Item Mercher

[Open the Streamlit app](https://ge-ledger.streamlit.app/)

Search for an Old School RuneScape item, choose the quantity and target margin, then press **Analyze**. The app compares a one-interval LSTM forecast with a recent high-side average and shows the estimated profit or loss after Grand Exchange tax.

## Run locally

Use Python 3.12. From the repository root, run the following in an activated virtual environment.

```sh
python -m pip install -r requirements.txt
python -m streamlit run Main.py
```

For an existing Streamlit deployment, keep the entry point at `Main.py`. Commit the entire folder together, including the stylesheet and requirements. Use Python 3.12 for the tested TensorFlow build. No API keys are needed.

## How requests work

| Resource | Trigger | Reuse period |
| --- | --- | --- |
| Item catalog | First page load after expiry | 7 days |
| Item PNG | Selecting an item with an available icon | 30 days per icon |
| Price history | Analyze on a missing or expired item | 1 hour per item |
| LSTM results | Analyze with a new snapshot | Same lifetime as prices, up to 128 snapshots per process |

The catalog and prices come from the [OSRS Wiki and RuneLite real-time prices API](https://oldschool.runescape.wiki/w/RuneScape:Real-time_Prices). The app uses a descriptive User-Agent and the v2 mapping and timeseries endpoints. Item artwork comes from the OSRS Wiki and belongs to its respective rights holders, including Jagex.

Typing, changing a margin, or changing quantity does not start a price download. On first selection an icon may be downloaded. Adjustments reuse the active result. Selecting a different item clears that result. Analyze checks the cache again, without forcing an upstream refresh. There is no background polling, bulk item crawl or scheduled model training.

SQLite stores snapshots in `~/.cache/mercher/wiki.sqlite3` by default. Sessions sharing that file reuse the same results. A short database lease coalesces simultaneous misses. A process-wide gate spaces cold requests, pauses on HTTP 429, and saves the last successful response when a refresh fails. The UI labels stale results and shows the last traded bucket and retrieval time in UTC. Requests that fail have a 15-minute minimum cooldown.

### Storage and refresh options

- Set `MERCH_DB` to a writable path on a persistent local volume to keep the cache across host replacements. A temporary host can lose the database during a reboot or redeploy. Separate replicas with separate disks have independent caches.
- Set `MERCH_PRICE_HOURS=6` for six-hour snapshots or `168` for weekly snapshots. Restart the app after changing environment variables. One hour is the minimum and the default. Weekly prices are usually too old for a short-term forecast.
- The seven-day history window is independent of the refresh schedule. The chart uses the interval returned by the API. An idle app sends no scheduled requests.

## Interpreting a forecast

The model uses the latest continuous run of high-side averages and volumes, lagged prices, and return volatility. It needs 67 consecutive populated buckets. Gaps can prevent forecasts on thinly traded items. Historical estimates use a chronological 80/20 split and training-only feature ranges. The latest ten observations produce a separate forecast for the next interval. The chart compares historical predictions with observed prices and reports error against a last-observation baseline. The first fit can take several seconds.

The displayed cost assumes entry at the last high-side average. It is not a live offer. Net profit is quantity times the estimated sale price minus per-item tax and purchase price. The target is a comparison against this net return. It does not change the forecast. Losses remain negative. Estimates exclude slippage, execution delays and other costs.

See [GE tax rules](https://oldschool.runescape.wiki/w/Grand_Exchange) and [tax-exempt items](https://oldschool.runescape.wiki/w/Category:Items_exempt_from_Grand_Exchange_tax). Review the exemption names in trading.py when the game changes.

## Maintenance

| File | Responsibility |
| --- | --- |
| Main.py | Search, session state, Analyze button and result cache |
| market.py | Wiki client, request throttling, SQLite storage and failure handling |
| forecast.py | Feature preparation, LSTM training and evaluation |
| trading.py | GP formatting, tax, return and profit math |
| views.py and style.css | Header, icons, chart, result layout and responsive theme |
| test_mercher.py | Offline regression tests with mocked market data |

Run `python -m unittest discover -s . -v` from the repository root. Keep the Streamlit version pinned until the responsive styles have been checked against changes in widget markup.

"""Estimate the next high-side average from completed Wiki price buckets."""

import json
import threading

import numpy as np

LOCK = threading.Lock()
WINDOW = 10


class ThinMarket(Exception):
    pass


def prepare(raw):
    payload = json.loads(raw)
    step = payload["timestep"]
    rows = sorted(
        (r for r in payload["data"] if r.get("avgHighPrice") and r["avgHighPrice"] > 0),
        key=lambda r: r["timestamp"],
    )
    # Never pass off a gap in trading as one interval of price movement.
    series = []
    for r in rows:
        if series and r["timestamp"] != series[-1]["timestamp"] + step:
            series = []
        series.append(r)
    if len(series) < 67:
        raise ThinMarket(
            "Too few consecutive traded intervals for a reliable model fit. Try a more actively traded item."
        )
    prices = np.array([r["avgHighPrice"] for r in series])
    volume = np.array([r.get("highPriceVolume") or 0 for r in series])
    returns = np.diff(prices) / prices[:-1]
    volatility = np.std(np.lib.stride_tricks.sliding_window_view(returns, 7), axis=1)
    features = np.column_stack(
        [prices[7:], volume[7:], prices[6:-1], prices[:-7], volatility]
    )
    split = int((len(features) - WINDOW) * 0.8)
    # Fit the scale on the chronological training partition only.
    train = features[: split + WINDOW]
    bottom = train.min(axis=0)
    span = np.maximum(np.ptp(train, axis=0), 1e-8)
    scaled = ((features - bottom) / span).astype("float32")
    x = np.array([scaled[i - WINDOW : i] for i in range(WINDOW, len(scaled) + 1)])
    return series, step, x, scaled[WINDOW:, 0], split, bottom[0], span[0]


def analyze(raw):
    rows, step, x, y, split, offset, width = prepare(raw)
    # One fit at a time on small Streamlit hosts. Only numbers leave this function.
    with LOCK:
        import tensorflow as tf

        tf.keras.backend.clear_session()
        tf.keras.utils.set_random_seed(42)
        model = tf.keras.Sequential(
            [
                tf.keras.Input(shape=(WINDOW, 5)),
                tf.keras.layers.LSTM(32, return_sequences=True),
                tf.keras.layers.LSTM(16),
                tf.keras.layers.Dense(1),
            ]
        )
        model.compile(optimizer="adam", loss="mse")
        for _ in range(20):
            for start in range(0, split, 32):
                end = min(start + 32, split)
                model.train_on_batch(x[start:end], y[start:end, None])
        # The last window includes the newest observation. It has no known target.
        estimates = model(x[split:], training=False).numpy().ravel() * width + offset
    if not np.isfinite(estimates).all() or estimates[-1] < 1:
        raise ThinMarket("The forecast is unstable for this series. Try another item.")
    actual = np.array([r["avgHighPrice"] for r in rows])
    n = len(estimates) - 1
    errors = estimates[:-1] - actual[-n:]
    return {
        "rows": rows,
        "step": step,
        "forecast": round(float(estimates[-1])),
        "predicted": estimates[:-1].tolist(),
        "mse": float(np.mean(errors**2)),
        "mae": float(np.mean(abs(errors))),
        "baseline": float(np.mean(abs(np.diff(actual[-n - 1 :])))),
    }

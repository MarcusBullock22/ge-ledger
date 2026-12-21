"""Run with python -m unittest -v. Tests do not contact the Wiki."""

import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from ledger import market
from ledger.trading import gp, trade


class MarketTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = patch.object(market, "DB", Path(directory.name) / "test.sqlite3")
        path.start()
        self.addCleanup(path.stop)

    def test_shared(self):
        def download():
            time.sleep(0.04)
            return b"data"

        fetch = Mock(side_effect=download)
        with ThreadPoolExecutor(6) as pool:
            results = list(
                pool.map(lambda _: market.cached("same", 3600, fetch)[0], range(6))
            )
        self.assertEqual(results, [b"data"] * 6)
        self.assertEqual(fetch.call_count, 1)

    def test_expiry_and_failure(self):
        load = Mock(side_effect=[b"first", b"second", ValueError("down")])
        for when, expected, stale in [
            (0, b"first", False),
            (3599, b"first", False),
            (3601, b"second", False),
            (7202, b"second", True),
            (7203, b"second", True),
        ]:
            with patch("ledger.market.time.time", return_value=100000 + when):
                value, _, outdated = market.cached("item", 3600, load)
            self.assertEqual((value, outdated), (expected, stale))
        self.assertEqual(load.call_count, 3)

    def test_rate_limit_applies_to_other_items(self):
        response = Mock(status_code=429, headers={"Retry-After": "1000"})
        response.raise_for_status.side_effect = market.requests.HTTPError(
            response=response
        )
        with (
            patch.object(market, "_next_call", 0),
            patch("ledger.market.requests.get", return_value=response) as req,
        ):
            for key in [1, 2]:
                with self.assertRaises(market.Unavailable):
                    market.history(key)
            self.assertEqual(req.call_count, 1)

    def test_future_window_and_training_scale(self):
        import json

        from ledger.forecast import prepare

        rows = [
            {"timestamp": i * 3600, "avgHighPrice": 100 + i, "highPriceVolume": 100}
            for i in range(90)
        ]
        raw = json.dumps({"data": rows, "timestep": 3600})
        _, _, x, y, _, bottom, span = prepare(raw)
        self.assertEqual(len(x), len(y) + 1)
        self.assertAlmostEqual(float(x[-1, -1, 0] * span + bottom), 189, places=4)
        self.assertGreater(y[-1], 1)

    def test_tax_and_loss(self):
        self.assertEqual(trade("Whip", 1000, 1000, 10).total, -200)
        self.assertEqual(trade("Whip", 1, 49, 1).tax, 0)
        self.assertEqual(trade("Whip", 1, 50, 1).tax, 1)
        self.assertEqual(trade("Bow", 1, 1_000_000_000, 1).tax, 5_000_000)
        self.assertEqual(trade("Hammer", 1, 999, 1).tax, 0)
        self.assertEqual(gp(-1234567), "-1,234,567 GP")

    def test_app_flow(self):
        from streamlit import cache_data

        cache_data.clear()
        data = [
            {"name": "Whip", "id": 1, "limit": 70},
            {"name": "Bow", "id": 2, "limit": 8},
        ]
        now = int(time.time())
        result = {
            "rows": [{"timestamp": now, "avgHighPrice": 1000, "highPriceVolume": 50}]
            * 2,
            "step": 3600,
            "predicted": [1001],
            "forecast": 1100,
            "mae": 2,
            "mse": 4,
            "baseline": 3,
        }
        with (
            patch("ledger.market.get") as get,
            patch("ledger.forecast.analyze", return_value=result) as fit,
        ):
            get.return_value.json.side_effect = [
                data,
                {"itemId": 1, "timestep": 3600, "data": result["rows"]},
            ]
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "Main.py")).run()
            self.assertFalse(app.exception)
            self.assertIsNone(app.selectbox[0].value)
            self.assertTrue(app.button[0].disabled)
            app.selectbox[0].select("Whip").run()
            self.assertEqual(get.call_count, 1)
            fit.assert_not_called()
            app.button[0].click().run()
            app.number_input[0].set_value(40).run()
            app.number_input[1].set_value(4.0).run()
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertEqual(get.call_count, 2)
            self.assertEqual(fit.call_count, 1)
            self.assertIn("report", app.session_state)
            app.selectbox[0].select("Bow").run()
            self.assertNotIn("report", app.session_state)
            self.assertEqual(app.number_input[0].value, 1)
            self.assertEqual(get.call_count, 2)
        cache_data.clear()

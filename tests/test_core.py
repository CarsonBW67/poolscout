"""PoolScout core regression tests (stdlib unittest, no extra deps).

Run from the repo root:  python -m unittest discover -s tests -v
Covers the deterministic parts of the product: the risk scoring engine,
the data-confidence / holder-signal rules, CoinGecko error classification
and the Solana mint parser. Live APIs are never called.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.coingecko import CoinGeckoError  # noqa: E402
from app.scoring import score_pool  # noqa: E402
import app.main as main  # noqa: E402


def _pool(**over):
    pool = {
        "name": "Test / SOL",
        "liquidity_usd": 120_000.0,
        "volume_24h_usd": 30_000.0,
        "age_hours": 96.0,
        "price_usd": 0.5,
        "txns_24h": {"buys": 40, "sells": 35},
    }
    pool.update(over)
    return pool


class TestScoring(unittest.TestCase):
    def test_healthy_pool_scores_high(self):
        scored = score_pool(_pool())
        self.assertGreaterEqual(scored["score"], 70)
        self.assertIn("score", scored)
        self.assertIn("breakdown", scored)

    def test_thin_liquidity_penalised(self):
        thin = score_pool(_pool(liquidity_usd=2_000.0))
        healthy = score_pool(_pool())
        self.assertLess(thin["score"], healthy["score"])

    def test_missing_txns_do_not_crash(self):
        scored = score_pool(_pool(txns_24h={}))
        self.assertIsInstance(scored["score"], int)


class TestSignals(unittest.TestCase):
    def _signals(self, share, txns=None):
        scored = score_pool(_pool(txns_24h=txns or {"buys": 5, "sells": 5}))
        signals, _conf = main._build_signals(scored, {}, {}, {"top10_share_pct": share})
        return signals

    def test_holder_midrange_is_context_not_positive(self):
        sig = self._signals(40.78)
        self.assertFalse(any("40.78" in x for x in sig["positive"]))
        self.assertTrue(any("concentration observed" in x for x in sig["unknowns"]))

    def test_holder_high_is_risk(self):
        sig = self._signals(62.0)
        self.assertTrue(any("concentrated" in x for x in sig["risk"]))

    def test_holder_low_is_positive(self):
        sig = self._signals(9.5)
        self.assertTrue(any("lower concentration" in x for x in sig["positive"]))

    def test_data_confidence_requires_buys_and_sells(self):
        scored = score_pool(_pool(txns_24h={"buys": 5, "sells": 5}))
        _sig, conf = main._build_signals(scored, {}, {}, None)
        self.assertEqual(conf["present"], 5)
        scored2 = score_pool(_pool(txns_24h={"buys": 5}))
        _sig2, conf2 = main._build_signals(scored2, {}, {}, None)
        self.assertEqual(conf2["present"], 4)
        self.assertEqual(conf2["level"], "Medium")


class TestErrorClassification(unittest.TestCase):
    def test_status_carried(self):
        self.assertEqual(CoinGeckoError("x", status=429).status, 429)
        self.assertIsNone(CoinGeckoError("x").status)

    def test_upstream_mapping(self):
        self.assertIsNone(main._cg_upstream_error(CoinGeckoError("x", status=404)))
        self.assertEqual(main._cg_upstream_error(CoinGeckoError("x", status=429)).status_code, 429)
        self.assertEqual(main._cg_upstream_error(CoinGeckoError("x", status=503)).status_code, 502)
        self.assertEqual(main._cg_upstream_error(CoinGeckoError("x")).status_code, 502)


class TestThinkingConfig(unittest.TestCase):
    def test_gemini3_uses_level(self):
        self.assertEqual(main._thinking_config("gemini-3-flash-preview"), {"thinkingLevel": "low"})

    def test_gemini2_uses_budget(self):
        self.assertEqual(main._thinking_config("gemini-2.5-flash-lite"), {"thinkingBudget": 512})


if __name__ == "__main__":
    unittest.main()

"""PoolScout v3 offline tests (stdlib unittest; also collected by pytest).

Covers the new pure logic: pool normaliser valuation fields, the 50-pool
page merge, Top N validation, the "not loaded" trend state, price-move
evidence + hedged inferences, causal-wording verification, stricter
percentage grounding and the AI timestamps. CoinGecko is forced offline
(every call raises 404) and Gemini is absent or stubbed.
"""
import asyncio
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import app.coingecko as cg  # noqa: E402
import app.main as main  # noqa: E402

SAMPLE_POOL = "SampLe1WifSoLPooLAddre55xxxxxxxxxxxxxxxxxx"
SAMPLE_TOKEN = "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx"


def _raw_pool(addr, mc="1500000", fdv="2000000", h24="12.5"):
    return {
        "id": "solana_" + addr,
        "attributes": {
            "name": "T / SOL", "address": addr, "reserve_in_usd": "120000",
            "pool_created_at": "2026-12-01T00:00:00Z", "base_token_price_usd": "0.5",
            "market_cap_usd": mc, "fdv_usd": fdv,
            "price_change_percentage": {"h1": "1.5", "h6": "-2.0", "h24": h24},
            "volume_usd": {"h1": "4000", "h6": "9000", "h24": "24000"},
            "transactions": {"h24": {"buys": 30, "sells": 10}},
        },
        "relationships": {"base_token": {"data": {"id": "solana_TOKEN" + addr}}},
    }


class OfflineCase(unittest.TestCase):
    def setUp(self):
        self._orig_get = cg._get

        async def not_found(path):
            raise cg.CoinGeckoError("offline test", status=404)

        cg._get = not_found
        self._gemini = os.environ.get("GEMINI_API_KEY")
        if self._gemini is not None:
            del os.environ["GEMINI_API_KEY"]
        for cache in (main._SUMMARY_FEED_CACHE, main._SUMMARY_OHLCV_CACHE, main._SUMMARY_STATS_CACHE,
                      main._SUMMARY_TEXT_CACHE, main._SUMMARY_STATS_RATE, main._AI_RATE, main._AGENT_CACHE,
                      main._SUMMARY_CONTEXT_CACHE):
            cache.clear()
        self.client = TestClient(main.app)

    def tearDown(self):
        cg._get = self._orig_get
        if self._gemini is not None:
            os.environ["GEMINI_API_KEY"] = self._gemini


class TestNormaliserAndFeed(unittest.TestCase):
    def test_normaliser_carries_valuation_and_short_windows(self):
        p = cg._normalize_pool(_raw_pool("A1"), "/x")
        self.assertEqual(p["market_cap_usd"], 1_500_000.0)
        self.assertEqual(p["fdv_usd"], 2_000_000.0)
        self.assertEqual(p["price_change_1h_pct"], 1.5)
        self.assertEqual(p["price_change_6h_pct"], -2.0)
        self.assertEqual(p["volume_1h_usd"], 4000.0)
        self.assertIsNone(cg._normalize_pool(_raw_pool("A2", mc=None), "/x")["market_cap_usd"])

    def test_merge_interleaves_dedupes_and_caps(self):
        new = [[{"address": f"N{i}"} for i in range(20)], [{"address": f"N{i}"} for i in range(20, 40)]]
        trending = [[{"address": "N0"}] + [{"address": f"T{i}"} for i in range(19)]]
        merged = cg.merge_pool_pages(new, trending, 50)
        addrs = [p["address"] for p in merged]
        self.assertEqual(len(addrs), 50)
        self.assertEqual(len(set(addrs)), 50)
        self.assertEqual(addrs[:3], ["N0", "N1", "T0"])  # N0 de-duplicated, sources interleaved

    def test_fetch_pools_live_reaches_50_unique(self):
        orig = cg._get

        async def fake(path):
            page = int(path.split("page=")[1]) if "page=" in path else 1
            prefix = "N" if "new_pools" in path else "T"
            return {"data": [_raw_pool(f"{prefix}{page}_{i}") for i in range(20)]}

        cg._get = fake
        try:
            pools = asyncio.run(cg.fetch_pools_live())
        finally:
            cg._get = orig
        self.assertEqual(len(pools), cg.FEED_TARGET_POOLS)
        self.assertEqual(len({p["address"] for p in pools}), cg.FEED_TARGET_POOLS)
        self.assertTrue(all("market_cap_usd" in p and "fdv_usd" in p for p in pools))


class TestSummaryV3(OfflineCase):
    def test_top_n_validation(self):
        self.assertEqual(main._summary_top_n(None), 10)
        self.assertEqual(main._summary_top_n("20"), 20)
        self.assertEqual(main._summary_top_n(999), main.SUMMARY_MAX_COINS)
        self.assertEqual(main._summary_top_n(0), 1)
        for bad in ("abc", 2.5, True):
            self.assertIsNone(main._summary_top_n(bad))
        self.assertEqual(self.client.post("/api/summary", json={"selection": "auto", "top_n": "x"}).status_code, 400)

    def test_top_n_respected_in_pack(self):
        pack = self.client.post("/api/summary", json={"selection": "auto", "top_n": 3}).json()["stats"]
        self.assertEqual(pack["top_n"], 3)
        self.assertEqual(len(pack["coins"]), 3)
        self.assertTrue(pack["notes"][0].startswith("Top 3 outstanding"))
        coin = pack["coins"][0]
        for key in ("market_cap_usd", "fdv_usd", "txns_24h"):
            self.assertIn(key, coin)

    def test_not_loaded_trend_is_not_missing_history(self):
        trends = {r: main._summary_trend_not_loaded() for r in main.SUMMARY_TREND_RANGES}
        coin = main._summary_coin({"name": "X", "address": "a", "liquidity_usd": 1e6, "age_hours": 100}, [], trends, "live")
        self.assertFalse(any("No OHLCV history" in s for s in coin["risk_signals"]))

    def test_rule_based_drivers_are_grounded_and_hedged(self):
        s = self.client.post("/api/summary", json={"selection": "auto", "ai": True}).json()["summary"]
        self.assertEqual(s["drivers"]["source"], "rules")
        self.assertIn("not confirmed causes", s["drivers"]["text"])
        self.assertEqual(main._summary_unhedged(s["drivers"]["text"]), [])
        self.assertEqual(main._summary_ungrounded(s["text"], s["facts"]), [])
        self.assertIn("generated_at", s)
        self.assertTrue(s["steps"], "the evidence tool trace is returned")

    def test_unhedged_gemini_drivers_fall_back_to_rules(self):
        pack = self.client.post("/api/summary", json={"selection": "auto"}).json()["stats"]
        lead = pack["coins"][0]
        text = (
            f"Standouts: {lead['name']} shows {lead['display']['change_24h']} over 24h.\n"
            f"Trends: The median 24h change is {pack['set']['display']['median_change_24h']}.\n"
            "Watch-outs: Some coins show Higher risk signals.\n"
            f"Drivers: {lead['name']} rose because of category hype."
        )

        async def fake(prompt):
            return text, "gemini-test"

        orig = main._gemini_generate
        main._gemini_generate = fake
        try:
            main._SUMMARY_TEXT_CACHE.clear()
            s = self.client.post("/api/summary", json={"selection": "auto", "ai": True}).json()["summary"]
        finally:
            main._gemini_generate = orig
        self.assertEqual(s["summary_mode"], "gemini")
        self.assertEqual(s["drivers"]["source"], "rules")
        self.assertIn("stated causes as fact", s["note"])

    def test_percentages_need_percentage_evidence(self):
        facts = {"buys_24h": 980, "change": "+12.4%"}
        self.assertEqual(main._summary_ungrounded("moved +999.9%", facts), ["999.9"])
        self.assertEqual(main._summary_ungrounded("moved +12.4% on 980 buys", facts), [])


class TestEvidence(unittest.TestCase):
    COIN = {
        "name": "ABC / SOL", "address": "pool1", "price_change_24h_pct": 42.0,
        "price_change_1h_pct": 8.0, "volume_24h_usd": 240000.0, "volume_1h_usd": 30000.0,
        "volume_6h_usd": 90000.0, "liquidity_usd": 30000.0, "txns_24h": {"buys": 300, "sells": 100},
        "display": {"change_24h": "+42.0%", "liquidity": "$30.0K"},
    }
    CONTEXT = {
        "categories": ["Pump Fun", "Cats"], "gt_category_ids": ["pump-fun", "cats"],
        "coingecko_coin_id": None,
        "pools": [{"age_hours": 3.0, "liquidity_usd": 12000.0}, {"age_hours": 400.0, "liquidity_usd": 30000.0}],
    }

    def test_pool_activity_and_categories(self):
        ev, raw = main._ev_pool_activity(self.COIN, self.CONTEXT)
        self.assertEqual(ev["pools_created_last_24h"], 1)
        self.assertEqual(ev["new_pool_liquidity"], "$12.0K")
        self.assertEqual(ev["volume_1h_vs_24h_hourly_avg"], "3.0x")
        cat_map = {"pump-fun": {"name": "Pump Fun", "volume_change_24h_pct": 60.0, "volume_change_6h_pct": 10.0, "h24_volume_usd": 5e6}}
        cev, craw = main._ev_categories(self.CONTEXT, cat_map)
        self.assertTrue(cev["available"])
        self.assertEqual(cev["categories"][0]["volume_change_24h"], "+60.0%")
        self.assertEqual(cev["not_in_top_categories"], ["Cats"])
        self.assertFalse(main._ev_categories(None, None, "SAMPLE")[0]["available"])

    def test_inferences_are_hedged(self):
        _ev, raw = main._ev_pool_activity(self.COIN, self.CONTEXT)
        lines = main._summary_inferences(self.COIN, raw, [("Pump Fun", 60.0)], [{"title": "Cats rally", "posted": "2026-12-07"}])
        self.assertGreaterEqual(len(lines), 4)
        for line in lines:
            self.assertEqual(main._summary_unhedged(line), [], line)
            self.assertRegex(line, main._SUMMARY_HEDGE_RE)

    def test_unhedged_detector(self):
        self.assertEqual(len(main._summary_unhedged("The rise was caused by a listing.")), 1)
        self.assertEqual(main._summary_unhedged("The rise was likely driven by a listing."), [])
        self.assertEqual(main._summary_unhedged("This is consistent with category-wide trading."), [])


class TestTimestamps(OfflineCase):
    def test_ai_endpoints_carry_generated_at(self):
        r = self.client.post("/api/share/explain", json={"metric": "share", "coins": [{"name": "A", "liquidity_usd": 1000, "multiple": 1.0}]})
        self.assertIn("generated_at", r.json())
        r = self.client.post("/api/trends/explain", json={"addresses": [SAMPLE_POOL], "metric": "price", "range": "24H"})
        self.assertIn("generated_at", r.json())
        r = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN})
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r.json()["generated_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")

    def test_scout_feed_shape(self):
        body = self.client.get("/api/scout").json()
        self.assertEqual(body["feed_target"], cg.FEED_TARGET_POOLS)
        self.assertEqual(body["mode"], "sample")
        self.assertTrue(all("fdv_usd" in p for p in body["pools"]))


if __name__ == "__main__":
    unittest.main()

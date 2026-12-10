"""PoolScout v6 offline tests: Summary depth grows with the Scout feed blocks
(stdlib unittest; also collected by pytest).

Covers _summary_depth (round up to 100/150/200, clamp at 200), POST
/api/summary ranking over a grown feed through the same per-limit Scout feed
cache, the unchanged <= 50 path, exhaustion and SAMPLE propagation, cache
isolation (a deeper request never poisons or evicts the default summary, a
repeated depth never refetches), the OHLCV / Drivers evidence caps at depth
200, grounding, and the Summary frontend hooks. CoinGecko is never called:
every _get raises a 404 and _pool_page is replaced by fake pages.
"""
import asyncio
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import app.coingecko as cg  # noqa: E402
import app.main as main  # noqa: E402

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _b58(n: int, width: int = 43) -> str:
    """A deterministic, valid-looking base58 Solana address for index n."""
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return out.rjust(width, "1")


def _pool(key: str, page: int, i: int) -> dict:
    """One normalised feed row. 24h volume rises with the page number, so the
    biggest-volume pools sit beyond the first 50 of a grown feed; most pools
    move >= 5% so the Drivers investigation has more movers than its cap."""
    idx = (0 if key == "new_pools" else 1_000) + page * 100 + i + 1
    change = ((idx * 37) % 61) - 30.0  # -30 .. +30 %
    return {
        "name": f"{key[0].upper()}{page}_{i} / SOL",
        "address": _b58(idx),
        "token_address": _b58(10_000_000 + idx),
        "liquidity_usd": 80_000.0 + idx,
        "volume_24h_usd": 5_000.0 * page + i,
        "volume_1h_usd": 300.0,
        "volume_6h_usd": 1_500.0,
        "age_hours": 72.0,
        "price_usd": 0.5,
        "price_change_24h_pct": change,
        "price_change_1h_pct": 1.0,
        "price_change_6h_pct": -1.0,
        "txns_24h": {"buys": 40, "sells": 35},
        "source": "/fake",
    }


class FakePages:
    """Deterministic stand-in for cg._pool_page: ``sizes[key]`` lists how many
    rows each page returns (pages past the list return []). Records calls."""

    def __init__(self, new_sizes=None, trending_sizes=None):
        self.sizes = {"new_pools": new_sizes or [20] * 10, "trending_pools": trending_sizes or [20] * 10}
        self.calls = []

    async def __call__(self, key, page):
        self.calls.append((key, page))
        sizes = self.sizes[key]
        n = sizes[page - 1] if page <= len(sizes) else 0
        return [_pool(key, page, i) for i in range(n)]


class _Offline(unittest.TestCase):
    """Every CoinGecko _get 404s (SAMPLE mode unless fake pages are installed),
    no Gemini key, all Summary caches and rate buckets cleared."""

    def setUp(self):
        self._orig_get = cg._get
        self._orig_page = cg._pool_page
        self._patched = []

        async def not_found(path):
            raise cg.CoinGeckoError("offline test", status=404)

        cg._get = not_found
        self._gemini = os.environ.get("GEMINI_API_KEY")
        if self._gemini is not None:
            del os.environ["GEMINI_API_KEY"]
        self._clear()
        self.client = TestClient(main.app)

    def tearDown(self):
        cg._get = self._orig_get
        cg._pool_page = self._orig_page
        for obj, name, old in reversed(self._patched):
            setattr(obj, name, old)
        if self._gemini is not None:
            os.environ["GEMINI_API_KEY"] = self._gemini
        self._clear()

    @staticmethod
    def _clear():
        for cache in (main._SUMMARY_FEED_CACHE, main._SCOUT_PAGE_CACHE, main._SUMMARY_OHLCV_CACHE,
                      main._SUMMARY_STATS_CACHE, main._SUMMARY_TEXT_CACHE, main._SUMMARY_STATS_RATE,
                      main._AI_RATE, main._SUMMARY_CONTEXT_CACHE):
            cache.clear()

    def patch(self, obj, name, value):
        self._patched.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def use(self, fake):
        cg._pool_page = fake
        return fake

    def stats(self, top_n, **extra):
        r = self.client.post("/api/summary", json={"selection": "auto", "top_n": top_n, **extra})
        self.assertEqual(r.status_code, 200, r.text[:300])
        return r.json()["stats"]


class TestSummaryDepthParser(unittest.TestCase):
    def test_depth_rounds_up_to_blocks_and_clamps(self):
        cases = {None: 10, "": 10, "20": 20, 3: 3, 0: 1, -5: 1, 49: 49, 50: 50, "50": 50,
                 51: 100, 75: 100, "75": 100, 75.0: 100, 100: 100, 101: 150, 150: 150,
                 151: 200, 200: 200, 201: 200, 999: 200, "9" * 40: 200}
        for raw, want in cases.items():
            self.assertEqual(main._summary_depth(raw), want, raw)
        for bad in ("abc", 2.5, True, "1e3"):
            self.assertIsNone(main._summary_depth(bad), bad)

    def test_top_n_validator_itself_is_unchanged(self):
        self.assertEqual(main._summary_top_n(999), main.SUMMARY_MAX_COINS)
        self.assertEqual(main.SUMMARY_MAX_DEPTH, cg.FEED_MAX_POOLS)

    def test_feed_target(self):
        self.assertEqual(main._summary_feed_target("auto", 10), 50)
        self.assertEqual(main._summary_feed_target("auto", 50), 50)
        self.assertEqual(main._summary_feed_target("auto", 100), 100)
        self.assertEqual(main._summary_feed_target("auto", 200), 200)
        self.assertEqual(main._summary_feed_target("custom", 200), 50, "custom picks keep the 50-pool feed")


class TestSummaryDepthLive(_Offline):
    def test_depth_100_ranks_over_100_pools_and_reports_the_count(self):
        self.use(FakePages())
        pack = self.stats(100)
        self.assertEqual(pack["mode"], "live")
        self.assertEqual(pack["top_n"], 100)
        self.assertEqual(pack["feed_target"], 100)
        self.assertEqual(pack["feed_size"], 100)
        self.assertFalse(pack["exhausted"])
        self.assertEqual(len(pack["coins"]), 100)
        self.assertTrue(all(c["picked_for"] for c in pack["coins"]))
        # the 24h-volume leader comes from block 2 - the ranking really ran over 100 pools
        first50 = {p["address"] for p in asyncio.run(main._scout_feed(50))[0]}
        leader = next(c for c in pack["coins"] if any(r["label"].startswith("#1 by 24h volume") for r in c["picked_for"]))
        self.assertNotIn(leader["address"], first50)
        self.assertIn("feed:100", main._SUMMARY_FEED_CACHE, "the Scout per-limit feed cache was used")
        self.assertTrue(any(n.startswith("Ranked over 100 pools") for n in pack["notes"]))

    def test_depth_75_rounds_up_to_the_100_block(self):
        self.use(FakePages())
        pack = self.stats(75)
        self.assertEqual((pack["top_n"], pack["feed_target"], pack["feed_size"]), (100, 100, 100))
        self.assertEqual(len(pack["coins"]), 100)

    def test_depth_999_clamps_to_200(self):
        self.use(FakePages())
        pack = self.stats(999)
        self.assertEqual((pack["top_n"], pack["feed_target"], pack["feed_size"]), (200, 200, 200))
        self.assertEqual(len(pack["coins"]), 200)
        self.assertFalse(pack["exhausted"])

    def test_deep_feed_is_the_scout_feed_in_the_same_order(self):
        self.use(FakePages())
        pack = self.stats(150)
        scout = self.client.get("/api/scout?limit=150").json()
        self.assertEqual({c["address"] for c in pack["coins"]}, {p["address"] for p in scout["pools"]})
        self.assertEqual(scout["feed_target"], pack["feed_target"])

    def test_invalid_depth_is_400_and_names_the_new_cap(self):
        r = self.client.post("/api/summary", json={"selection": "auto", "top_n": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("200", r.json()["error"])


class TestSummaryDefaultPathUnchanged(_Offline):
    def test_depth_up_to_50_uses_summary_feed_exactly(self):
        self.use(FakePages())
        calls = {"n": 0}
        real = main._summary_feed

        async def spy():
            calls["n"] += 1
            return await real()

        self.patch(main, "_summary_feed", spy)
        for depth in (10, 20, 50):
            pack = self.stats(depth)
            self.assertEqual((pack["top_n"], pack["feed_target"], pack["feed_size"]), (depth, 50, 50))
            self.assertEqual(len(pack["coins"]), depth)
            self.assertFalse(any(n.startswith("Ranked over") for n in pack["notes"]))
        self.assertEqual(calls["n"], 3, "every depth <= 50 went through _summary_feed()")
        self.assertEqual([k for k in main._SUMMARY_FEED_CACHE if k != "feed"], [], "no grown feed was fetched")
        calls["n"] = 0
        self.stats(100)
        self.assertEqual(calls["n"], 0, "a deeper depth uses the per-limit Scout feed instead")

    def test_custom_picks_ignore_depth_and_keep_the_50_feed(self):
        self.use(FakePages())
        feed, _mode = asyncio.run(main._summary_feed())
        addr = feed[0]["address"]
        r = self.client.post("/api/summary", json={"selection": "custom", "addresses": [addr], "top_n": 150})
        pack = r.json()["stats"]
        self.assertEqual(pack["feed_target"], 50)
        self.assertEqual([c["address"] for c in pack["coins"]], [addr])
        self.assertNotIn("feed:150", main._SUMMARY_FEED_CACHE)

    def test_deeper_request_does_not_poison_or_evict_the_default_summary(self):
        self.use(FakePages())
        before = self.stats(10)
        feed50 = main._SUMMARY_FEED_CACHE["feed"][1]
        for depth in (100, 150, 200):
            self.stats(depth)
        self.assertIs(main._SUMMARY_FEED_CACHE["feed"][1], feed50, "the 50-pool feed entry is untouched")
        self.assertEqual(len(feed50), 50)
        self.assertIn(main._summary_cache_key("auto", 10, [], []), main._SUMMARY_STATS_CACHE)
        after = self.stats(10)
        self.assertTrue(after["cached"])
        self.assertEqual([c["address"] for c in after["coins"]], [c["address"] for c in before["coins"]])
        self.assertEqual(after["feed_size"], 50)


class TestSummaryDepthCaching(_Offline):
    def test_repeating_a_depth_within_the_ttl_never_refetches(self):
        fake = self.use(FakePages())
        first = self.stats(100)
        n = len(fake.calls)
        self.assertGreater(n, 0)
        again = self.stats(100)
        self.assertTrue(again["cached"])
        self.assertEqual(self.stats(75)["top_n"], 100)  # 75 is the same 100 block -> same cache entry
        # the feed / page caches age out first (60s) but the stats cache (120s) still answers
        for cache in (main._SUMMARY_FEED_CACHE, main._SCOUT_PAGE_CACHE):
            for k, v in list(cache.items()):
                cache[k] = (v[0] - main._SUMMARY_FEED_TTL - 1,) + tuple(v[1:])
        self.assertTrue(self.stats(100)["cached"])
        self.assertEqual(len(fake.calls), n, "no CoinGecko page was requested again")
        self.assertEqual(first["feed_size"], 100)

    def test_ai_text_cache_is_per_depth(self):
        self.use(FakePages())
        s100 = self.client.post("/api/summary", json={"selection": "auto", "top_n": 100, "ai": True}).json()
        s10 = self.client.post("/api/summary", json={"selection": "auto", "top_n": 10, "ai": True}).json()
        self.assertEqual(s100["stats"]["feed_size"], 100)
        self.assertEqual(s10["stats"]["feed_size"], 50)
        self.assertEqual(len(s10["stats"]["coins"]), 10)


class TestSummaryDepthExhaustion(_Offline):
    def test_exhausted_sources_propagate_with_the_actual_count(self):
        # new_pools: 20 + 20 + 5 rows then dry; trending: 20 rows then dry -> 65 pools
        self.use(FakePages(new_sizes=[20, 20, 5], trending_sizes=[20]))
        for depth in (100, 200):
            pack = self.stats(depth)
            self.assertEqual(pack["mode"], "live")
            self.assertEqual(pack["feed_target"], depth)
            self.assertEqual(pack["feed_size"], 65)
            self.assertTrue(pack["exhausted"])
            self.assertEqual(len(pack["coins"]), 65, "never padded with invented pools")
            self.assertTrue(any("End of available pools" in n and "65 pools" in n for n in pack["notes"]))

    def test_full_feed_is_not_exhausted(self):
        self.use(FakePages())
        self.assertFalse(self.stats(200)["exhausted"])


class TestSummaryDepthSample(_Offline):
    def test_sample_mode_depth_above_sample_count_returns_all_sample_pools(self):
        n_sample = len(cg.get_sample_pools())
        for depth in (100, 200):
            pack = self.stats(depth)
            self.assertEqual(pack["mode"], "sample")
            self.assertEqual(pack["feed_target"], depth)
            self.assertEqual(pack["feed_size"], n_sample)
            self.assertTrue(pack["exhausted"])
            self.assertEqual(len(pack["coins"]), n_sample)
            self.assertTrue(all(c["data_origin"] == "SAMPLE" for c in pack["coins"]))
            self.assertTrue(any(n.startswith("SAMPLE data") for n in pack["notes"]))
            self.assertTrue(any("SAMPLE set has only" in n for n in pack["notes"]))

    def test_sample_ai_summary_at_depth_stays_labelled_and_grounded(self):
        s = self.client.post("/api/summary", json={"selection": "auto", "top_n": 200, "ai": True}).json()["summary"]
        self.assertEqual(s["summary_mode"], "rule-based")
        self.assertIn("SAMPLE data", s["sections"]["watch_outs"])
        self.assertEqual(main._summary_ungrounded(s["text"], s["facts"]), [])


class TestSummaryDepthEvidenceCaps(_Offline):
    def test_ohlcv_and_drivers_evidence_stay_capped_at_depth_200(self):
        self.use(FakePages())
        ohlcv, context, cats, insights = [], [], [], []

        async def fake_ohlcv(address, timeframe, aggregate, limit):
            ohlcv.append(address)
            return [{"t": "2026-12-09T00:00:00+00:00", "c": 1.0, "v": 10.0},
                    {"t": "2026-12-09T01:00:00+00:00", "c": 1.1, "v": 20.0}]

        async def fake_context(token):
            context.append(token)
            return {"pools": [], "categories": [], "gt_category_ids": [], "coingecko_coin_id": None}

        async def fake_cats():
            cats.append(1)
            return {}

        async def fake_insights(coin_id, days=7, limit=3):
            insights.append(coin_id)
            return []

        self.patch(main, "fetch_pool_ohlcv_live", fake_ohlcv)
        self.patch(main, "fetch_token_move_context_live", fake_context)
        self.patch(main, "fetch_onchain_categories_live", fake_cats)
        self.patch(main, "fetch_coin_insights_live", fake_insights)
        body = self.client.post("/api/summary", json={"selection": "auto", "top_n": 200, "ai": True}).json()
        pack, s = body["stats"], body["summary"]
        self.assertEqual(pack["feed_size"], 200)
        self.assertEqual(len(pack["coins"]), 200)
        movers = main._summary_movers(pack["coins"], limit=len(pack["coins"]))
        self.assertGreater(len(movers), main.SUMMARY_TREND_FETCH_MAX, "the test has more movers than any cap")
        # OHLCV trends: first SUMMARY_TREND_FETCH_MAX picks only, one call per range
        self.assertTrue(ohlcv, "trends were fetched for the first picks")
        self.assertLessEqual(len(set(ohlcv)), main.SUMMARY_TREND_FETCH_MAX)
        self.assertLessEqual(len(ohlcv), main.SUMMARY_TREND_FETCH_MAX * len(main.SUMMARY_TREND_RANGES))
        loaded = [c for c in pack["coins"] if c["trends"]["24H"]["direction"] != "not_loaded"]
        self.assertLessEqual(len(loaded), main.SUMMARY_TREND_FETCH_MAX)
        # Drivers: per-token evidence for at most SUMMARY_EXPLAIN_MAX (<= SUMMARY_TREND_FETCH_MAX) coins
        self.assertTrue(context, "the Drivers investigation ran")
        self.assertLessEqual(len(set(context)), main.SUMMARY_EXPLAIN_MAX)
        self.assertLessEqual(len(set(context)), main.SUMMARY_TREND_FETCH_MAX)
        self.assertLessEqual(len(s["drivers"]["items"]), main.SUMMARY_EXPLAIN_MAX)
        self.assertEqual(s["drivers"]["source"], "rules")
        self.assertIn("not confirmed causes", s["drivers"]["text"])

    def test_gemini_invented_figure_still_rejected_at_depth(self):
        self.use(FakePages())

        async def fake(prompt):
            return "Standouts: A moved +999.9%.\nTrends: all up.\nWatch-outs: none.", "gemini-test"

        self.patch(main, "_gemini_generate", fake)
        s = self.client.post("/api/summary", json={"selection": "auto", "top_n": 150, "ai": True}).json()["summary"]
        self.assertEqual(s["summary_mode"], "rule-based")
        self.assertIn("not in the stats pack", s["note"])
        self.assertEqual(main._summary_ungrounded(s["text"], s["facts"]), [])


class TestSummaryDepthFrontend(unittest.TestCase):
    def test_depth_selector_basis_line_and_retry_note_are_wired(self):
        html = main.INDEX_HTML
        self.assertIn("const SUMMARY_TOP_PRESETS = [10, 20, 50, 100, 150, 200];", html)
        self.assertIn("const SUMMARY_MAX_DEPTH = 200;", html)
        self.assertIn('max="\' + SUMMARY_MAX_DEPTH + \'"', html)
        self.assertIn('id="summary-basis"', html)
        start = html.index("function renderSummaryBasis()")
        basis = html[start:html.index("function summaryDepthFailed(", start)]
        self.assertIn("Based on ", basis)
        self.assertIn("End of available pools", basis)
        self.assertIn("SAMPLE data", basis)
        self.assertIn("select it again to retry", html)
        # the table is only re-rendered when a new pack lands (never blanked while loading)
        load = html[html.index("async function loadSummaryStats()"):html.index("function evidenceLines(")]
        self.assertNotIn("innerHTML", load)
        self.assertIn("aria-busy", load)
        # Scout pagination untouched
        self.assertIn("fetch('/api/scout?limit=' + limit)", html)

    def test_new_styles_add_no_blue_ring(self):
        html = main.INDEX_HTML
        start = html.index("/* v6: Summary depth")
        block = html[start:html.index("</style>", start)]
        block = block[:block.index(".summary-basis .sb-note")]
        block = re.sub(r"/\*.*?\*/", "", block, flags=re.S)  # rules only, not the comment
        for bad in ("blue", "#00f", "#3b82f6", "#2563eb", "#1d4ed8", "rgb(0, 0, 255)", "-webkit-focus-ring-color"):
            self.assertNotIn(bad, block.lower())
        outlines = [ln.split("outline:")[1].split(";")[0].strip() for ln in block.splitlines() if "outline:" in ln]
        self.assertTrue(outlines)
        self.assertTrue(all(o == "none" or o.startswith("2px solid rgba(107, 114, 128") for o in outlines), outlines)


if __name__ == "__main__":
    unittest.main()

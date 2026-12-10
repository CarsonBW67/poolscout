"""PoolScout v5 offline tests: Scout feed growth (stdlib unittest; also
collected by pytest).

Covers the page budget, fetch_pools_live / fetch_pools_feed_live with a
larger target, merge-order stability between feed sizes, exhaustion, the
/api/scout ?limit= handling, the per-limit feed cache + page cache, and the
unchanged 50-pool path used by Summary. CoinGecko is never called: either
_get raises a 404 (SAMPLE mode) or _pool_page is replaced by fake pages.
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


def _fake_pool(addr):
    return {
        "name": f"{addr} / SOL", "address": addr, "token_address": "TOKEN" + addr,
        "liquidity_usd": 120_000.0, "volume_24h_usd": 30_000.0, "age_hours": 96.0,
        "price_usd": 0.5, "txns_24h": {"buys": 40, "sells": 35}, "source": "/fake",
    }


class FakePages:
    """Deterministic stand-in for cg._pool_page.

    ``sizes[key]`` lists how many rows each page of that source returns
    (pages past the list return []); ``dupes`` makes the first 3 rows of every
    trending page repeat new_pools rows, and new_pools page 2 repeat a page-1
    row, so de-duplication across pages is exercised. ``fail`` holds
    (key, page) pairs that raise."""

    def __init__(self, new_sizes=None, trending_sizes=None, dupes=True, fail=()):
        self.sizes = {"new_pools": new_sizes or [20] * 10, "trending_pools": trending_sizes or [20] * 10}
        self.dupes = dupes
        self.fail = set(fail)
        self.calls = []

    def rows(self, key, page):
        sizes = self.sizes[key]
        n = sizes[page - 1] if page <= len(sizes) else 0
        prefix = "N" if key == "new_pools" else "T"
        addrs = [f"{prefix}{page}_{i}" for i in range(n)]
        if self.dupes and n:
            if key == "trending_pools":
                addrs[:3] = [f"N{page}_{i}" for i in range(3)][: min(3, n)]
            elif page == 2:
                addrs[0] = "N1_5"
        return [_fake_pool(a) for a in addrs]

    async def __call__(self, key, page):
        self.calls.append((key, page))
        if (key, page) in self.fail:
            raise cg.CoinGeckoError("fake page failure", status=503)
        return self.rows(key, page)

    def pages_for(self, key):
        return sorted(p for k, p in self.calls if k == key)


class _Patched(unittest.TestCase):
    """Offline baseline (every _get 404s) with caches cleared; self.use()
    installs a FakePages as cg._pool_page for the test."""

    def setUp(self):
        self._orig_get = cg._get
        self._orig_page = cg._pool_page

        async def not_found(path):
            raise cg.CoinGeckoError("offline test", status=404)

        cg._get = not_found
        main._SUMMARY_FEED_CACHE.clear()
        main._SCOUT_PAGE_CACHE.clear()
        self.client = TestClient(main.app)

    def tearDown(self):
        cg._get = self._orig_get
        cg._pool_page = self._orig_page
        main._SUMMARY_FEED_CACHE.clear()
        main._SCOUT_PAGE_CACHE.clear()

    def use(self, fake):
        cg._pool_page = fake
        return fake


class TestFeedPaging(_Patched):
    def test_page_budget_scales_with_target_and_is_capped(self):
        self.assertEqual(cg.feed_page_budget(50), 4)    # ceil(50/20) + 1
        self.assertEqual(cg.feed_page_budget(100), 6)
        self.assertEqual(cg.feed_page_budget(150), 9)
        self.assertEqual(cg.feed_page_budget(200), 10)  # 11 -> hard cap
        self.assertEqual(cg.feed_page_budget(10_000), cg.FEED_MAX_PAGES_PER_SOURCE)

    def test_fetch_pools_live_target_100_requests_more_pages_and_dedupes(self):
        fake = self.use(FakePages())
        pools = asyncio.run(cg.fetch_pools_live(100))
        addrs = [p["address"] for p in pools]
        self.assertEqual(len(addrs), 100)
        self.assertEqual(len(set(addrs)), 100, "duplicates across pages are removed")
        self.assertGreater(max(fake.pages_for("new_pools")), 2, "more than the default 2 pages are requested")
        self.assertLessEqual(max(p for _k, p in fake.calls), cg.feed_page_budget(100))
        self.assertEqual(len(fake.calls), len(set(fake.calls)), "no page is requested twice")
        # the dedupe really happened: trending rows that repeat new_pools rows are dropped
        self.assertEqual(addrs.count("N1_0"), 1)

    def test_default_target_still_reaches_50(self):
        fake = self.use(FakePages())
        pools = asyncio.run(cg.fetch_pools_live())
        self.assertEqual(len(pools), cg.FEED_TARGET_POOLS)
        self.assertEqual(sorted(set(p for _k, p in fake.calls)), [1, 2], "round 1 (2 pages per source) is enough")

    def test_merge_order_stability_first_50_of_100_equal_50(self):
        self.use(FakePages())
        p50 = asyncio.run(cg.fetch_pools_live(50))
        self.use(FakePages())
        p100 = asyncio.run(cg.fetch_pools_live(100))
        self.assertEqual(p100[:50], p50)  # identical content AND order

    def test_exhaustion_returns_fewer_pools_and_flags_it(self):
        # new_pools: 20 + 20 + 5 rows then dry; trending: 20 rows then dry.
        fake = self.use(FakePages(new_sizes=[20, 20, 5], trending_sizes=[20], dupes=False))
        pools, exhausted = asyncio.run(cg.fetch_pools_feed_live(100))
        self.assertEqual(len(pools), 65)
        self.assertTrue(exhausted)
        # both sources hit their last page in round 1, so no further round is requested
        self.assertEqual(max(p for _k, p in fake.calls), 3)
        self.assertEqual(asyncio.run(cg.fetch_pools_live(100)), pools)  # wrapper returns the same short list

    def test_failed_trending_pages_are_tolerated_but_not_called_exhausted(self):
        fails = [("trending_pools", p) for p in range(2, 11)]
        self.use(FakePages(new_sizes=[20, 20], trending_sizes=[20] * 10, dupes=False, fail=fails))
        pools, exhausted = asyncio.run(cg.fetch_pools_feed_live(100))
        self.assertEqual(len(pools), 60)
        self.assertFalse(exhausted, "a failing source did not 'run out of pages'")

    def test_new_pools_page_1_must_succeed(self):
        self.use(FakePages(fail=[("new_pools", 1)]))
        with self.assertRaises(cg.CoinGeckoError):
            asyncio.run(cg.fetch_pools_feed_live(100))


class TestScoutLimit(_Patched):
    def test_limit_parser(self):
        cases = {None: 50, "": 50, "abc": 50, "-5": 50, "0": 50, "12.5": 50, " 100 ": 100,
                 "1": 50, "50": 50, "51": 100, "75": 100, "100": 100, "101": 150,
                 "150": 150, "200": 200, "201": 200, "999": 200, "9" * 40: 200}
        for raw, want in cases.items():
            self.assertEqual(main._scout_limit(raw), want, raw)

    def test_api_scout_limit_handling(self):
        for query, want in (("", 50), ("?limit=100", 100), ("?limit=75", 100),
                            ("?limit=999", 200), ("?limit=abc", 50), ("?limit=", 50)):
            r = self.client.get("/api/scout" + query)
            self.assertEqual(r.status_code, 200, query)
            body = r.json()
            self.assertEqual(body["feed_target"], want, query)
            self.assertEqual(set(body), {"mode", "pools", "feed_target", "exhausted"}, query)

    def test_sample_mode_limit_above_sample_count_returns_all_and_exhausted(self):
        n_sample = len(cg.get_sample_pools())
        for query in ("", "?limit=100", "?limit=200"):
            body = self.client.get("/api/scout" + query).json()
            self.assertEqual(body["mode"], "sample")
            self.assertEqual(len(body["pools"]), n_sample)
            self.assertTrue(body["exhausted"])
            self.assertTrue(all(p["source"] == cg.SAMPLE_SOURCE_TAG for p in body["pools"]))


class TestScoutGrowthLive(_Patched):
    def test_scout_reports_exhausted_when_sources_run_dry(self):
        self.use(FakePages(new_sizes=[20, 20, 5], trending_sizes=[20], dupes=False))
        body = self.client.get("/api/scout?limit=100").json()
        self.assertEqual(body["mode"], "live")
        self.assertEqual(body["feed_target"], 100)
        self.assertEqual(len(body["pools"]), 65)
        self.assertTrue(body["exhausted"])

    def test_scout_full_feed_is_not_exhausted(self):
        self.use(FakePages())
        body = self.client.get("/api/scout?limit=150").json()
        self.assertEqual(len(body["pools"]), 150)
        self.assertFalse(body["exhausted"])

    def test_first_50_of_limit_100_response_equal_limit_50_response(self):
        self.use(FakePages())
        b50 = self.client.get("/api/scout").json()
        b100 = self.client.get("/api/scout?limit=100").json()
        self.assertEqual(b100["pools"][:50], b50["pools"])
        self.assertEqual(len(b100["pools"]), 100)
        new_addrs = {p["address"] for p in b100["pools"][50:]}
        self.assertFalse(new_addrs & {p["address"] for p in b50["pools"]}, "block 2 only adds new pools")

    def test_growth_reuses_cached_pages_and_feeds(self):
        fake = self.use(FakePages())
        self.client.get("/api/scout")              # block 1 (pages 1-2 of each source)
        self.client.get("/api/scout?limit=100")    # grows: pages 1-2 come from the page cache
        self.assertEqual(fake.calls.count(("new_pools", 1)), 1)
        self.assertEqual(fake.calls.count(("trending_pools", 2)), 1)
        n = len(fake.calls)
        self.client.get("/api/scout?limit=100")    # same limit within TTL: feed cache hit
        self.client.get("/api/scout?limit=75")     # rounds to 100: same cache entry
        self.assertEqual(len(fake.calls), n, "no CoinGecko page refetched within the TTL")
        self.assertIn("feed:100", main._SUMMARY_FEED_CACHE)

    def test_larger_cached_feed_answers_smaller_limit(self):
        fake = self.use(FakePages())
        b150 = self.client.get("/api/scout?limit=150").json()
        n = len(fake.calls)
        b100 = self.client.get("/api/scout?limit=100").json()
        self.assertEqual(len(fake.calls), n)
        self.assertEqual(b100["feed_target"], 100)
        self.assertEqual(b100["pools"], b150["pools"][:100])
        self.assertFalse(b100["exhausted"])

    def test_summary_keeps_the_50_pool_feed(self):
        self.use(FakePages())
        self.client.get("/api/scout?limit=200")
        feed, mode = asyncio.run(main._summary_feed())
        self.assertEqual(mode, "live")
        self.assertEqual(len(feed), cg.FEED_TARGET_POOLS)
        self.assertEqual(len(self.client.get("/api/scout").json()["pools"]), cg.FEED_TARGET_POOLS)

    def test_growth_failure_falls_back_to_labelled_sample_and_is_not_cached(self):
        self.use(FakePages(fail=[("new_pools", 1)]))
        body = self.client.get("/api/scout?limit=100").json()
        self.assertEqual(body["mode"], "sample")
        self.assertTrue(body["exhausted"])
        self.assertNotIn("feed:100", main._SUMMARY_FEED_CACHE)
        self.use(FakePages())  # CoinGecko back: the retry is live
        self.assertEqual(self.client.get("/api/scout?limit=100").json()["mode"], "live")


class TestScoutFrontendHooks(unittest.TestCase):
    def test_scout_pager_growth_is_wired(self):
        html = main.INDEX_HTML
        self.assertIn("fetch('/api/scout?limit=' + limit)", html)
        self.assertIn("onclick=\"scoutNextPage()\"", html)
        self.assertIn("pools loaded", html)
        self.assertIn("End of available pools", html)
        self.assertIn("Could not load more pools", html)
        # design invariant: the new pager styles add no outline (no blue press/focus ring)
        start = html.index("/* v5: Scout feed growth line")
        self.assertNotIn("outline", html[start:html.index("</style>", start)].split(".sub {")[0])


if __name__ == "__main__":
    unittest.main()

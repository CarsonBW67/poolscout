"""Fix-round regression tests (FIX-1 .. FIX-14, review finding L-10).

Fully offline: CoinGecko, Solana RPC and Gemini are stubbed; httpx is
patched for the RPC test, so nothing touches the network.

Run from the repo root:  python -m unittest discover -s tests -v
"""
import asyncio
import base64
import json
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from starlette.requests import Request  # noqa: E402

import app.coingecko as cg  # noqa: E402
import app.main as main  # noqa: E402
import app.solana as sol  # noqa: E402

SAMPLE_TOKEN = "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
SAMPLE_POOL = "SampLe1WifSoLPooLAddre55xxxxxxxxxxxxxxxxxx"
REAL_TOKEN = "Dfh5DzRgSvvCFDoYc2ciTkMrbDfRKybA4SoFbPmApump"  # valid base58, not a sample
POOL_ADDR = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"  # valid base58, not a sample

# CoinGecko's documented example for GET /onchain/networks/{network}/tokens/
# {address}/top_holders (Pro API OpenAPI spec). The PnL fields, all null in
# the example, are omitted.
DOC_TOP_HOLDERS = {
    "data": {
        "id": "solana_Dfh5DzRgSvvCFDoYc2ciTkMrbDfRKybA4SoFbPmApump",
        "type": "top_holder",
        "attributes": {
            "last_updated_at": "2026-05-28T03:21:51.545Z",
            "holders": [
                {"rank": 1, "address": "u6PJ8DtQuPFnfmwHbGFULQ4u4EgjDiyYKjVEsynXq2w", "label": "Wallet 1",
                 "amount": "310021323.445634", "percentage": "31.0041", "value": "6157733.22",
                 "explorer_url": "https://solscan.io/account/u6PJ8DtQuPFnfmwHbGFULQ4u4EgjDiyYKjVEsynXq2w"},
                {"rank": 2, "address": "28RWPC6XPxSxUVjd27KiNRtcHVxKtd6cjms7eBcxiqdV", "label": None,
                 "amount": "87536939.662678", "percentage": "8.7543", "value": "1738684.02",
                 "explorer_url": "https://solscan.io/account/28RWPC6XPxSxUVjd27KiNRtcHVxKtd6cjms7eBcxiqdV"},
            ],
        },
    }
}

_ENV_KEYS = ("GEMINI_API_KEY", "COINGECKO_API_KEY", "COINGECKO_API_PLAN", "VERCEL", "SOLANA_RPC_URL")


class _Offline(unittest.TestCase):
    """CoinGecko offline (every call 404s), no Gemini key, caches cleared.
    self.patch() swaps an attribute for the duration of one test."""

    def setUp(self):
        self._saved = {}
        self._env = {k: os.environ.get(k) for k in _ENV_KEYS}
        for k in _ENV_KEYS:
            os.environ.pop(k, None)

        async def not_found(path):
            raise cg.CoinGeckoError("offline test", status=404)

        self.patch(cg, "_get", not_found)
        for cache in (main._SUMMARY_FEED_CACHE, main._SUMMARY_OHLCV_CACHE, main._SUMMARY_STATS_CACHE,
                      main._SUMMARY_TEXT_CACHE, main._SUMMARY_STATS_RATE, main._AI_RATE, main._AGENT_CACHE,
                      main._SUMMARY_CONTEXT_CACHE):
            cache.clear()
        self.client = TestClient(main.app)

    def patch(self, obj, name, value):
        key = (id(obj), name)
        if key not in self._saved:
            self._saved[key] = (obj, name, getattr(obj, name))
        setattr(obj, name, value)

    def tearDown(self):
        for obj, name, value in self._saved.values():
            setattr(obj, name, value)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _body(resp):
    return json.loads(bytes(resp.body))


# --------------------------------------------------------------------- FIX-1
class TestTopHoldersParsing(_Offline):
    def test_documented_example_parses(self):
        seen = []

        async def fake(path):
            seen.append(path)
            return DOC_TOP_HOLDERS

        self.patch(cg, "_get", fake)
        out = asyncio.run(cg.fetch_top_holders_live(REAL_TOKEN))
        self.assertEqual(out["top10_share_pct"], 39.76)
        self.assertEqual(len(out["holders"]), 2)
        self.assertEqual(out["holders"][0]["address"], "u6PJ8DtQuPFnfmwHbGFULQ4u4EgjDiyYKjVEsynXq2w")
        self.assertEqual(out["holders"][0]["percentage"], 31.0041)
        self.assertEqual(out["holders"][1]["amount"], 87536939.662678)
        self.assertTrue(seen[0].endswith(f"/tokens/{REAL_TOKEN}/top_holders"))

    def test_unexpected_shape_raises_instead_of_guessing(self):
        async def fake(path):
            return {"data": []}  # the list shape the old parser assumed

        self.patch(cg, "_get", fake)
        with self.assertRaises(cg.CoinGeckoError):
            asyncio.run(cg.fetch_top_holders_live(REAL_TOKEN))


class TestTopHoldersStatus(_Offline):
    def _ctx(self, extras):
        ctx = main._agent_ctx(REAL_TOKEN)
        ctx["mode"] = "live"
        ctx["extras"] = extras
        return ctx

    def _endpoint_fails(self, status=403):
        async def boom(address):
            raise cg.CoinGeckoError("plan-gated", status=status)

        self.patch(main, "fetch_top_holders_live", boom)

    def test_fallback_when_overview_has_a_top10_share(self):
        self._endpoint_fails()
        step, result = asyncio.run(main._tool_top_holders(self._ctx({"holders_distribution": {"top_10": "32.9547", "rest": "50.401"}})))
        self.assertEqual(step["status"], "fallback")
        self.assertIn("CoinGeckoError HTTP 403", step["detail"])
        self.assertEqual(result["fallback"], "overview holder distribution")
        self.assertFalse(result["available"])

    def test_unavailable_when_distribution_has_no_top10(self):
        self._endpoint_fails()
        for extras in ({"holders_distribution": {"rest": "100"}}, {"holders_distribution": None}, {}):
            step, result = asyncio.run(main._tool_top_holders(self._ctx(extras)))
            self.assertEqual(step["status"], "unavailable", extras)
            self.assertNotIn("fallback", result)

    def test_parse_bug_is_named_not_blamed_on_the_plan(self):
        async def bug(address):
            raise KeyError("slice")

        self.patch(main, "fetch_top_holders_live", bug)
        step, _ = asyncio.run(main._tool_top_holders(self._ctx({})))
        self.assertIn("KeyError", step["detail"])
        self.assertNotIn("plan", step["detail"])

    def test_ok_path_feeds_the_signals_with_its_own_source(self):
        async def ok(address):
            return {"source": "x", "holders": [], "top10_share_pct": 9.5}

        self.patch(main, "fetch_top_holders_live", ok)
        ctx = self._ctx({"holders_distribution": {"top_10": "60"}})
        step, result = asyncio.run(main._tool_top_holders(ctx))
        self.assertEqual(step["status"], "ok")
        self.assertEqual(result["top10_share_pct"], 9.5)
        signals, _ = main._build_signals(None, {}, ctx["extras"], ctx["holders"])
        self.assertTrue(any("9.5%" in s and "(CoinGecko top holders)" in s for s in signals["positive"]))

    def test_overview_share_is_labelled_as_the_overview(self):
        signals, _ = main._build_signals(None, {}, {"holders_distribution": {"top_10": "9.5"}}, None)
        self.assertTrue(any("holder distribution" in s for s in signals["positive"]))


# ----------------------------------------------------- agent deadline (FIX-2/12)
class TestAgentDeadline(_Offline):
    def test_partial_report_when_budget_runs_out_mid_pipeline(self):
        self.patch(main, "_AGENT_DEADLINE_S", 0.5)

        async def slow(ctx):
            await asyncio.sleep(5)

        self.patch(main, "_tool_mint_authorities", slow)
        t0 = time.monotonic()
        r = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN})
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["agent_mode"], "pipeline-partial")
        self.assertEqual(body["explanation"]["source"], "rules")
        self.assertTrue(body["explanation"]["text"].startswith("Partial report"))
        self.assertEqual(body["steps"][-1]["status"], "partial")
        self.assertIsNotNone(body["score"])  # the risk engine still ran on what was gathered
        self.assertNotIn(SAMPLE_TOKEN, main._AGENT_CACHE)  # FIX-12: partial reports are not cached

    def test_504_when_nothing_was_gathered(self):
        self.patch(main, "_AGENT_DEADLINE_S", 0.5)

        async def slow(ctx):
            await asyncio.sleep(5)

        self.patch(main, "_tool_overview", slow)
        r = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN})
        self.assertEqual(r.status_code, 504)
        self.assertIn("time budget", r.json()["error"])

    def test_complete_report_is_cached(self):
        r = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["agent_mode"], "pipeline")
        self.assertIn(SAMPLE_TOKEN, main._AGENT_CACHE)

    def test_pipeline_gemini_call_is_bounded_by_the_deadline(self):
        os.environ["GEMINI_API_KEY"] = "test-key"

        async def fc_down(contents, tools=None):
            return None, None, "offline"

        async def hangs(facts):
            await asyncio.sleep(30)

        self.patch(main, "_gemini_fc_call", fc_down)
        self.patch(main, "_gemini_explain", hangs)
        self.patch(main, "_AGENT_DEADLINE_S", 10.8)  # > 10s, so the Gemini call is attempted (~9s test)
        t0 = time.monotonic()
        body = _body(asyncio.run(main._run_agent({"token_address": SAMPLE_TOKEN})))
        self.assertLess(time.monotonic() - t0, 10.8)
        self.assertEqual(body["agent_mode"], "pipeline")  # complete data -> not labelled partial
        self.assertEqual(body["explanation"]["source"], "rules")
        self.assertTrue(any("timed out" in s["detail"] for s in body["steps"]))


# --------------------------------------------------------------- FIX-2 / FIX-5
class TestAgentUpstreamAndAddresses(_Offline):
    def _agent_with_cg_status(self, status):
        async def fail(path):
            raise cg.CoinGeckoError("upstream", status=status)

        self.patch(cg, "_get", fail)
        main._AI_RATE.clear()
        return self.client.post("/api/agent", json={"token_address": REAL_TOKEN})

    def test_upstream_failures_are_not_reported_as_not_found(self):
        self.assertEqual(self._agent_with_cg_status(429).status_code, 429)
        self.assertEqual(self._agent_with_cg_status(503).status_code, 502)
        r = self._agent_with_cg_status(404)
        self.assertEqual(r.status_code, 404)
        self.assertIn("not found", r.json()["error"])

    def test_invalid_addresses_are_rejected(self):
        self.assertTrue(main._addr_ok(REAL_TOKEN))
        self.assertTrue(main._addr_ok(SAMPLE_POOL))
        self.assertFalse(main._addr_ok("0OIl" * 10))
        self.assertFalse(main._addr_ok(None))
        self.assertEqual(self.client.post("/api/agent", json={"token_address": "abc?x=1"}).status_code, 400)
        self.assertEqual(self.client.get("/api/diligence/abc%3Fx%3D1").status_code, 400)
        self.assertEqual(self.client.get("/api/token/abc%23frag").status_code, 400)
        self.assertEqual(self.client.get("/api/solana/not-base58!").status_code, 400)
        r = self.client.get("/api/trends", params={"addresses": "a?b", "metric": "price", "range": "24H"})
        self.assertEqual(r.status_code, 400)

    def test_coingecko_paths_are_percent_encoded(self):
        seen = []

        async def capture(path):
            seen.append(path)
            raise cg.CoinGeckoError("x", status=404)

        self.patch(cg, "_get", capture)
        with self.assertRaises(cg.CoinGeckoError):
            asyncio.run(cg.fetch_token_diligence_live("a?b#c"))
        self.assertEqual(len(seen), 3)
        self.assertTrue(all("a%3Fb%23c" in p and "?" not in p and "#" not in p for p in seen))

    def test_ohlcv_requests_empty_intervals(self):  # FIX-8
        seen = []

        async def capture(path):
            seen.append(path)
            return {"data": {"attributes": {"ohlcv_list": []}}}

        self.patch(cg, "_get", capture)
        asyncio.run(cg.fetch_pool_ohlcv_live(POOL_ADDR, "hour", 1, 24))
        self.assertIn("include_empty_intervals=true", seen[0])


# --------------------------------------------------------------------- FIX-11
class TestLiquidityScope(_Offline):
    def test_scope_follows_the_source(self):
        total = main._liquidity_scope({"liquidity_usd": {"value": 1.0, "source": "/onchain/networks/solana/tokens/X"}})
        largest = main._liquidity_scope({"liquidity_usd": {"value": 1.0, "source": "/onchain/networks/solana/tokens/X/pools"}})
        sample = main._liquidity_scope({"liquidity_usd": {"value": 1.0, "source": "SAMPLE"}})
        self.assertIn("total_reserve_in_usd", total[0])
        self.assertEqual(total[1], "total token liquidity (all pools)")
        self.assertIn("largest single pool", largest[0])
        self.assertEqual(largest[1], "largest pool liquidity")
        self.assertIn("SAMPLE", sample[0])

    def _fake_token(self, with_total):
        data_attrs = {"price_usd": "0.5", "volume_usd": {"h24": "1000"}}
        if with_total:
            data_attrs["total_reserve_in_usd"] = "250000"
        pool = {"attributes": {
            "name": "T / SOL", "address": POOL_ADDR, "reserve_in_usd": "120000", "base_token_price_usd": "0.5",
            "pool_created_at": "2026-11-01T00:00:00Z", "volume_usd": {"h24": "1000"},
            "transactions": {"h24": {"buys": 10, "sells": 9}},
        }}

        async def fake(path):
            if "/ohlcv/" in path:
                return {"data": {"attributes": {"ohlcv_list": []}}}
            if path.endswith("/info"):
                return {"data": {"attributes": {"name": "Tee", "symbol": "TEE"}}}
            if path.endswith("/pools"):
                return {"data": [pool]}
            return {"data": {"attributes": data_attrs}}

        async def no_holders(address):
            raise cg.CoinGeckoError("plan-gated", status=403)

        async def no_rpc(address):
            raise main.SolanaRPCError("offline")

        self.patch(cg, "_get", fake)
        self.patch(main, "fetch_top_holders_live", no_holders)
        self.patch(main, "fetch_mint_info_rpc", no_rpc)

    def test_largest_pool_fallback_is_labelled_end_to_end(self):
        self._fake_token(with_total=False)
        memo = asyncio.run(cg.fetch_token_diligence_live(REAL_TOKEN))
        self.assertEqual(memo["liquidity_usd"]["value"], 120000.0)
        self.assertTrue(memo["liquidity_usd"]["source"].endswith("/pools"))
        body = _body(asyncio.run(main._run_agent({"token_address": REAL_TOKEN})))
        self.assertEqual(body["mode"], "live")
        self.assertIn("largest pool liquidity $120,000", body["explanation"]["text"])
        self.assertNotIn("(all pools)", body["explanation"]["text"])

    def test_total_reserve_is_labelled_as_total(self):
        self._fake_token(with_total=True)
        body = _body(asyncio.run(main._run_agent({"token_address": REAL_TOKEN})))
        self.assertIn("total token liquidity (all pools) $250,000", body["explanation"]["text"])

    def test_frontend_uses_the_source_aware_label(self):
        self.assertIn("function liquidityLabel(", main.INDEX_HTML)
        self.assertIn("liquidityLabel(key, field, label)", main.INDEX_HTML)


# ---------------------------------------------------------------------- FIX-6
class TestAgentVerification(_Offline):
    FACTS = {"address": REAL_TOKEN, "facts": {"score": 85, "liquidity_usd": 182450.0, "verdict": "Lower risk signals"}}

    def test_grounded_text_with_disclaimer_passes(self):
        text = ("Observation: The token scores 85 (Lower risk signals) with $182,450 of liquidity.\n"
                "Limits: This is not investment advice.")
        self.assertIsNone(main._agent_verify(text, self.FACTS))

    def test_invented_figure_is_rejected(self):
        self.assertIn("not in the data", main._agent_verify("Observation: The token scores 97.", self.FACTS))

    def test_advice_is_rejected(self):
        self.assertIn("advice", main._agent_verify("Interpretation: You should buy this token now.", self.FACTS))

    def test_fc_draft_failing_verification_falls_back_to_labelled_rules(self):
        os.environ["GEMINI_API_KEY"] = "test-key"
        turns = iter([
            {"role": "model", "parts": [{"functionCall": {"name": "get_token_overview", "args": {}}},
                                        {"functionCall": {"name": "calculate_risk_signals", "args": {}}}]},
            {"role": "model", "parts": [{"text": "Observation: Liquidity is $9,999,999.\nInterpretation: x\nRisks: x\nLimits: x"}]},
        ])

        async def fake_fc(contents, tools=None):
            return next(turns), "gemini-test", None

        self.patch(main, "_gemini_fc_call", fake_fc)
        body = _body(asyncio.run(main._run_agent({"token_address": SAMPLE_TOKEN})))
        self.assertEqual(body["agent_mode"], "function-calling")
        self.assertEqual(body["explanation"]["source"], "rules")
        self.assertTrue(any(s["status"] == "fallback" and "rejected" in s["detail"] for s in body["steps"]))

    def test_buys_and_sells_unknown_does_not_trip_the_advice_filter(self):
        signals, _ = main._build_signals(main.score_pool({"liquidity_usd": 1e5, "txns_24h": {}}), {}, {}, None)
        line = next(u for u in signals["unknowns"] if "counts" in u)
        self.assertIsNone(main._SUMMARY_ADVICE_RE.search(line))


# ------------------------------------------------------------ FIX-3a/7/9/4
class TestSummaryHonesty(_Offline):
    def test_failed_ohlcv_is_not_loaded_and_not_cached(self):
        async def fail(*args, **kwargs):
            raise cg.CoinGeckoError("rate limited", status=429)

        self.patch(main, "fetch_pool_ohlcv_live", fail)

        async def run(deadline):
            return await main._summary_candles(POOL_ADDR, "24H", "live", asyncio.Semaphore(2), deadline)

        self.assertIsNone(asyncio.run(run(time.monotonic() + 10))[2])
        self.assertIsNone(asyncio.run(run(time.monotonic() - 1))[2])  # deadline already passed
        self.assertNotIn((POOL_ADDR, "24H"), main._SUMMARY_OHLCV_CACHE)

    def test_unfetched_evidence_is_dropped(self):
        ctx = {"evidence": {"a": {"coin": {}}, "b": {"coin": {}, "categories": {"available": False}}}}
        main._summary_drop_unfetched(ctx)
        self.assertEqual(list(ctx["evidence"]), ["b"])

    def test_client_snapshot_is_rescored_typechecked_and_labelled(self):
        snap = {"address": POOL_ADDR, "name": "Fake / SOL", "score": 100, "verdict": "Lower risk signals",
                "liquidity_usd": 500, "volume_24h_usd": "lots", "age_hours": 0.2, "price_usd": 1.0,
                "txns_24h": {"buys": 3, "sells": 0}}
        picked, skipped = asyncio.run(main._summary_resolve_custom(
            [POOL_ADDR, "bad?addr"], [snap, {"address": "bad?addr", "score": 1}], [], "live"))
        self.assertEqual(skipped, ["bad?addr"])
        pool = picked[0][0]
        self.assertLess(pool["score"], 40)
        self.assertEqual(pool["verdict"], "Higher risk signals")
        self.assertIsNone(pool["volume_24h_usd"])
        self.assertEqual(pool["data_origin"], "your imported snapshot")

    def test_cache_key_includes_custom_snapshots(self):
        a = main._summary_cache_key("custom", 10, [POOL_ADDR], [{"address": POOL_ADDR, "liquidity_usd": 1}])
        b = main._summary_cache_key("custom", 10, [POOL_ADDR], [{"address": POOL_ADDR, "liquidity_usd": 2}])
        self.assertNotEqual(a, b)
        self.assertEqual(main._summary_cache_key("auto", 10, [], [{"x": 1}]), main._summary_cache_key("auto", 10, [], []))

    def test_trends_explain_feed_failure_keeps_live_ohlcv(self):  # FIX-4
        os.environ["COINGECKO_API_KEY"] = "test"

        async def feed_down():
            raise cg.CoinGeckoError("down", status=503)

        async def candles(addr, timeframe, aggregate, limit):
            return [{"t": "2026-12-09T00:00:00+00:00", "c": 1.0, "v": 10.0},
                    {"t": "2026-12-09T01:00:00+00:00", "c": 1.1, "v": 20.0}]

        self.patch(main, "_summary_feed", feed_down)
        self.patch(main, "fetch_pool_ohlcv_live", candles)
        body = self.client.post("/api/trends/explain", json={"addresses": [POOL_ADDR], "metric": "price", "range": "24H"}).json()
        self.assertEqual(body["facts"]["mode"], "live")
        self.assertEqual(body["facts"]["pools"][0]["pct_change"], 10.0)


# --------------------------------------------------------------------- FIX-10
class TestClientIp(_Offline):
    def _req(self, headers):
        return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                        "client": ("10.0.0.1", 1234)})

    def test_forwarded_ip_is_used_only_on_vercel(self):
        req = self._req({"x-forwarded-for": "203.0.113.7, 10.0.0.1"})
        self.assertEqual(main._client_ip(req), "10.0.0.1")
        os.environ["VERCEL"] = "1"
        self.assertEqual(main._client_ip(req), "203.0.113.7")


# --------------------------------------------------------------------- FIX-14
class TestSolanaRedaction(_Offline):
    SECRET_URL = "https://rpc.example.com/?api-key=SECRET123"

    def test_rpc_errors_do_not_echo_the_url(self):
        os.environ["SOLANA_RPC_URL"] = self.SECRET_URL

        async def boom(client, url, **kwargs):
            raise httpx.ConnectError(f"connection failed for {url}")

        self.patch(httpx.AsyncClient, "post", boom)
        with self.assertRaises(sol.SolanaRPCError) as cm:
            asyncio.run(sol.fetch_mint_info_rpc(REAL_TOKEN))
        self.assertNotIn("SECRET123", str(cm.exception))
        self.assertIn("ConnectError", str(cm.exception))

    def test_source_names_the_host_only(self):
        os.environ["SOLANA_RPC_URL"] = self.SECRET_URL
        account = base64.b64encode(bytes(82)).decode()

        class _Resp:
            def raise_for_status(self):
                return None

            def json(self):
                return {"result": {"value": {"owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "data": [account, "base64"]}}}

        async def ok(client, url, **kwargs):
            return _Resp()

        self.patch(httpx.AsyncClient, "post", ok)
        info = asyncio.run(sol.fetch_mint_info_rpc(REAL_TOKEN))
        self.assertEqual(info["source"], "Solana RPC getAccountInfo (rpc.example.com)")


# --------------------------------------------------------------------- FIX-13
class TestFrontendEscaping(unittest.TestCase):
    def test_previously_unescaped_spots_are_escaped(self):
        html = main.INDEX_HTML
        self.assertIn("data-address=\"' + escHtml(s.address)", html)
        self.assertIn("${escHtml(source)}", html)
        self.assertIn("${escHtml(value)}", html)
        self.assertIn("${escHtml(txns.buys ?? 'n/a')}", html)


if __name__ == "__main__":
    unittest.main()

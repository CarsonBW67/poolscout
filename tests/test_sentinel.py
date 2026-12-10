"""Sentinel (v4 monitoring tab) offline tests - stdlib unittest, also collected by pytest.

Covers: path construction + parsing for the 5 new CoinGecko endpoints, the
pure event-diff function (one test per rule, the authority-change CRITICAL
case and the no-change case), GET /api/sentinel/check in SAMPLE mode and
with failing sources (never a 500), and POST /api/sentinel/explain's
labelled rule-based fallback and Gemini grounding checks. CoinGecko, Solana
RPC and Gemini are stubbed - nothing touches the network.

Run from the repo root:  python -m pytest -q   (or python -m unittest discover -s tests -v)
"""
import asyncio
import copy
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import app.coingecko as cg  # noqa: E402
import app.main as main  # noqa: E402
from app.solana import SolanaRPCError  # noqa: E402

SAMPLE_TOKEN = "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
SAMPLE_POOL = "SampLe1WifSoLPooLAddre55xxxxxxxxxxxxxxxxxx"
REAL_TOKEN = "Dfh5DzRgSvvCFDoYc2ciTkMrbDfRKybA4SoFbPmApump"  # valid base58, not a sample
POOL_ADDR = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"  # valid base58, not a sample
AUTH_A = "9wFFyRfZBsuAha4YcuxcXLKwMxJR43S7fPfQLusDBzvT"
_ENV_KEYS = ("GEMINI_API_KEY", "COINGECKO_API_KEY", "COINGECKO_API_PLAN", "VERCEL", "SOLANA_RPC_URL")
SECTIONS = ("price", "liquidity", "top_holders", "holders", "authorities", "liquidity_events", "trades")


def _raw_pool(addr, reserve="120000", price="0.5"):
    return {
        "id": "solana_" + addr, "type": "pool",
        "attributes": {"name": "TKN / SOL", "address": addr, "reserve_in_usd": reserve,
                       "base_token_price_usd": price, "pool_created_at": "2026-12-01T00:00:00Z",
                       "volume_usd": {"h24": "24000"}, "transactions": {"h24": {"buys": 30, "sells": 10}}},
        "relationships": {"base_token": {"data": {"id": "solana_" + REAL_TOKEN}}},
    }


# CoinGecko's documented response examples (docs.coingecko.com), trimmed.
DOC_LIQ_EVENTS = {"data": [{"id": "x", "type": "liquidity_event", "attributes": {
    "block_number": 457611113, "tx_hash": "ya1Eo", "block_timestamp": "2026-10-16T10:53:26Z", "kind": "remove",
    "base_token_amount": "131587980.65415", "quote_token_amount": "187.258906", "volume_in_usd": "38593.231589"}}],
    "meta": {"next_cursor": None}}
DOC_TRADES = {"data": [
    {"id": "a", "type": "trade", "attributes": {"block_timestamp": "2026-05-28T04:43:59Z", "kind": "buy",
                                                 "volume_in_usd": "17.9381480394748", "is_anomalous": False}},
    {"id": "b", "type": "trade", "attributes": {"block_timestamp": "2026-05-28T04:43:58Z", "kind": "sell",
                                                 "volume_in_usd": "116.513335341116", "is_anomalous": False}},
    {"id": "c", "type": "trade", "attributes": {"block_timestamp": "2026-05-28T04:43:57Z", "kind": "sell",
                                                 "volume_in_usd": "999999", "is_anomalous": True}},
], "meta": {"next_cursor": None}}
DOC_HOLDERS_CHART = {"data": {"id": "h", "type": "token_holders_snapshot", "attributes": {
    "token_holders_list": [["2026-04-29T00:00:00.000Z", 52865], ["2026-04-28T00:00:00.000Z", 52790]]}}}
DOC_TOP_HOLDERS = {"data": {"attributes": {"holders": [
    {"address": "u6PJ8DtQuPFnfmwHbGFULQ4u4EgjDiyYKjVEsynXq2w", "amount": "310021323.4", "percentage": "31.0041"},
    {"address": "28RWPC6XPxSxUVjd27KiNRtcHVxKtd6cjms7eBcxiqdV", "amount": "87536939.6", "percentage": "8.7543"}]}}}


def _price_payload(addr, value="0.0123"):
    return {"data": {"id": "p", "type": "simple_token_price", "attributes": {"token_prices": {addr: value}}}}


class _Offline(unittest.TestCase):
    """CoinGecko offline (every call 404s), no Gemini key, Sentinel caches cleared."""

    def setUp(self):
        self._saved = {}
        self._env = {k: os.environ.get(k) for k in _ENV_KEYS}
        for k in _ENV_KEYS:
            os.environ.pop(k, None)

        async def not_found(path):
            raise cg.CoinGeckoError("offline test", status=404)

        self.patch(cg, "_get", not_found)
        for cache in (main._SENTINEL_CHECK_CACHE, main._SENTINEL_CHECK_RATE, main._SENTINEL_EXPLAIN_CACHE, main._AI_RATE):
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


# ------------------------------------------------------------ 1. endpoint paths
class TestSentinelEndpointPaths(_Offline):
    def _capture(self, payload):
        seen = []

        async def fake(path):
            seen.append(path)
            return payload

        self.patch(cg, "_get", fake)
        return seen

    def test_pool_liquidity_events_path_and_parse(self):
        self.assertEqual(cg.ENDPOINTS["pool_liquidity_events"], "/onchain/networks/solana/pools/{pool_address}/liquidity_events")
        seen = self._capture(DOC_LIQ_EVENTS)
        out = asyncio.run(cg.fetch_pool_liquidity_events_live(POOL_ADDR))
        self.assertEqual(seen, [f"/onchain/networks/solana/pools/{POOL_ADDR}/liquidity_events"])
        self.assertEqual(out["source"], seen[0])
        self.assertEqual(out["events"][0]["kind"], "remove")
        self.assertAlmostEqual(out["events"][0]["volume_usd"], 38593.231589)
        self.assertTrue(out["events"][0]["time"].startswith("2026-10-16T10:53:26"))

    def test_token_trades_path_and_parse(self):
        self.assertEqual(cg.ENDPOINTS["token_trades"], "/onchain/networks/solana/tokens/{token_address}/trades")
        seen = self._capture(DOC_TRADES)
        out = asyncio.run(cg.fetch_token_trades_live(REAL_TOKEN))
        self.assertEqual(seen, [f"/onchain/networks/solana/tokens/{REAL_TOKEN}/trades"])
        self.assertEqual([t["kind"] for t in out["trades"]], ["buy", "sell"])  # anomalous trade dropped, newest first

    def test_token_holders_chart_path_and_parse(self):
        self.assertEqual(cg.ENDPOINTS["token_holders_chart"], "/onchain/networks/solana/tokens/{token_address}/holders_chart")
        seen = self._capture(DOC_HOLDERS_CHART)
        out = asyncio.run(cg.fetch_token_holders_chart_live(REAL_TOKEN))
        self.assertEqual(seen, [f"/onchain/networks/solana/tokens/{REAL_TOKEN}/holders_chart"])
        self.assertEqual(out["latest"]["holders"], 52865)  # latest point, after sorting oldest-first
        self.assertEqual([p["holders"] for p in out["points"]], [52790, 52865])

    def test_token_price_simple_path_and_parse(self):
        self.assertEqual(cg.ENDPOINTS["token_price_simple"], "/onchain/simple/networks/solana/token_price/{addresses}")
        seen = self._capture(_price_payload(REAL_TOKEN))
        out = asyncio.run(cg.fetch_token_price_simple_live([REAL_TOKEN, POOL_ADDR]))
        self.assertEqual(seen, [f"/onchain/simple/networks/solana/token_price/{REAL_TOKEN},{POOL_ADDR}"])
        self.assertEqual(out["prices"][REAL_TOKEN], 0.0123)
        self.assertIsNone(out["prices"][POOL_ADDR])  # absent = None, never invented

    def test_pool_state_path_and_parse(self):
        self.assertEqual(cg.ENDPOINTS["pool_state"], "/onchain/networks/solana/pools/{address}")
        seen = self._capture({"data": _raw_pool(POOL_ADDR, reserve="98765.4")})
        out = asyncio.run(cg.fetch_pool_state_live(POOL_ADDR))
        self.assertEqual(seen, [f"/onchain/networks/solana/pools/{POOL_ADDR}"])
        self.assertEqual(out["pool"]["liquidity_usd"], 98765.4)

    def test_paths_percent_encode_caller_values(self):
        paths = cg.sentinel_paths("abc/../x?y=1", "p?q")
        self.assertNotIn("?", paths["token_trades"])
        self.assertNotIn("/../", paths["token_holders_chart"])
        self.assertTrue(paths["pool_state"].endswith("/pools/p%3Fq"))

    def test_unexpected_shapes_raise_not_fabricate(self):
        self._capture({"data": None})
        for coro in (cg.fetch_pool_liquidity_events_live(POOL_ADDR), cg.fetch_token_trades_live(REAL_TOKEN),
                     cg.fetch_token_holders_chart_live(REAL_TOKEN), cg.fetch_token_price_simple_live([REAL_TOKEN]),
                     cg.fetch_pool_state_live(POOL_ADDR)):
            with self.assertRaises(cg.CoinGeckoError):
                asyncio.run(coro)


# ------------------------------------------------------------ 2. pure diff
def _snap(checked_at="2026-12-10T08:00:00+00:00", mode="live", liq=100_000.0, price=1.0, top10=30.0,
          holders=10_000, mint=None, freeze=None, sell_share=40.0, trades=20, liq_events=None, pool=POOL_ADDR):
    def sec(endpoint, **kw):
        return {"available": True, "endpoint": endpoint, "source": "/" + endpoint, **kw}

    sv = round(1000 * sell_share / 100.0, 2)
    return {
        "token_address": REAL_TOKEN, "checked_at": checked_at, "mode": mode,
        "main_pool": {"available": True, "address": pool},
        "sections": {
            "price": sec("token_price_simple", value_usd=price),
            "liquidity": sec("pool_state", value_usd=liq, pool_address=pool),
            "top_holders": sec("top_holders", top10_share_pct=top10),
            "holders": sec("token_holders_chart", count=holders),
            "authorities": sec("Solana RPC getAccountInfo", mint_authority=mint, freeze_authority=freeze),
            "liquidity_events": sec("pool_liquidity_events", events=liq_events or []),
            "trades": sec("token_trades", count=trades, sell_share_pct=sell_share, sell_volume_usd=sv,
                          buy_volume_usd=round(1000 - sv, 2), buy_count=10, sell_count=10),
        },
    }


T0, T1, T2 = "2026-12-10T08:00:00+00:00", "2026-12-10T08:15:00+00:00", "2026-12-10T08:30:00+00:00"


class TestSentinelDiff(unittest.TestCase):
    def _rules(self, out):
        return [e["rule"] for e in out["events"]]

    def test_no_change_no_events(self):
        base = _snap(T0)
        out = main.sentinel_diff(base, base, _snap(T1))
        self.assertEqual(out["events"], [])
        self.assertIsNone(out["severity"])

    def test_liquidity_drop_warning(self):
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq=75_000.0))  # -25%
        ev = out["events"][0]
        self.assertEqual((ev["rule"], ev["severity"]), ("liquidity_drop", "warning"))
        self.assertIn("25.0%", ev["message"])
        self.assertTrue(all(x["endpoint"] for x in ev["evidence"]))

    def test_liquidity_drop_critical_at_40_pct(self):
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq=55_000.0))  # -45%
        self.assertEqual(out["events"][0]["severity"], "critical")
        self.assertEqual(out["severity"], "critical")

    def test_small_liquidity_drop_does_not_fire(self):
        self.assertEqual(main.sentinel_diff(_snap(T0), None, _snap(T1, liq=85_000.0))["events"], [])  # -15%

    def test_large_remove_event_since_last_check_warning(self):
        events = [{"kind": "remove", "volume_usd": 18_000.0, "time": "2026-12-10T08:10:00+00:00"},  # 18% of 100K, new
                  {"kind": "remove", "volume_usd": 50_000.0, "time": "2026-12-10T07:00:00+00:00"},  # before last check
                  {"kind": "add", "volume_usd": 90_000.0, "time": "2026-12-10T08:11:00+00:00"}]
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq_events=events))
        ev = out["events"][0]
        self.assertEqual((ev["rule"], ev["severity"]), ("liquidity_drop", "warning"))
        self.assertIn("$18.0K", ev["message"])
        self.assertNotIn("$50.0K", ev["message"])  # an event already seen at the last check never re-fires

    def test_price_move_warning_both_directions(self):
        up = main.sentinel_diff(_snap(T0), None, _snap(T1, price=1.3))
        down = main.sentinel_diff(_snap(T0), None, _snap(T1, price=0.7))
        self.assertEqual(self._rules(up), ["price_move"])
        self.assertEqual(self._rules(down), ["price_move"])
        self.assertIn("+30.0%", up["events"][0]["message"])
        self.assertEqual(main.sentinel_diff(_snap(T0), None, _snap(T1, price=1.2))["events"], [])  # +20%

    def test_top10_share_rise_warning_fires_once(self):
        base = _snap(T0, top10=30.0)
        first = main.sentinel_diff(base, base, _snap(T1, top10=36.0))
        self.assertEqual(self._rules(first), ["top10_concentration"])
        self.assertEqual(first["events"][0]["severity"], "warning")
        again = main.sentinel_diff(base, _snap(T1, top10=36.0), _snap(T2, top10=36.5))
        self.assertEqual(again["events"], [])  # still crossed - no repeat alert

    def test_holder_count_drop_warning(self):
        out = main.sentinel_diff(_snap(T0, holders=10_000), None, _snap(T1, holders=8_800))  # -12%
        ev = out["events"][0]
        self.assertEqual((ev["rule"], ev["severity"]), ("holder_drop", "warning"))
        self.assertIn("8,800", ev["message"])

    def test_authority_change_is_critical(self):
        base = _snap(T0, mint=None, freeze=None)
        out = main.sentinel_diff(base, base, _snap(T1, mint=AUTH_A))
        ev = out["events"][0]
        self.assertEqual((ev["rule"], ev["severity"]), ("authority_change", "critical"))
        self.assertEqual(out["severity"], "critical")
        self.assertIn("mint authority changed", ev["message"])
        # unchanged on the next check -> no repeat; reverting freeze too would be a NEW change
        self.assertEqual(main.sentinel_diff(base, _snap(T1, mint=AUTH_A), _snap(T2, mint=AUTH_A))["events"], [])

    def test_sell_pressure_is_info_and_evidence_only(self):
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, sell_share=80.0))
        ev = out["events"][0]
        self.assertEqual((ev["rule"], ev["severity"]), ("sell_pressure", "info"))
        self.assertIn("Recent trades skew to sells", ev["message"])
        self.assertIsNone(main._SENTINEL_ACCUSE_RE.search(ev["message"]))
        self.assertEqual(main.sentinel_diff(_snap(T0), None, _snap(T1, sell_share=60.0))["events"], [])

    def test_unavailable_inputs_are_skipped_not_guessed(self):
        cur = _snap(T1, liq=10.0)
        cur["sections"]["liquidity"] = {"available": False, "endpoint": "pool_state", "source": None, "reason": "HTTP 500"}
        out = main.sentinel_diff(_snap(T0), None, cur)
        self.assertNotIn("liquidity_drop", self._rules(out))
        self.assertIn("liquidity_drop", [s["rule"] for s in out["skipped"]])

    def test_mode_change_skips_every_rule(self):
        out = main.sentinel_diff(_snap(T0, mode="sample"), None, _snap(T1, liq=1.0, mint=AUTH_A))
        self.assertEqual(out["events"], [])
        self.assertEqual(len(out["skipped"]), len(main.SENTINEL_RULE_IDS))

    def test_events_sorted_by_severity(self):
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, mint=AUTH_A, price=2.0, sell_share=90.0))
        self.assertEqual([e["severity"] for e in out["events"]], ["critical", "warning", "info"])

    def test_diff_route_uses_the_pure_function(self):
        client = TestClient(main.app)
        r = client.post("/api/sentinel/diff", json={"baseline": _snap(T0), "last": None, "current": _snap(T1, price=2.0)})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([e["rule"] for e in r.json()["events"]], ["price_move"])
        self.assertEqual(client.post("/api/sentinel/diff", json={"baseline": "x", "current": {}}).status_code, 400)


# ------------------------------------------------------------ 3. /api/sentinel/check
class TestSentinelCheck(_Offline):
    def test_sample_mode_shape_all_sections_present(self):
        r = self.client.get("/api/sentinel/check", params={"address": SAMPLE_TOKEN})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["mode"], "sample")
        self.assertEqual(body["token_address"], SAMPLE_TOKEN)
        self.assertTrue(body["checked_at"])
        self.assertEqual(body["main_pool"]["address"], SAMPLE_POOL)
        self.assertEqual(set(body["sections"]), set(SECTIONS))
        for name, sec in body["sections"].items():
            self.assertIn("available", sec, name)
            self.assertTrue(sec.get("endpoint"), name)
            self.assertEqual(sec.get("source"), "SAMPLE", name)  # SAMPLE data always labelled SAMPLE
        s = body["sections"]
        for name in ("top_holders", "authorities"):  # same rule as the agent: not queried in SAMPLE mode
            self.assertFalse(s[name]["available"])
            self.assertEqual(s[name]["reason"], "not queried in SAMPLE mode")
        self.assertEqual(s["price"]["value_usd"], 1.84)
        self.assertEqual(s["liquidity"]["value_usd"], 182_450.0)
        self.assertEqual(s["holders"]["count"], 186_420)
        self.assertEqual(s["trades"]["count"], 20)
        self.assertTrue(s["liquidity_events"]["events"])
        self.assertIn("monitors while this page is open", body["note"])

    def test_two_sample_checks_fire_no_events(self):
        a = self.client.get("/api/sentinel/check", params={"address": SAMPLE_TOKEN}).json()
        main._SENTINEL_CHECK_CACHE.clear()
        b = self.client.get("/api/sentinel/check", params={"address": SAMPLE_TOKEN}).json()
        self.assertEqual(main.sentinel_diff(a, a, b)["events"], [])

    def test_invalid_address_rejected(self):
        self.assertEqual(self.client.get("/api/sentinel/check", params={"address": "not valid!"}).status_code, 400)
        self.assertEqual(self.client.get("/api/sentinel/check").status_code, 400)

    def test_live_one_failed_source_is_unavailable_not_500(self):
        async def fake_get(path):
            if path.endswith(f"/tokens/{REAL_TOKEN}/pools"):
                return {"data": [_raw_pool(POOL_ADDR)]}
            if path.endswith(f"/pools/{POOL_ADDR}/liquidity_events"):
                return DOC_LIQ_EVENTS
            if path.endswith(f"/pools/{POOL_ADDR}"):
                return {"data": _raw_pool(POOL_ADDR, reserve="111000")}
            if path.endswith("/trades"):
                raise cg.CoinGeckoError("upstream", status=500)
            if path.endswith("/holders_chart"):
                return DOC_HOLDERS_CHART
            if "/token_price/" in path:
                return _price_payload(REAL_TOKEN)
            if path.endswith("/top_holders"):
                return DOC_TOP_HOLDERS
            raise cg.CoinGeckoError("unexpected path " + path, status=404)

        async def rpc_down(address):
            raise SolanaRPCError("Solana RPC request failed (ConnectError)")

        self.patch(cg, "_get", fake_get)
        self.patch(main, "fetch_mint_info_rpc", rpc_down)
        r = self.client.get("/api/sentinel/check", params={"address": REAL_TOKEN})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["mode"], "live")
        s = body["sections"]
        self.assertFalse(s["trades"]["available"])
        self.assertIn("HTTP 500", s["trades"]["reason"])
        self.assertFalse(s["authorities"]["available"])
        self.assertEqual(s["authorities"]["reason"], "Solana RPC read failed")
        self.assertEqual(s["liquidity"]["value_usd"], 111000.0)
        self.assertEqual(s["liquidity"]["source"], f"/onchain/networks/solana/pools/{POOL_ADDR}")
        self.assertEqual(s["price"]["endpoint"], "token_price_simple")
        self.assertEqual(s["holders"]["count"], 52865)
        self.assertAlmostEqual(s["top_holders"]["top10_share_pct"], 39.76)
        self.assertEqual(s["liquidity_events"]["events"][0]["kind"], "remove")

    def test_everything_failing_is_still_200_and_labelled(self):
        async def rpc_down(address):
            raise SolanaRPCError("x")

        self.patch(main, "fetch_mint_info_rpc", rpc_down)
        r = self.client.get("/api/sentinel/check", params={"address": REAL_TOKEN})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["mode"], "unavailable")
        self.assertFalse(body["main_pool"]["available"])
        self.assertTrue(all(not s["available"] for s in body["sections"].values()))

    def test_snapshot_crash_is_not_a_500(self):
        async def boom(address):
            raise RuntimeError("unexpected")

        self.patch(main, "_sentinel_snapshot", boom)
        r = self.client.get("/api/sentinel/check", params={"address": SAMPLE_TOKEN})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["mode"], "unavailable")
        self.assertEqual(set(r.json()["sections"]), set(SECTIONS))

    def test_rules_route_exposes_named_thresholds(self):
        body = self.client.get("/api/sentinel/rules").json()
        self.assertEqual([x["id"] for x in body["rules"]], list(main.SENTINEL_RULE_IDS))
        self.assertEqual(body["intervals_min"], [5, 15, 30])
        self.assertIn("20%", body["rules"][0]["threshold"])

    def test_frontend_tab_and_honesty_note_present(self):
        html = main.INDEX_HTML
        self.assertIn("showTab('sentinel')", html)
        self.assertIn("Sentinel v1 monitors while this page is open.", html)
        self.assertIn("'poolscout_sentinel_watchlist'", html)
        self.assertEqual(html.count('<nav class="tabs">'), 1)


# ------------------------------------------------------------ 4. /api/sentinel/explain
def _events():
    out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq=60_000.0, mint=AUTH_A))
    return out["events"]


class TestSentinelExplain(_Offline):
    def _post(self, events=None):
        return self.client.post("/api/sentinel/explain", json={
            "token": {"address": REAL_TOKEN, "name": "Pippin", "symbol": "PIPPIN"}, "mode": "live",
            "events": _events() if events is None else events})

    def test_rule_based_fallback_without_gemini(self):
        r = self._post()
        self.assertEqual(r.status_code, 200)
        b = r.json()
        self.assertEqual((b["source"], b["summary_mode"]), ("rules", "rule-based"))
        self.assertIsNone(b["model"])
        self.assertIn("GEMINI_API_KEY not set", b["note"])
        self.assertTrue(b["text"].startswith("Rule-based alert for PIPPIN (LIVE data): 2 event(s) fired."))
        self.assertIn("CRITICAL · Mint/freeze authority changed", b["text"])
        self.assertIn("40.0%", b["text"])  # the fired event's own figure
        self.assertEqual(b["severity"], "critical")
        self.assertEqual(b["severity_source"], "rules")
        self.assertEqual(main._summary_ungrounded(b["text"], b["facts"]), [])

    def test_invalid_events_rejected(self):
        self.assertEqual(self._post(events=[]).status_code, 400)
        self.assertEqual(self._post(events=[{"rule": "made_up", "severity": "warning"}]).status_code, 400)

    def _gemini(self, text):
        os.environ["GEMINI_API_KEY"] = "test-key"

        async def fake(prompt):
            return text, "gemini-test"

        self.patch(main, "_gemini_generate", fake)

    def test_gemini_with_invented_figure_falls_back(self):
        self._gemini("Liquidity fell 77.7% in an hour. The mint authority may have changed.")
        b = self._post().json()
        self.assertEqual(b["summary_mode"], "rule-based")
        self.assertIn("not in the alert evidence", b["note"])

    def test_gemini_accusation_falls_back(self):
        self._gemini("Main-pool liquidity fell 40.0% since the last check. This looks like a rug pull.")
        b = self._post().json()
        self.assertEqual(b["summary_mode"], "rule-based")
        self.assertIn("accusatory", b["note"])

    def test_grounded_hedged_gemini_briefing_accepted(self):
        self._gemini("Main-pool liquidity fell 40.0% since the last check, from $100.0K to $60.0K. "
                     "The direct Solana RPC read also shows a mint authority that was revoked at baseline, which may "
                     "allow new supply to be minted. Neither change explains its own cause.")
        b = self._post().json()
        self.assertEqual((b["source"], b["summary_mode"], b["model"]), ("gemini", "gemini", "gemini-test"))
        self.assertEqual(b["severity"], "critical")


if __name__ == "__main__":
    unittest.main()

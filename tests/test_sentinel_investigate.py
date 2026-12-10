"""TailLens P1 offline tests: Sentinel alerts trigger an AI investigation
(stdlib unittest; also collected by pytest).

POST /api/sentinel/investigate reuses the Research Agent's tools for one
alert. CoinGecko, Solana RPC and Gemini are stubbed - nothing touches the
network. Covers: warning/critical alerts auto-investigate, info alerts do
not, the 30-minute token + rule cooldown, grounding rejection -> labelled
rule-based report, the five-section report shape, SAMPLE labelling, input
validation, rate limiting, and the frontend wiring (alert stays intact,
bounded storage, Discord unchanged, no blue outline).
"""
import asyncio
import os
import re
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import app.coingecko as cg  # noqa: E402
import app.main as main  # noqa: E402

TOKEN = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"   # BONK mint (valid base58)
POOL_A = "PooLAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"[:44]
POOL_B = "PooLBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"[:44]
AUTH = "AuthXyz1111111111111111111111111111111111111"[:44]
WIF = "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx"     # built-in SAMPLE token
T0, T1 = "2026-12-10T08:00:00+00:00", "2026-12-10T08:15:00+00:00"
SECTIONS = ("what_changed", "data_shows", "possible_explanations", "unknowns", "observed_at")
_ENV_KEYS = ("GEMINI_API_KEY", "COINGECKO_API_KEY", "COINGECKO_API_PLAN", "VERCEL", "SOLANA_RPC_URL")
INFO_PATH = f"/onchain/networks/solana/tokens/{TOKEN}/info"
DATA_PATH = f"/onchain/networks/solana/tokens/{TOKEN}"
POOLS_PATH = f"/onchain/networks/solana/tokens/{TOKEN}/pools"


def _snap(t, mode="live", liq=100_000.0, price=1.0, mint=None, top10=30.0, sell_share=40.0, token=TOKEN):
    src = "SAMPLE" if mode == "sample" else "/x"

    def sec(ep, **kw):
        return dict(available=True, endpoint=ep, source=src, **kw)

    return {"token_address": token, "checked_at": t, "mode": mode, "sections": {
        "liquidity": sec("pool_state", value_usd=liq, pool_address="P1"),
        "price": sec("token_price_simple", value_usd=price),
        "authorities": sec("Solana RPC getAccountInfo", mint_authority=mint, freeze_authority=None),
        "top_holders": sec("top_holders", top10_share_pct=top10),
        "trades": sec("token_trades", count=20, buy_count=8, sell_count=12, buy_volume_usd=2_000.0,
                      sell_volume_usd=2_000.0 * sell_share / (100 - sell_share), sell_share_pct=sell_share),
    }}


def _events(kind, token=TOKEN, mode="live"):
    base = _snap(T0, mode=mode, token=token)
    cur = {
        "liquidity": dict(liq=75_000.0),        # -25% -> warning
        "liquidity_critical": dict(liq=60_000.0),  # -40% -> critical
        "authority": dict(mint=AUTH),           # authority change -> critical
        "price": dict(price=1.3),               # +30% -> warning
        "top10": dict(top10=36.0),              # +6pp -> warning
        "sell": dict(sell_share=80.0),          # -> info only
    }[kind]
    events = main.sentinel_diff(base, None, _snap(T1, mode=mode, token=token, **cur))["events"]
    assert events, kind
    return events


def _live_memo():
    def f(v, s):
        return {"value": v, "source": s}

    pools = [
        {"name": "BONK / SOL", "address": POOL_A, "token_address": TOKEN, "liquidity_usd": 200_000.0, "age_hours": 400.0,
         "volume_24h_usd": 96_000.0, "volume_1h_usd": 12_000.0, "volume_6h_usd": 30_000.0, "price_usd": 0.0000182,
         "price_change_24h_pct": 4.0, "price_change_1h_pct": 1.0, "price_change_6h_pct": 2.0,
         "txns_24h": {"buys": 300, "sells": 280}, "source": POOLS_PATH},
        {"name": "BONK / USDC", "address": POOL_B, "token_address": TOKEN, "liquidity_usd": 50_000.0, "age_hours": 6.0,
         "volume_24h_usd": 20_000.0, "price_usd": 0.0000182, "txns_24h": {"buys": 40, "sells": 30}, "source": POOLS_PATH},
    ]
    return {
        "name": f("Bonk", INFO_PATH), "symbol": f("BONK", INFO_PATH), "address": f(TOKEN, INFO_PATH),
        "price_usd": f(0.0000182, DATA_PATH), "market_cap_usd": f(1.2e9, DATA_PATH), "fdv_usd": f(1.3e9, DATA_PATH),
        "liquidity_usd": f(250_000.0, DATA_PATH), "volume_24h_usd": f(116_000.0, DATA_PATH),
        "pool_age_hours": f(400.0, POOLS_PATH), "gt_score": f(80.0, INFO_PATH), "pools_found": f(2, POOLS_PATH),
        "pools": pools,
        "extras": {"holders_count": 900_000, "holders_distribution": {"top_10": "35.0"},
                   "mint_authority": "no", "freeze_authority": "no"},
    }


class _Base(unittest.TestCase):
    """CoinGecko offline (404) unless a test installs the live fixture, no Gemini key,
    caches / rate buckets / cooldowns cleared. self.patch() swaps an attribute."""

    def setUp(self):
        self._saved = {}
        self._env = {k: os.environ.get(k) for k in _ENV_KEYS}
        for k in _ENV_KEYS:
            os.environ.pop(k, None)

        async def not_found(path):
            raise cg.CoinGeckoError("offline test", status=404)

        self.patch(cg, "_get", not_found)
        for cache in (main._AI_RATE, main._AGENT_CACHE, main._SENTINEL_INVESTIGATE_COOLDOWN, main._SENTINEL_EXPLAIN_CACHE):
            cache.clear()
        self.calls = {"overview": 0, "holders": 0, "rpc": 0, "ohlcv": 0}
        real_overview = main._tool_overview

        async def counting_overview(ctx):
            self.calls["overview"] += 1
            return await real_overview(ctx)

        self.patch(main, "_tool_overview", counting_overview)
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

    def live(self, holders=None):
        async def diligence(address):
            return _live_memo()

        async def top_holders(address):
            self.calls["holders"] += 1
            return holders or {"source": f"/onchain/networks/solana/tokens/{TOKEN}/top_holders",
                               "holders": [{"address": POOL_A, "percentage": 20.0, "label": None},
                                           {"address": "W1", "percentage": 10.0, "label": "Wallet 1"},
                                           {"address": "W2", "percentage": 5.0, "label": None}],
                               "top10_share_pct": 35.0}

        async def rpc(address):
            self.calls["rpc"] += 1
            return {"mint_authority": AUTH, "freeze_authority": None, "supply": 1e9, "decimals": 5,
                    "program": "SPL Token", "source": "Solana RPC getAccountInfo (api.mainnet-beta.solana.com)"}

        async def ohlcv(pool, tf, agg, limit):
            self.calls["ohlcv"] += 1
            return [{"c": 1.0}, {"c": 1.1}]

        self.patch(main, "fetch_token_diligence_live", diligence)
        self.patch(main, "fetch_top_holders_live", top_holders)
        self.patch(main, "fetch_mint_info_rpc", rpc)
        self.patch(main, "fetch_pool_ohlcv_live", ohlcv)

    def post(self, events, trigger="auto", token=TOKEN, mode="live", **extra):
        body = {"token": {"address": token, "name": "Bonk", "symbol": "BONK"}, "mode": mode, "events": events,
                "trigger": trigger, "alert_checked_at": T1}
        body.update(extra)
        return self.client.post("/api/sentinel/investigate", json=body)

    def gemini(self, text):
        os.environ["GEMINI_API_KEY"] = "test-key"

        async def fake(prompt):
            return text, "gemini-test"

        self.patch(main, "_gemini_generate", fake)


def _all_text(inv):
    return "\n".join(str(inv["sections"][k]) for k in SECTIONS if k != "observed_at")


# ------------------------------------------------------------ trigger rules
class TestInvestigationTrigger(_Base):
    def test_warning_alert_auto_investigates(self):
        self.live()
        events = _events("liquidity")
        self.assertEqual([e["severity"] for e in events], ["warning"])
        self.assertEqual(main.sentinel_auto_investigate_rules(events), ["liquidity_drop"])
        r = self.post(events, trigger="auto")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "ok")
        inv = body["investigation"]
        self.assertEqual(inv["trigger"], "auto")
        self.assertEqual(self.calls["overview"], 1)
        self.assertEqual(self.calls["ohlcv"], 1)  # liquidity_drop: 1H OHLCV + related pool activity
        tools = [s["tool"] for s in inv["steps"]]
        self.assertIn("get_token_overview", tools)
        self.assertIn("get_pool_ohlcv (1H)", tools)
        self.assertIn("get_new_pool_activity (token pools)", tools)
        self.assertIn("calculate_risk_signals", tools)
        self.assertEqual(inv["mode"], "live")
        self.assertEqual(inv["data_label"], "LIVE")

    def test_critical_alert_auto_investigates_with_rpc_read(self):
        self.live()
        events = _events("authority")
        self.assertEqual(events[0]["severity"], "critical")
        inv = self.post(events, trigger="auto").json()["investigation"]
        self.assertEqual(self.calls["rpc"], 1)
        ev = {e["label"]: e for e in inv["evidence"]}
        self.assertIn("Mint authority (fresh RPC read)", ev)
        self.assertEqual(ev["Mint authority (fresh RPC read)"]["endpoint"], "Solana RPC getAccountInfo")
        self.assertTrue(ev["Mint authority (fresh RPC read)"]["source"].startswith("Solana RPC getAccountInfo ("))

    def test_info_alert_does_not_auto_investigate(self):
        self.live()
        events = _events("sell")
        self.assertEqual([e["severity"] for e in events], ["info"])
        self.assertEqual(main.sentinel_auto_investigate_rules(events), [])
        r = self.post(events, trigger="auto")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["reason"], "info_manual_only")
        self.assertEqual(self.calls["overview"], 0)          # no tool ran
        self.assertEqual(main._AI_RATE, {})                  # and no AI budget was spent
        self.assertEqual(main._SENTINEL_INVESTIGATE_COOLDOWN, {})
        # the manual Investigate button still works for info alerts
        r = self.post(events, trigger="manual")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["investigation"]["trigger"], "manual")
        self.assertEqual(self.calls["overview"], 1)

    def test_frontend_auto_trigger_gating(self):
        html = main.INDEX_HTML
        js = html[html.index("// v4 Sentinel tab"):html.index("</script>", html.index("// v4 Sentinel tab"))]
        self.assertIn("const SENTINEL_INVEST_AUTO_SEVERITIES = ['warning', 'critical'];", js)
        self.assertIn("const SENTINEL_INVEST_COOLDOWN_MS = 30 * 60000;", js)
        raise_fn = js[js.index("async function sentinelRaise"):js.index("function sentinelCooldownLoad")]
        self.assertIn("if (sentinelAutoInvestDue(alert).length) return alert.id;", raise_fn)
        # the automatic run happens after the check finished, before the next token is checked
        check = js[js.index("async function sentinelCheckOne"):js.index("async function sentinelCheckAll")]
        self.assertLess(check.index("finally {"), check.index("if (investId) await sentinelInvestigate(investId, 'auto');"))
        # at most one automatic investigation per alert
        inv_fn = js[js.index("async function sentinelInvestigate"):js.index("function sentinelInvestHtml")]
        self.assertIn("if (al.investigation_auto) return;", inv_fn)
        # every card can (re-)run it manually; info alerts say they are manual-only
        card = js[js.index("function sentinelInvestHtml"):js.index("function sentinelClearAlerts")]
        self.assertIn("'manual'", card)
        self.assertIn("Re-run investigation", card)
        self.assertIn("Info alerts are investigated on request only.", card)
        self.assertNotIn("setInterval", js)


# ------------------------------------------------------------ cost bounds
class TestInvestigationCooldown(_Base):
    def test_cooldown_blocks_repeat_auto_for_same_token_and_rule(self):
        self.live()
        events = _events("liquidity")
        self.assertEqual(self.post(events, trigger="auto").json()["status"], "ok")
        again = self.post(events, trigger="auto")
        self.assertEqual(again.status_code, 200)
        b = again.json()
        self.assertEqual((b["status"], b["reason"]), ("skipped", "cooldown"))
        self.assertTrue(0 < b["retry_after_s"] <= 1800)
        self.assertIn("30 minutes", b["note"])
        self.assertEqual(self.calls["overview"], 1)        # the repeat ran no tools
        # a manual re-run is always allowed (subject to the AI rate limit)
        self.assertEqual(self.post(events, trigger="manual").json()["status"], "ok")
        self.assertEqual(self.calls["overview"], 2)
        # a different rule on the same token is not blocked
        self.assertEqual(self.post(_events("price"), trigger="auto").json()["status"], "ok")
        self.assertEqual(self.calls["overview"], 3)
        # once the 30-minute window has passed, auto runs again
        key = (TOKEN, "liquidity_drop")
        main._SENTINEL_INVESTIGATE_COOLDOWN[key] = time.monotonic() - main.SENTINEL_INVESTIGATE_COOLDOWN_S - 1
        self.assertEqual(self.post(events, trigger="auto").json()["status"], "ok")
        self.assertEqual(self.calls["overview"], 4)

    def test_rate_limited_request_is_429_and_does_not_start_the_cooldown(self):
        self.live()
        now = time.monotonic()
        main._AI_RATE["testclient"] = [now] * main._AI_RATE_MAX   # shared AI rate limit already used up
        r = self.post(_events("liquidity"), trigger="auto")
        self.assertEqual(r.status_code, 429)
        self.assertIn("error", r.json())
        self.assertEqual(self.calls["overview"], 0)
        self.assertEqual(main._SENTINEL_INVESTIGATE_COOLDOWN, {})

    def test_upstream_failure_is_reported_not_faked(self):
        async def rate_limited(address):
            raise cg.CoinGeckoError("429", status=429)

        self.patch(main, "fetch_token_diligence_live", rate_limited)
        r = self.post(_events("liquidity"), trigger="manual")
        self.assertEqual(r.status_code, 429)
        self.assertIn("rate limit", r.json()["error"])
        self.assertNotIn("investigation", r.json())


# ------------------------------------------------------------ grounding / wording
class TestInvestigationGrounding(_Base):
    GOOD = ("What changed: Main-pool liquidity fell 25.0% since the last check, from $100.0K to $75.0K.\n"
            "What the data shows: Fresh token_pools data shows main-pool liquidity of $200.0K for BONK / SOL.\n"
            "Possible explanations: The drop may be consistent with a liquidity provider withdrawing part of the pool.\n"
            "Unknowns: Who withdrew, and why, could not be verified.")

    def test_invented_figure_is_rejected_and_falls_back_to_labelled_rules(self):
        self.live()
        self.gemini(self.GOOD.replace("$200.0K", "$777.7K").replace("25.0%", "77.7%"))
        inv = self.post(_events("liquidity"), trigger="manual").json()["investigation"]
        self.assertEqual((inv["source"], inv["summary_mode"]), ("rules", "rule-based"))
        self.assertIsNone(inv["model"])
        self.assertIn("not in the tool data", inv["note"])
        self.assertTrue(inv["label"].startswith("Rule-based investigation summary"))
        self.assertEqual(main._summary_ungrounded(_all_text(inv), inv["facts"]), [])
        self.assertTrue(any(s["tool"] == "write_investigation (rule-based)" and s["status"] == "fallback" for s in inv["steps"]))

    def test_accusatory_unhedged_and_advice_drafts_fall_back(self):
        self.live()
        cases = {
            "accusatory": self.GOOD.replace("may be consistent with a liquidity provider withdrawing part of the pool", "looks like a rug pull"),
            "cause as fact": self.GOOD.replace("The drop may be consistent with a liquidity provider withdrawing part of the pool.",
                                               "The drop was caused by a liquidity provider. It may continue."),
            "advice": self.GOOD.replace("Unknowns: Who", "Unknowns: Holders should sell now. Who"),
            "four required sections": self.GOOD.replace("Unknowns:", "Also:"),
        }
        for why, draft in cases.items():
            self.gemini(draft)
            inv = self.post(_events("liquidity"), trigger="manual").json()["investigation"]
            self.assertEqual(inv["summary_mode"], "rule-based", why)
            self.assertIn(why, inv["note"], why)
            main._AI_RATE.clear()

    def test_grounded_hedged_draft_is_accepted(self):
        self.live()
        self.gemini(self.GOOD)
        inv = self.post(_events("liquidity"), trigger="manual").json()["investigation"]
        self.assertEqual((inv["source"], inv["summary_mode"], inv["model"]), ("gemini", "gemini", "gemini-test"))
        self.assertIsNone(inv["note"])
        self.assertIn("25.0%", inv["sections"]["what_changed"])
        self.assertEqual(inv["sections"]["observed_at"], inv["observed_at"])  # timestamp is set by Python, never by Gemini


# ------------------------------------------------------------ report shape
class TestInvestigationReport(_Base):
    def test_report_has_the_five_sections(self):
        self.live()
        events = _events("liquidity")
        inv = self.post(events, trigger="auto").json()["investigation"]
        self.assertEqual(tuple(inv["sections"]), SECTIONS)
        for k in SECTIONS:
            self.assertTrue(isinstance(inv["sections"][k], str) and inv["sections"][k].strip(), k)
        s = inv["sections"]
        # 1. what changed: the Sentinel event with its own figures
        self.assertIn("Liquidity drop", s["what_changed"])
        self.assertIn("25.0%", s["what_changed"])
        # 2. fresh data: every figure traceable to a tool result + endpoint/source
        self.assertTrue(inv["evidence"])
        for item in inv["evidence"]:
            self.assertTrue(item["label"] and item["display"] and item["endpoint"] and item["source"] and item["tool"], item)
            self.assertIn(item["display"], s["data_shows"])
        ev = {e["label"]: e for e in inv["evidence"]}
        self.assertEqual(ev["Main-pool liquidity (BONK / SOL)"]["source"], POOLS_PATH)
        self.assertTrue(ev["Main-pool price change (1H, OHLCV)"]["source"].startswith(f"/onchain/networks/solana/pools/{POOL_A}/ohlcv/"))
        # 3. possible explanations: hedged, never a cause stated as fact, no accusations
        self.assertTrue(main._SUMMARY_HEDGE_RE.search(s["possible_explanations"]))
        self.assertIn("correlation is not causation", s["possible_explanations"])
        self.assertEqual(main._summary_unhedged(_all_text(inv)), [])
        self.assertIsNone(main._INVESTIGATE_ACCUSE_RE.search(_all_text(inv)))
        self.assertIsNone(main._SENTINEL_ADVICE_RE.search(_all_text(inv)))
        # 4. unknowns
        self.assertIn("cannot be determined from public market data", s["unknowns"])
        # 5. observation timestamp
        self.assertIsNotNone(main._sn_time(s["observed_at"]))
        # every figure in the rule-based report is in the facts
        self.assertEqual(main._summary_ungrounded(_all_text(inv), inv["facts"]), [])

    def test_holder_investigation_uses_the_p3_methodology(self):
        self.live()
        inv = self.post(_events("top10"), trigger="auto").json()["investigation"]
        self.assertEqual(self.calls["holders"], 1)
        hc = inv["holder_concentration"]
        self.assertEqual((hc["raw_top10_pct"], hc["lp_share_pct"], hc["unclassified_pct"]), (35.0, 20.0, 15.0))
        labels = [e["label"] for e in inv["evidence"]]
        self.assertIn("Top-10 holder share (raw top-10 figure)", labels)
        self.assertIn("Identified LP / pool wallets within the top 10", labels)
        self.assertIn("Unclassified top-10 remainder", labels)
        self.assertIn("Identified LP / pool wallets hold 20.0% of supply", inv["sections"]["possible_explanations"])
        self.assertEqual(main._summary_ungrounded(_all_text(inv), inv["facts"]), [])

    def test_input_validation(self):
        ev = _events("liquidity")
        self.assertEqual(self.post(ev, token="not a valid address!").status_code, 400)
        self.assertEqual(self.post(ev, token="").status_code, 400)
        self.assertEqual(self.post([]).status_code, 400)
        self.assertEqual(self.post([{"rule": "made_up", "severity": "warning"}]).status_code, 400)
        self.assertEqual(self.post(ev, trigger="sometimes").status_code, 400)
        self.assertIn(self.client.post("/api/sentinel/investigate", json=["x"]).status_code, (400, 422))
        self.assertEqual(self.calls["overview"], 0)
        # a malformed alert timestamp is dropped, not echoed
        self.live()
        inv = self.post(ev, trigger="manual", alert_checked_at="<script>").json()["investigation"]
        self.assertIsNone(inv["alert_checked_at"])
        inv = self.post(ev, trigger="manual").json()["investigation"]
        self.assertEqual(inv["alert_checked_at"], T1)
        # timestamps never enter the grounding facts (their digits would widen the number check)
        self.assertNotIn("2026", main.json.dumps(inv["facts"]))


# ------------------------------------------------------------ SAMPLE
class TestInvestigationSample(_Base):
    def test_sample_investigation_is_labelled_sample(self):
        events = _events("liquidity_critical", token=WIF, mode="sample")
        inv = self.post(events, trigger="auto", token=WIF, mode="sample").json()["investigation"]
        self.assertEqual((inv["mode"], inv["data_label"]), ("sample", "SAMPLE"))
        self.assertIn("(SAMPLE data)", inv["label"])
        self.assertTrue(inv["sections"]["what_changed"].startswith("SAMPLE data"))
        self.assertIn("SAMPLE mode", inv["sections"]["unknowns"])
        for item in inv["evidence"]:
            if item["tool"] != "calculate_risk_signals":
                self.assertEqual(item["source"], "SAMPLE", item)
        self.assertEqual(main._summary_ungrounded(_all_text(inv), inv["facts"]), [])

    def test_gemini_draft_must_label_sample_data(self):
        events = _events("liquidity_critical", token=WIF, mode="sample")
        self.gemini("What changed: Main-pool liquidity fell 40.0% since the last check.\n"
                    "What the data shows: The token_data endpoint reports a price of $1.84.\n"
                    "Possible explanations: This may be consistent with a liquidity provider withdrawing funds.\n"
                    "Unknowns: Who withdrew could not be verified.")
        inv = self.post(events, trigger="manual", token=WIF, mode="sample").json()["investigation"]
        self.assertEqual(inv["summary_mode"], "rule-based")
        self.assertIn("did not label the SAMPLE data", inv["note"])
        self.assertIn("(SAMPLE data)", inv["label"])


# ------------------------------------------------------------ frontend contract
class TestInvestigationFrontend(unittest.TestCase):
    def setUp(self):
        html = main.INDEX_HTML
        start = html.index("// v4 Sentinel tab")
        self.html = html
        self.js = html[start:html.index("</script>", start)]

    def test_failure_leaves_the_alert_intact_with_note_and_retry(self):
        fn = self.js[self.js.index("async function sentinelInvestigate"):self.js.index("function sentinelInvestHtml")]
        for forbidden in ("al.text =", "al.events =", "al.severity =", "al.read ="):
            self.assertNotIn(forbidden, fn)
        self.assertIn("Investigation rate-limited: ", fn)
        self.assertIn("Investigation failed: ", fn)
        self.assertIn("use the button to retry", fn)
        self.assertIn("fetch('/api/sentinel/investigate'", fn)

    def test_loading_state_keeps_the_alert_readable(self):
        render = self.js[self.js.index("function renderSentinelAlerts"):self.js.index("function renderSentinel()")]
        # the alert text and evidence render first; the investigation section is appended after them
        self.assertLess(render.index("escHtml(al.text)"), render.index("sentinelInvestHtml(al)"))
        card = self.js[self.js.index("function sentinelInvestHtml"):self.js.index("function sentinelClearAlerts")]
        self.assertIn("sn-inv-loading", card)
        for heading in ("What changed", "What the data shows", "Possible explanations", "Unknowns", "Observed at"):
            self.assertIn(heading, card)

    def test_stored_report_is_bounded_and_alerts_stay_capped(self):
        self.assertIn("const SENTINEL_INVEST_MAX_CHARS = 7000;", self.js)
        compact = self.js[self.js.index("function sentinelCompactReport"):self.js.index("async function sentinelInvestigate")]
        self.assertIn("JSON.stringify(rep).length > SENTINEL_INVEST_MAX_CHARS", compact)
        self.assertIn(".slice(0, 16)", compact)
        self.assertIn("while (sentinelAlerts.length > SENTINEL_MAX_ALERTS) sentinelAlerts.pop();", self.js)
        self.assertIn("const SENTINEL_MAX_ALERTS = 50;", self.js)
        # "Clear stored data" also clears the new cooldown key
        self.assertIn("LS_SENTINEL_INVEST_COOLDOWN_KEY].forEach(k => { try { localStorage.removeItem(k); }", self.js)

    def test_discord_webhook_behaviour_unchanged(self):
        content = self.js[self.js.index("function sentinelDiscordContent"):self.js.index("async function sentinelPostDiscord")]
        self.assertNotIn("investigation", content)
        raise_fn = self.js[self.js.index("async function sentinelRaise"):self.js.index("function sentinelCooldownLoad")]
        self.assertIn("if (alert.severity === 'warning' || alert.severity === 'critical') {", raise_fn)
        self.assertIn("sentinelDiscord(alert);", raise_fn)
        self.assertEqual(self.js.count("sentinelDiscord(alert);"), 1)  # still one call site: warning / critical alerts only

    def test_new_styles_add_no_blue_ring(self):
        start = self.html.index("/* P1: Sentinel alert investigation section")
        block = self.html[start:self.html.index("</style>", start)]
        block = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
        for bad in ("blue", "#00f", "#3b82f6", "#2563eb", "#1d4ed8", "rgb(0, 0, 255)", "-webkit-focus-ring-color"):
            self.assertNotIn(bad, block.lower())
        outlines = [ln.split("outline:")[1].split(";")[0].strip() for ln in block.splitlines() if "outline:" in ln]
        self.assertTrue(outlines)
        self.assertTrue(all(o == "none" or o.startswith("2px solid rgba(107, 114, 128") for o in outlines), outlines)
        self.assertIn("box-shadow: inset 0 2px 6px rgba(31, 41, 55, 0.18)", block)

    def test_still_page_open_only(self):
        self.assertIn("Sentinel v1 monitors while this page is open.", self.html)
        self.assertIn("There is no 24/7 background monitoring.", self.html)
        self.assertEqual(main.SENTINEL_NOTE, "Sentinel v1 monitors while this page is open.")


if __name__ == "__main__":
    unittest.main()

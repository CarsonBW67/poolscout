"""TailLens P3 offline tests: holder concentration transparency
(stdlib unittest; also collected by pytest).

The raw top-10 figure is shown as is; LP / pool wallets are identified only
by an exact match against the token's known pool addresses or by CoinGecko's
own wallet label; with neither, only the raw figure plus a methodology note
is shown (no "adjusted" number). Risk wording names the figure it uses.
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

TOKEN = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
POOL_A = "PooLAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"[:44]
POOL_B = "PooLBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"[:44]
HOLDERS_SRC = f"/onchain/networks/solana/tokens/{TOKEN}/top_holders"
_ENV_KEYS = ("GEMINI_API_KEY", "COINGECKO_API_KEY", "COINGECKO_API_PLAN", "VERCEL", "SOLANA_RPC_URL")


def _holders(*rows):
    items = [{"address": a, "percentage": p, "label": lab} for a, p, lab in rows]
    return {"source": HOLDERS_SRC, "holders": items, "top10_share_pct": round(sum(p for _, p, _ in rows), 2)}


POOLS = [{"address": POOL_A, "name": "BONK / SOL"}, {"address": POOL_B, "name": "BONK / USDC"}, {"address": "n/a"}]


class TestHolderBreakdown(unittest.TestCase):
    def test_pool_address_match_identifies_lp_share_and_remainder(self):
        hb = main._holder_breakdown(_holders((POOL_A, 20.0, None), ("W1", 10.0, "Wallet 1"), ("W2", 5.0, None)), POOLS)
        self.assertEqual(hb["raw_top10_pct"], 35.0)
        self.assertEqual(hb["lp_share_pct"], 20.0)
        self.assertEqual([(w["address"], w["method"]) for w in hb["lp_wallets"]], [(POOL_A, "pool-address match")])
        self.assertIsNone(hb["staked_share_pct"])            # nothing in the data identifies staking
        self.assertEqual(hb["unclassified_pct"], 15.0)       # 35.0 - 20.0
        self.assertEqual(hb["excl_lp_pct"], 15.0)
        self.assertTrue(hb["adjusted_available"])
        self.assertEqual(hb["basis"], "identified-LP-excluded")
        self.assertEqual(hb["pools_compared"], 2)            # "n/a" is not a pool address
        self.assertIn("pool-address match", hb["methodology"])
        self.assertIn("never guessed", hb["methodology"])

    def test_coingecko_labels_may_identify_lp_and_staked_wallets(self):
        hb = main._holder_breakdown(_holders(("X1", 12.5, "Raydium LP Pool"), ("X2", 7.5, "Staking vault"),
                                             (POOL_B, 4.0, None), ("X4", 6.0, "Wallet 4")), POOLS)
        self.assertEqual(hb["raw_top10_pct"], 30.0)
        self.assertEqual(hb["lp_share_pct"], 16.5)             # 12.5 labelled + 4.0 pool-address match
        self.assertEqual(sorted(w["method"] for w in hb["lp_wallets"]), ["CoinGecko-labelled", "pool-address match"])
        self.assertEqual(hb["staked_share_pct"], 7.5)
        self.assertEqual(hb["staked_wallets"][0]["label"], "Staking vault")
        self.assertEqual(hb["unclassified_pct"], 6.0)          # 30.0 - 16.5 - 7.5
        self.assertEqual(hb["excl_lp_pct"], 13.5)              # 30.0 - 16.5 (staked is shown, not excluded)
        self.assertAlmostEqual(hb["lp_share_pct"] + hb["staked_share_pct"] + hb["unclassified_pct"], hb["raw_top10_pct"])

    def test_no_match_and_no_labels_gives_raw_figure_and_note_only(self):
        hb = main._holder_breakdown(_holders(("W1", 31.0041, "Wallet 1"), ("W2", 8.7543, None)), POOLS)
        self.assertEqual(hb["raw_top10_pct"], 39.76)
        for key in ("lp_share_pct", "staked_share_pct", "unclassified_pct", "excl_lp_pct"):
            self.assertIsNone(hb[key], key)                    # no adjusted number the data does not support
        self.assertFalse(hb["adjusted_available"])
        self.assertEqual(hb["basis"], "raw")
        self.assertIn("includes any LP/staking wallets", hb["methodology"])
        self.assertIn("adjusted concentration cannot be established from the available data", hb["methodology"])
        # the only percentage in the note is the raw figure
        self.assertEqual([t for t, _v, pct in main._summary_numbers(hb["methodology"], typed=True) if pct], ["39.76"])

    def test_no_pool_list_or_holder_list_is_explained(self):
        hb = main._holder_breakdown(_holders(("W1", 20.0, None)), [])
        self.assertIn("no pool addresses are known", hb["methodology"])
        hb = main._holder_breakdown({"source": "x", "holders": [], "top10_share_pct": 9.5}, POOLS)
        self.assertIn("no per-wallet holder list", hb["methodology"])
        self.assertIsNone(hb["unclassified_pct"])

    def test_overview_distribution_fallback_is_raw_plus_note(self):
        hb = main._holder_breakdown(None, None, "32.9547")
        self.assertEqual(hb["raw_top10_pct"], 32.95)
        self.assertEqual(hb["raw_source"], "CoinGecko token info holder distribution")
        self.assertFalse(hb["adjusted_available"])
        self.assertIn("no per-wallet list", hb["methodology"])
        self.assertIsNone(main._holder_breakdown(None, None, None))

    def test_coingecko_label_is_parsed_and_generic_labels_do_not_classify(self):
        payload = {"data": {"attributes": {"holders": [
            {"address": "u6PJ8DtQuPFnfmwHbGFULQ4u4EgjDiyYKjVEsynXq2w", "label": "Wallet 1", "amount": "1", "percentage": "31.0041"},
            {"address": "28RWPC6XPxSxUVjd27KiNRtcHVxKtd6cjms7eBcxiqdV", "label": None, "amount": "1", "percentage": "8.7543"},
        ]}}}
        saved = cg._get

        async def fake(path):
            return payload

        cg._get = fake
        try:
            out = asyncio.run(cg.fetch_top_holders_live(TOKEN))
        finally:
            cg._get = saved
        self.assertEqual([h["label"] for h in out["holders"]], ["Wallet 1", None])
        self.assertFalse(main._holder_breakdown(out, POOLS)["adjusted_available"])


class TestHolderWording(unittest.TestCase):
    def _signals(self, holders, pools=POOLS):
        sig, _ = main._build_signals(None, {"pools": pools}, {}, holders)
        return [s for group in sig.values() for s in group if "Top 10 holders" in s], sig

    def test_raw_based_wording_says_raw_and_keeps_the_hedge(self):
        lines, sig = self._signals(_holders(("W1", 40.0, None), ("W2", 22.0, None)))
        self.assertEqual(len(lines), 1)
        self.assertIn(lines[0], sig["risk"])
        self.assertIn("62.0% of supply (raw top-10 figure)", lines[0])
        self.assertIn("top wallets may include LP or exchange wallets", lines[0])
        self.assertIn("(CoinGecko top holders)", lines[0])

    def test_lp_excluded_wording_names_both_figures(self):
        lines, sig = self._signals(_holders((POOL_A, 45.0, None), ("W1", 10.0, None)))
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertIn(line, sig["positive"])                  # classified on the 10.0% LP-excluded figure
        self.assertIn("10.0% of supply (top-10 share excluding identified LP/pool wallets (45.0%); raw top-10 figure 55.0%)", line)
        self.assertIn("lower concentration observed", line)
        self.assertFalse(any("concentrated" in s for s in sig["risk"]))

    def test_without_pools_the_same_holders_stay_on_the_raw_figure(self):
        lines, sig = self._signals(_holders((POOL_A, 45.0, None), ("W1", 10.0, None)), pools=[])
        self.assertIn("55.0% of supply (raw top-10 figure) - concentrated", lines[0])
        self.assertIn(lines[0], sig["risk"])

    def test_overview_share_wording_says_raw(self):
        sig, _ = main._build_signals(None, {}, {"holders_distribution": {"top_10": "30.0"}}, None)
        line = [s for s in sig["unknowns"] if "Top 10 holders" in s][0]
        self.assertIn("(raw top-10 figure)", line)
        self.assertIn("(CoinGecko token info holder distribution)", line)


class TestAgentHolderOutput(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in _ENV_KEYS}
        for k in _ENV_KEYS:
            os.environ.pop(k, None)
        self._saved = []
        main._AI_RATE.clear()
        main._AGENT_CACHE.clear()

    def patch(self, obj, name, value):
        self._saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def tearDown(self):
        for obj, name, value in reversed(self._saved):
            setattr(obj, name, value)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_top_holders_tool_reports_the_methodology(self):
        async def ok(address):
            return _holders((POOL_A, 20.0, None), ("W1", 10.0, None))

        self.patch(main, "fetch_top_holders_live", ok)
        ctx = main._agent_ctx(TOKEN)
        ctx["mode"], ctx["pools"] = "live", POOLS
        step, result = asyncio.run(main._tool_top_holders(ctx))
        self.assertEqual(step["status"], "ok")
        conc = result["concentration"]
        self.assertEqual((conc["raw_top10_pct"], conc["lp_share_pct"], conc["unclassified_pct"]), (30.0, 20.0, 10.0))
        self.assertNotIn("lp_wallets", conc)                   # no wallet addresses in the model-facing payload

    def test_agent_report_carries_breakdown_and_grounded_rules_text(self):
        pools = [{"name": "BONK / SOL", "address": POOL_A, "liquidity_usd": 200_000.0, "age_hours": 400.0,
                  "volume_24h_usd": 96_000.0, "price_usd": 0.0000182, "txns_24h": {"buys": 300, "sells": 280}, "source": "/p"}]

        async def diligence(address):
            return {"name": {"value": "Bonk", "source": "/i"}, "symbol": {"value": "BONK", "source": "/i"},
                    "price_usd": {"value": 0.0000182, "source": "/d"}, "liquidity_usd": {"value": 250_000.0, "source": "/d"},
                    "volume_24h_usd": {"value": 96_000.0, "source": "/d"}, "gt_score": {"value": 80.0, "source": "/i"},
                    "pools": pools, "extras": {"holders_count": 9, "mint_authority": "no", "freeze_authority": "no"}}

        async def holders(address):
            return _holders((POOL_A, 45.0, None), ("W1", 10.0, None))

        async def rpc(address):
            raise main.SolanaRPCError("offline")

        async def ohlcv(*a):
            return [{"c": 1.0}, {"c": 1.05}]

        self.patch(main, "fetch_token_diligence_live", diligence)
        self.patch(main, "fetch_top_holders_live", holders)
        self.patch(main, "fetch_mint_info_rpc", rpc)
        self.patch(main, "fetch_pool_ohlcv_live", ohlcv)
        body = TestClient(main.app).post("/api/agent", json={"token_address": TOKEN}).json()
        hc = body["holder_concentration"]
        self.assertEqual((hc["raw_top10_pct"], hc["lp_share_pct"], hc["excl_lp_pct"]), (55.0, 45.0, 10.0))
        line = [s for s in body["signals"]["positive"] if "Top 10 holders" in s][0]
        self.assertIn("excluding identified LP/pool wallets", line)
        self.assertIn("raw top-10 figure 55.0%", line)
        self.assertEqual(body["explanation"]["source"], "rules")
        self.assertIn("TailLens does not audit contract code", body["explanation"]["text"])

    def test_frontend_shows_the_four_labelled_figures_and_the_note(self):
        html = main.INDEX_HTML
        rows = html[html.index("function holderMethodRows"):html.index("function holderMethodHtml")]
        for label in ("Raw top-10 holder concentration", "Identified LP / pool wallets within the top 10",
                      "Known staked share", "Unclassified remainder", "not established", "none identified"):
            self.assertIn(label, rows)
        self.assertIn("Holder concentration — methodology", html)
        render = html[html.index("function renderAgentReport"):html.index("function renderDetailScoutRisk")]
        self.assertIn("holderMethodHtml(d.holder_concentration)", render)
        self.assertIn("escHtml(hc.methodology", html)

    def test_prompts_require_naming_the_figure(self):
        os.environ["GEMINI_API_KEY"] = "test-key"
        seen = []

        async def no_cg(path):
            raise cg.CoinGeckoError("offline", status=404)

        async def fc(contents, tools=None):
            seen.append(contents[0]["parts"][0]["text"])
            return None, None, "stubbed"

        async def gen(prompt):
            seen.append(prompt)
            return None, "stubbed"

        self.patch(cg, "_get", no_cg)
        self.patch(main, "_gemini_fc_call", fc)
        self.patch(main, "_gemini_generate", gen)
        r = TestClient(main.app).post("/api/agent", json={"token_address": "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(seen), 2)  # function-calling brief, then the pipeline's explanation prompt
        for prompt in seen:
            self.assertIn("say which figure it is based on", prompt)
            self.assertIn("never present an adjusted figure", prompt)


if __name__ == "__main__":
    unittest.main()

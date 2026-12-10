"""Sentinel review fixes (2026-12-10) - stdlib unittest, also collected by pytest.

Fix 1 (P1): a remove-liquidity event counts toward the large-removal check
only when its timestamp is valid and strictly newer than the last check;
undated events are excluded and reported under ``skipped`` (never silent),
while the %-drop part of the rule still evaluates.
Fix 2 (P1): mint/freeze authority change detection compares the LAST check
with the current one (A->B fires, B->A fires, A->A and B->B stay silent),
falling back to the baseline when the last check is unusable.
Fix 3 (P2): the frontend auto-check is a self-rescheduling setTimeout armed
after each cycle completes (static checks on the embedded page).

Pure-function tests: nothing touches the network.
Run from the repo root:  python -m pytest -q   (or python -m unittest discover -s tests -v)
"""
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402

REAL_TOKEN = "Dfh5DzRgSvvCFDoYc2ciTkMrbDfRKybA4SoFbPmApump"  # valid base58, not a sample
POOL_ADDR = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"   # valid base58, not a sample
AUTH_A = "9wFFyRfZBsuAha4YcuxcXLKwMxJR43S7fPfQLusDBzvT"
AUTH_B = "28RWPC6XPxSxUVjd27KiNRtcHVxKtd6cjms7eBcxiqdV"

T0, T1, T2, T3 = ("2026-12-10T08:00:00+00:00", "2026-12-10T08:15:00+00:00",
                  "2026-12-10T08:30:00+00:00", "2026-12-10T08:45:00+00:00")


def _snap(checked_at=T0, mode="live", liq=100_000.0, price=1.0, top10=30.0, holders=10_000,
          mint=None, freeze=None, sell_share=40.0, trades=20, liq_events=None, pool=POOL_ADDR,
          authorities_available=True):
    def sec(endpoint, **kw):
        return {"available": True, "endpoint": endpoint, "source": "/" + endpoint, **kw}

    sv = round(1000 * sell_share / 100.0, 2)
    auth = (sec("Solana RPC getAccountInfo", mint_authority=mint, freeze_authority=freeze) if authorities_available
            else {"available": False, "endpoint": "Solana RPC getAccountInfo", "source": None, "reason": "Solana RPC read failed"})
    return {
        "token_address": REAL_TOKEN, "checked_at": checked_at, "mode": mode,
        "main_pool": {"available": True, "address": pool},
        "sections": {
            "price": sec("token_price_simple", value_usd=price),
            "liquidity": sec("pool_state", value_usd=liq, pool_address=pool),
            "top_holders": sec("top_holders", top10_share_pct=top10),
            "holders": sec("token_holders_chart", count=holders),
            "authorities": auth,
            "liquidity_events": sec("pool_liquidity_events", events=liq_events or []),
            "trades": sec("token_trades", count=trades, sell_share_pct=sell_share, sell_volume_usd=sv,
                          buy_volume_usd=round(1000 - sv, 2), buy_count=10, sell_count=10),
        },
    }


def _remove(volume, time=None, **extra):
    ev = {"kind": "remove", "volume_usd": volume, **extra}
    if time is not None:
        ev["time"] = time
    return ev


def _rules(out):
    return [e["rule"] for e in out["events"]]


def _liq_skips(out):
    return [s["reason"] for s in out["skipped"] if s["rule"] == "liquidity_drop"]


# ------------------------------------------------------------ Fix 1
class TestRemoveEventTimestamps(unittest.TestCase):
    """Large remove-liquidity events need a valid timestamp strictly after the last check."""

    def test_timestampless_large_remove_does_not_fire_and_is_reported(self):
        # 18K = 18% of the 100K pool (above the 15% threshold) but no "time" key at all
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq_events=[_remove(18_000.0)]))
        self.assertEqual(out["events"], [])
        reasons = _liq_skips(out)
        self.assertEqual(len(reasons), 1)
        self.assertIn("1 remove-liquidity event(s) had no valid timestamp", reasons[0])
        self.assertIn("excluded from the large-removal check", reasons[0])

    def test_invalid_or_empty_timestamps_are_excluded_too(self):
        events = [_remove(18_000.0, time="not-a-date"), _remove(30_000.0, time=""), _remove(25_000.0, time=None)]
        events[2]["time"] = None  # explicit null, as the CoinGecko parser emits for a missing block_timestamp
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq_events=events))
        self.assertEqual(out["events"], [])
        self.assertIn("3 remove-liquidity event(s) had no valid timestamp", _liq_skips(out)[0])

    def test_same_event_with_post_last_check_timestamp_fires(self):
        out = main.sentinel_diff(_snap(T0), None,
                                 _snap(T1, liq_events=[_remove(18_000.0, time="2026-12-10T08:10:00+00:00")]))
        self.assertEqual(_rules(out), ["liquidity_drop"])
        ev = out["events"][0]
        self.assertEqual(ev["severity"], "warning")
        self.assertIn("A remove-liquidity event of $18.0K equals 18.0% of current pool liquidity.", ev["message"])
        self.assertEqual(_liq_skips(out), [])  # nothing excluded -> no note

    def test_event_older_than_or_at_the_last_check_does_not_fire(self):
        older = _remove(50_000.0, time="2026-12-10T07:00:00+00:00")
        at_last = _remove(40_000.0, time=T0)  # equal to last check: not strictly newer
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq_events=[older, at_last]))
        self.assertEqual(out["events"], [])
        self.assertEqual(_liq_skips(out), [])  # dated events are filtered normally, not "excluded"

    def test_undated_event_never_refires_on_later_checks(self):
        undated = [_remove(18_000.0)]
        base = _snap(T0)
        first = main.sentinel_diff(base, base, _snap(T1, liq_events=undated))
        second = main.sentinel_diff(base, _snap(T1, liq_events=undated), _snap(T2, liq_events=undated))
        self.assertEqual(first["events"], [])
        self.assertEqual(second["events"], [])

    def test_pct_drop_still_evaluates_when_events_are_undated(self):
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq=75_000.0, liq_events=[_remove(18_000.0)]))  # -25%
        self.assertEqual(_rules(out), ["liquidity_drop"])
        ev = out["events"][0]
        self.assertIn("Main-pool liquidity fell 25.0% since the last check", ev["message"])
        self.assertNotIn("remove-liquidity event of", ev["message"])  # the undated event is not counted
        self.assertTrue(_liq_skips(out))  # ...and the exclusion is reported

    def test_last_check_without_valid_timestamp_excludes_all_removes(self):
        last = _snap("garbage")
        out = main.sentinel_diff(_snap(T0), last,
                                 _snap(T1, liq_events=[_remove(18_000.0, time="2026-12-10T08:10:00+00:00")]))
        self.assertEqual(out["events"], [])
        self.assertIn("the last check has no valid timestamp", _liq_skips(out)[0])

    def test_naive_timestamp_is_read_as_utc_not_a_crash(self):
        out = main.sentinel_diff(_snap(T0), None, _snap(T1, liq_events=[_remove(18_000.0, time="2026-12-10T08:10:00")]))
        self.assertEqual(_rules(out), ["liquidity_drop"])

    def test_diff_route_reports_the_exclusion(self):
        r = TestClient(main.app).post("/api/sentinel/diff", json={
            "baseline": _snap(T0), "last": None, "current": _snap(T1, liq_events=[_remove(18_000.0)])})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["events"], [])
        self.assertIn("liquidity_drop", [s["rule"] for s in body["skipped"]])


# ------------------------------------------------------------ Fix 2
class TestAuthorityChangeVsLastCheck(unittest.TestCase):
    """Baseline mint authority = A (AUTH_A); B = revoked (None) unless stated."""

    def _auth(self, out):
        return [e for e in out["events"] if e["rule"] == "authority_change"]

    def test_a_to_b_fires(self):
        base = _snap(T0, mint=AUTH_A)
        out = main.sentinel_diff(base, base, _snap(T1, mint=None))
        ev = self._auth(out)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["severity"], "critical")
        # first change after baseline: wording exactly as before the fix
        self.assertEqual(ev[0]["message"],
                         "On-chain mint authority changed from 9wFF…BzvT at baseline to none (revoked) now (direct Solana RPC read).")

    def test_b_to_a_back_to_baseline_fires(self):
        base = _snap(T0, mint=AUTH_A)
        out = main.sentinel_diff(base, _snap(T1, mint=None), _snap(T2, mint=AUTH_A))
        ev = self._auth(out)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["severity"], "critical")
        self.assertEqual(out["severity"], "critical")
        self.assertIn("mint authority changed from none (revoked) at the last check to 9wFF…BzvT now "
                      "(back to its baseline value)", ev[0]["message"])
        labels = [x["label"] for x in ev[0]["evidence"]]
        self.assertEqual(labels, ["Mint authority (baseline)", "Mint authority (last check)", "Mint authority (now)"])

    def test_a_to_a_silent(self):
        base = _snap(T0, mint=AUTH_A)
        self.assertEqual(self._auth(main.sentinel_diff(base, base, _snap(T1, mint=AUTH_A))), [])
        self.assertEqual(self._auth(main.sentinel_diff(base, _snap(T1, mint=AUTH_A), _snap(T2, mint=AUTH_A))), [])

    def test_b_to_b_silent(self):
        base = _snap(T0, mint=AUTH_A)
        out = main.sentinel_diff(base, _snap(T1, mint=None), _snap(T2, mint=None))
        self.assertEqual(self._auth(out), [])

    def test_full_sequence_a_b_b_a_a(self):
        base = _snap(T0, mint=AUTH_A)
        seq = [_snap(T1, mint=None), _snap(T2, mint=None), _snap(T3, mint=AUTH_A), _snap("2026-12-10T09:00:00+00:00", mint=AUTH_A)]
        last, fired = base, []
        for cur in seq:
            fired.append(bool(self._auth(main.sentinel_diff(base, last, cur))))
            last = cur
        self.assertEqual(fired, [True, False, True, False])

    def test_b_to_c_names_baseline_as_context(self):
        base = _snap(T0, mint=AUTH_A)
        out = main.sentinel_diff(base, _snap(T1, mint=None), _snap(T2, mint=AUTH_B))
        msg = self._auth(out)[0]["message"]
        self.assertIn("from none (revoked) at the last check to 28RW…iqdV now (baseline: 9wFF…BzvT)", msg)

    def test_last_from_other_data_mode_falls_back_to_baseline(self):
        base = _snap(T0, mint=AUTH_A)
        other_mode_last = _snap(T1, mode="sample", mint=None)
        self.assertEqual(len(self._auth(main.sentinel_diff(base, other_mode_last, _snap(T2, mint=None)))), 1)  # A vs None
        self.assertEqual(self._auth(main.sentinel_diff(base, other_mode_last, _snap(T2, mint=AUTH_A))), [])

    def test_last_authorities_unavailable_falls_back_to_baseline(self):
        base = _snap(T0, mint=AUTH_A)
        last = _snap(T1, authorities_available=False)
        self.assertEqual(len(self._auth(main.sentinel_diff(base, last, _snap(T2, mint=None)))), 1)
        self.assertEqual(self._auth(main.sentinel_diff(base, last, _snap(T2, mint=AUTH_A))), [])

    def test_freeze_authority_follows_the_same_rule(self):
        base = _snap(T0, freeze=AUTH_A)
        self.assertEqual(len(self._auth(main.sentinel_diff(base, base, _snap(T1, freeze=None)))), 1)
        self.assertEqual(len(self._auth(main.sentinel_diff(base, _snap(T1, freeze=None), _snap(T2, freeze=AUTH_A)))), 1)
        self.assertEqual(self._auth(main.sentinel_diff(base, _snap(T1, freeze=None), _snap(T2, freeze=None))), [])

    def test_rules_route_documents_last_check_comparison(self):
        rules = {r["id"]: r for r in TestClient(main.app).get("/api/sentinel/rules").json()["rules"]}
        self.assertIn("last check", rules["authority_change"]["compares"])
        self.assertIn("return to the baseline", rules["authority_change"]["compares"])


# ------------------------------------------------------------ Fix 3
class TestSentinelAutoCheckTimer(unittest.TestCase):
    def setUp(self):
        html = main.INDEX_HTML
        start = html.index("// v4 Sentinel tab")
        self.js = html[start:html.index("</script>", start)]

    def test_no_fixed_rate_interval_timer(self):
        self.assertNotIn("setInterval", self.js)
        self.assertNotIn("clearInterval", self.js)

    def test_recursive_timeout_armed_after_each_cycle(self):
        js = self.js
        self.assertIn("sentinelTimer = setTimeout(() => { sentinelAutoCycle(gen); }, ms);", js)
        cycle = js[js.index("async function sentinelAutoCycle"):js.index("function sentinelApplyTimer")]
        # the next timeout is scheduled in the finally block, AFTER the awaited check cycle
        self.assertLess(cycle.index("await sentinelCheckAll(true)"), cycle.index("sentinelScheduleNext()"))
        self.assertIn("if (gen !== sentinelTimerGen) return;", cycle)

    def test_stop_and_reapply_clear_the_pending_timeout(self):
        js = self.js
        stop = js[js.index("function sentinelStopTimer"):js.index("function sentinelScheduleNext")]
        self.assertIn("clearTimeout(sentinelTimer)", stop)
        self.assertIn("sentinelTimerGen += 1", stop)
        apply_fn = js[js.index("function sentinelApplyTimer"):]
        apply_fn = apply_fn[:apply_fn.index("}") + 1]
        self.assertIn("sentinelStopTimer();", apply_fn)
        self.assertIn("sentinelScheduleNext();", apply_fn)

    def test_in_flight_guard_kept(self):
        self.assertIn("if (sentinelAllRunning) return null;", self.js)
        self.assertTrue(re.search(r"sentinelAllRunning = true;", self.js))

    def test_still_says_monitoring_only_while_page_is_open(self):
        self.assertIn("min while this page is open", self.js)


if __name__ == "__main__":
    unittest.main()

"""Gemini retry + fallback-model resilience (2026-12-10).

Every Gemini call site shares _gemini_call(): transient failures (HTTP
429/5xx, network timeouts) get one same-model retry after a short jittered
backoff and then fall through to the next model; HTTP 400/401/403 fail fast;
everything stays inside the caller's deadline; the answering model is named;
grounding rejections are never retried against another model.

Fully offline: httpx.AsyncClient.post is replaced by a scripted fake
transport and CoinGecko is stubbed, so nothing touches the network.

Run from the repo root:  python -m unittest discover -s tests -v
"""
import asyncio
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.coingecko as cg  # noqa: E402
import app.main as main  # noqa: E402

SAMPLE_TOKEN = "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
REAL_TOKEN = "Dfh5DzRgSvvCFDoYc2ciTkMrbDfRKybA4SoFbPmApump"  # valid base58, not a sample
POOL_ADDR = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
AUTH_A = "9wFFyRfZBsuAha4YcuxcXLKwMxJR43S7fPfQLusDBzvT"
_ENV_KEYS = ("GEMINI_API_KEY", "COINGECKO_API_KEY", "COINGECKO_API_PLAN", "VERCEL", "SOLANA_RPC_URL")
M = main._GEMINI_MODELS
GROUNDED_BRIEFING = ("Main-pool liquidity fell 40.0% since the last check, from $100.0K to $60.0K. "
                     "The direct Solana RPC read also shows a mint authority that was revoked at baseline, which may "
                     "allow new supply to be minted. Neither change explains its own cause.")


class _Resp:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


def ok_text(text):
    return _Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


def ok_parts(parts):
    return _Resp(200, {"candidates": [{"content": {"role": "model", "parts": parts}}]})


def err(status, message="upstream says no"):
    return _Resp(status, {"error": {"code": status, "message": message}})


class _Transport:
    """Scripted stand-in for httpx.AsyncClient.post. Each script item is a
    _Resp to return, an exception to raise, or an async callable(kwargs).
    When the script runs out, ``default`` is used."""

    def __init__(self, script=(), default=None):
        self.script = list(script)
        self.default = default if default is not None else err(503, "This model is currently experiencing high demand")
        self.calls = []

    async def post(self, client, url, **kwargs):
        model = url.split("/models/", 1)[1].split(":", 1)[0]
        self.calls.append({"model": model, "timeout": kwargs.get("timeout"), "json": kwargs.get("json"),
                           "headers": kwargs.get("headers"), "at": time.monotonic()})
        step = self.script.pop(0) if self.script else self.default
        if isinstance(step, BaseException):
            raise step
        if callable(step):
            return await step(kwargs)
        return step

    @property
    def models(self):
        return [c["model"] for c in self.calls]


class _Base(unittest.TestCase):
    def setUp(self):
        self._saved = {}
        self._env = {k: os.environ.get(k) for k in _ENV_KEYS}
        for k in _ENV_KEYS:
            os.environ.pop(k, None)
        os.environ["GEMINI_API_KEY"] = "secret-gemini-key"

        async def not_found(path):
            raise cg.CoinGeckoError("offline test", status=404)

        self.patch(cg, "_get", not_found)
        self.patch(main, "_GEMINI_BACKOFF_S", (0.0, 0.0))  # instant retries unless a test needs real timing
        for cache in (main._SUMMARY_FEED_CACHE, main._SUMMARY_OHLCV_CACHE, main._SUMMARY_STATS_CACHE,
                      main._SUMMARY_TEXT_CACHE, main._SUMMARY_STATS_RATE, main._AI_RATE, main._AGENT_CACHE,
                      main._SUMMARY_CONTEXT_CACHE, main._SENTINEL_EXPLAIN_CACHE):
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

    def transport(self, script=(), default=None):
        t = _Transport(script, default)

        async def post(client, url, **kwargs):  # a plain function, so it binds like the real method
            return await t.post(client, url, **kwargs)

        self.patch(httpx.AsyncClient, "post", post)
        return t


# ------------------------------------------------------------ one shared path
class TestSharedCallPath(unittest.TestCase):
    def test_model_list_and_endpoint_exist_once(self):
        src = (Path(__file__).resolve().parent.parent / "app" / "main.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("generativelanguage.googleapis.com"), 1)
        self.assertEqual(src.count('"gemini-3-flash-preview", "gemini-3-flash"'), 1)
        self.assertEqual(src.count("await _gemini_call("), 2)  # _gemini_generate and _gemini_fc_call
        self.assertEqual(M, ("gemini-3-flash-preview", "gemini-3-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-flash-latest"))

    def test_every_gemini_call_site_runs_inside_its_own_budget(self):
        src = (Path(__file__).resolve().parent.parent / "app" / "main.py").read_text(encoding="utf-8")
        # agent FC, agent explanation, summary FC, summary pipeline, trends, sentinel briefing, investigation
        self.assertEqual(src.count("with _gemini_budget("), 7)

    def test_status_classification(self):
        for status in (429, 500, 502, 503, 504):
            self.assertEqual(main._gemini_classify_status(status), "transient", status)
        for status in (400, 401, 403, 409, 422):
            self.assertEqual(main._gemini_classify_status(status), "fatal", status)
        self.assertEqual(main._gemini_classify_status(404), "next")


# ------------------------------------------------------- transient handling
class TestTransientFailures(_Base):
    def test_503_then_success_on_retry_of_same_model(self):
        t = self.transport([err(503), ok_text("all good")])
        text, label = asyncio.run(main._gemini_generate("hi"))
        self.assertEqual(text, "all good")
        self.assertEqual(t.models, [M[0], M[0]])
        self.assertEqual(label, f"{M[0]} (retry after HTTP 503)")

    def test_503_on_first_model_then_fallback_model_answers(self):
        t = self.transport([err(503), err(503), ok_text("from the fallback")])
        text, label = asyncio.run(main._gemini_generate("hi"))
        self.assertEqual(text, "from the fallback")
        self.assertEqual(t.models, [M[0], M[0], M[1]])
        self.assertEqual(label, f"{M[1]} (fallback after HTTP 503 on {M[0]})")
        # each model gets its own body (its own thinking config)
        self.assertEqual(t.calls[2]["json"]["generationConfig"]["thinkingConfig"], main._thinking_config(M[1]))

    def test_fallback_model_needing_its_own_retry_is_named(self):
        t = self.transport([err(503), err(503), err(503), ok_text("x")])
        _text, label = asyncio.run(main._gemini_generate("hi"))
        self.assertEqual(t.models, [M[0], M[0], M[1], M[1]])
        self.assertEqual(label, f"{M[1]} (fallback after HTTP 503 on {M[0]}; retry after HTTP 503)")

    def test_429_retries_then_falls_back_the_same_way(self):
        t = self.transport([err(429), ok_text("retried")])
        text, label = asyncio.run(main._gemini_generate("hi"))
        self.assertEqual((text, t.models), ("retried", [M[0], M[0]]))
        self.assertEqual(label, f"{M[0]} (retry after HTTP 429)")

        t = self.transport([err(429), err(429), ok_text("fallback")])
        text, label = asyncio.run(main._gemini_generate("hi"))
        self.assertEqual((text, t.models), ("fallback", [M[0], M[0], M[1]]))
        self.assertEqual(label, f"{M[1]} (fallback after HTTP 429 on {M[0]})")

    def test_500_502_504_and_network_errors_are_transient(self):
        for failure in (err(500), err(502), err(504), httpx.ReadTimeout("slow"), httpx.ConnectTimeout("slow"),
                        httpx.ConnectError("refused")):
            t = self.transport([failure, ok_text("ok")])
            text, _label = asyncio.run(main._gemini_generate("hi"))
            self.assertEqual(text, "ok", failure)
            self.assertEqual(t.models, [M[0], M[0]], failure)

    def test_404_model_moves_to_next_model_without_retry(self):
        t = self.transport([err(404, "models/gemini-3-flash is not found"), ok_text("ok")])
        text, label = asyncio.run(main._gemini_generate("hi"))
        self.assertEqual(text, "ok")
        self.assertEqual(t.models, [M[0], M[1]])
        self.assertEqual(label, f"{M[1]} (fallback after HTTP 404 on {M[0]})")

    def test_backoff_is_jittered_inside_the_configured_window(self):
        self.patch(main, "_GEMINI_BACKOFF_S", (0.05, 0.15))
        t = self.transport([err(503), ok_text("ok")])
        asyncio.run(main._gemini_generate("hi"))
        gap = t.calls[1]["at"] - t.calls[0]["at"]
        self.assertGreaterEqual(gap, 0.05)
        self.assertLess(gap, 1.0)

    def test_function_calling_rounds_use_the_same_resilience(self):
        call = {"functionCall": {"name": "get_token_overview", "args": {}}}
        t = self.transport([err(503), ok_parts([call])])
        content, label, error = asyncio.run(main._gemini_fc_call([{"role": "user", "parts": [{"text": "hi"}]}]))
        self.assertIsNone(error)
        self.assertEqual(content["parts"], [call])
        self.assertEqual(label, f"{M[0]} (retry after HTTP 503)")
        self.assertEqual(t.models, [M[0], M[0]])
        self.assertIn("tools", t.calls[0]["json"])


# --------------------------------------------------------------- fail fast
class TestNonTransientFailFast(_Base):
    def test_400_401_403_fail_fast_without_retry_or_model_cycling(self):
        for status in (400, 401, 403):
            t = self.transport([err(status, "API key secret-gemini-key not valid")], default=ok_text("never reached"))
            text, error = asyncio.run(main._gemini_generate("hi"))
            self.assertIsNone(text, status)
            self.assertEqual(t.models, [M[0]], status)
            self.assertTrue(error.startswith(f"HTTP {status} on {M[0]}"), error)
            self.assertNotIn("secret-gemini-key", error)

    def test_fail_fast_on_a_fallback_model_stops_there(self):
        t = self.transport([err(503), err(503), err(400)], default=ok_text("never reached"))
        text, error = asyncio.run(main._gemini_generate("hi"))
        self.assertIsNone(text)
        self.assertEqual(t.models, [M[0], M[0], M[1]])
        self.assertTrue(error.startswith(f"HTTP 400 on {M[1]}"))

    def test_403_fails_fast_in_function_calling_too(self):
        t = self.transport([err(403)], default=ok_text("never reached"))
        content, model, error = asyncio.run(main._gemini_fc_call([{"role": "user", "parts": [{"text": "hi"}]}]))
        self.assertEqual((content, model), (None, None))
        self.assertTrue(error.startswith(f"HTTP 403 on {M[0]}"))
        self.assertEqual(len(t.calls), 1)

    def test_400_on_sentinel_briefing_is_the_labelled_rule_based_fallback(self):
        t = self.transport([err(400)], default=ok_text(GROUNDED_BRIEFING))
        b = _sentinel_post(self.client).json()
        self.assertEqual((b["source"], b["summary_mode"], b["model"]), ("rules", "rule-based", None))
        self.assertTrue(b["note"].startswith(f"Gemini unavailable (HTTP 400 on {M[0]}"), b["note"])
        self.assertEqual(len(t.calls), 1)


# -------------------------------------------------------- everything fails
class TestAllModelsFail(_Base):
    def test_all_models_failing_returns_the_last_error(self):
        t = self.transport()  # every call 503s
        text, error = asyncio.run(main._gemini_generate("hi"))
        self.assertIsNone(text)
        self.assertEqual(t.models, [m for m in M for _ in (0, 1)])  # one retry per model, nothing more
        self.assertTrue(error.startswith(f"HTTP 503 on {M[-1]}"), error)

    def test_agent_report_falls_back_to_labelled_rules_as_today(self):
        self.transport()
        body = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN}).json()
        self.assertEqual(body["agent_mode"], "pipeline")
        self.assertEqual(body["explanation"]["source"], "rules")
        details = [s["detail"] for s in body["steps"]]
        self.assertTrue(any(d.startswith(f"Loop unavailable (HTTP 503 on {M[-1]}") for d in details), details)
        self.assertTrue(any(d.startswith(f"Gemini unavailable (HTTP 503 on {M[-1]}") and d.endswith("rule-based summary used")
                            for d in details), details)

    def test_sentinel_briefing_falls_back_to_labelled_rules(self):
        self.transport()
        b = _sentinel_post(self.client).json()
        self.assertEqual((b["source"], b["summary_mode"]), ("rules", "rule-based"))
        self.assertTrue(b["note"].startswith(f"Gemini unavailable (HTTP 503 on {M[-1]}"), b["note"])
        self.assertTrue(b["text"].startswith("Rule-based alert for PIPPIN (LIVE data)"))


# ------------------------------------------------------------ transparency
class TestAnsweringModelIsNamed(_Base):
    def test_sentinel_briefing_names_the_fallback_model(self):
        self.transport([err(503), err(503), ok_text(GROUNDED_BRIEFING)])
        b = _sentinel_post(self.client).json()
        self.assertEqual((b["source"], b["summary_mode"]), ("gemini", "gemini"))
        self.assertEqual(b["model"], f"{M[1]} (fallback after HTTP 503 on {M[0]})")

    def test_agent_step_detail_names_the_model_and_conversation_sticks_to_it(self):
        planning = ok_parts([{"functionCall": {"name": "get_token_overview", "args": {}}},
                             {"functionCall": {"name": "calculate_risk_signals", "args": {}}}])
        summary = ok_text("Observation: The token overview and the Python risk engine results were collected.\n"
                          "Interpretation: The verdict comes from the Python risk engine.\n"
                          "Risks: See the risk signals listed by the risk engine.\n"
                          "Limits: Single snapshot of public market data; this is not investment advice.")
        t = self.transport([err(503), err(503), planning, summary])
        body = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN}).json()
        self.assertEqual(body["agent_mode"], "function-calling")
        self.assertEqual(body["explanation"]["source"], "gemini")
        self.assertEqual(t.models, [M[0], M[0], M[1], M[1]])  # round 2 starts on the model that answered
        final = [s for s in body["steps"] if s["tool"] == "generate_explanation (Gemini)"][0]
        self.assertIn(f"{M[1]} (fallback after HTTP 503 on {M[0]} earlier in this request)", final["detail"])

    def test_first_try_success_label_is_unchanged(self):
        self.transport([ok_text("ok")])
        self.assertEqual(asyncio.run(main._gemini_generate("hi")), ("ok", M[0]))


# ---------------------------------------------------------------- deadlines
class TestDeadlineDiscipline(_Base):
    def test_retry_skipped_when_the_budget_is_nearly_exhausted(self):
        self.patch(main, "_GEMINI_BACKOFF_S", (1.0, 2.0))  # real backoff
        t = self.transport()

        async def run():
            with main._gemini_budget(3.0):
                return await main._gemini_generate("hi")

        t0 = time.monotonic()
        text, error = asyncio.run(run())
        self.assertLess(time.monotonic() - t0, 1.0)  # no backoff sleep, no extra attempt
        self.assertIsNone(text)
        self.assertEqual(t.models, [M[0]])
        self.assertIn("retry skipped", error)
        self.assertIn("to stay inside the request deadline", error)
        self.assertIsNone(main._GEMINI_SCOPE.get())  # the scope never leaks

    def test_attempt_timeout_is_capped_to_the_time_left(self):
        async def hangs(kwargs):
            await asyncio.sleep(kwargs["timeout"])
            raise httpx.ReadTimeout("read timed out")

        t = self.transport([hangs], default=ok_text("too late"))

        async def run():
            with main._gemini_budget(2.0):
                return await asyncio.wait_for(main._gemini_generate("hi"), timeout=2.0)

        t0 = time.monotonic()
        text, error = asyncio.run(run())  # returns its own error - wait_for never fires
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertIsNone(text)
        self.assertLessEqual(t.calls[0]["timeout"], 2.0)
        self.assertTrue(error.startswith(f"ReadTimeout on {M[0]}"), error)
        self.assertEqual(len(t.calls), 1)

    def test_without_a_scope_the_old_per_call_cap_applies(self):
        t = self.transport([ok_text("ok")])
        asyncio.run(main._gemini_generate("hi"))
        self.assertLessEqual(t.calls[0]["timeout"], main._GEMINI_ATTEMPT_TIMEOUT_S)

    def test_agent_pipeline_retries_never_overrun_the_request_deadline(self):
        self.patch(main, "_GEMINI_BACKOFF_S", (1.0, 2.0))  # real backoff
        self.patch(main, "_AGENT_DEADLINE_S", 10.8)  # > 10s, so the explanation call is attempted

        async def fc_down(contents, tools=None):
            return None, None, "offline"

        async def slow_503(kwargs):
            await asyncio.sleep(0.4)
            return err(503)

        self.patch(main, "_gemini_fc_call", fc_down)
        t = self.transport(default=None)
        t.default = slow_503
        t0 = time.monotonic()
        body = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN}).json()
        self.assertLess(time.monotonic() - t0, 10.8)
        self.assertEqual(body["agent_mode"], "pipeline")  # complete data, not a partial report
        self.assertEqual(body["explanation"]["source"], "rules")
        detail = [s["detail"] for s in body["steps"] if s["tool"].startswith("generate_explanation")][0]
        self.assertIn("to stay inside the request deadline", detail)
        self.assertNotIn("timed out inside the request deadline", detail)  # finished on its own, not cancelled
        self.assertLess(len(t.calls), 2 * len(M))


# ------------------------------------------------- grounding, cost bounds
class TestGroundingAndCostBoundsUnchanged(_Base):
    def test_grounding_rejection_does_not_trigger_model_shopping(self):
        t = self.transport([ok_text("Liquidity fell 77.7% in an hour. The mint authority may have changed.")],
                           default=ok_text(GROUNDED_BRIEFING))
        b = _sentinel_post(self.client).json()
        self.assertEqual(b["summary_mode"], "rule-based")
        self.assertIn("not in the alert evidence", b["note"])
        self.assertEqual(len(t.calls), 1)  # the grounded draft another model would give is never requested

    def test_fallback_model_draft_gets_the_same_checks(self):
        self.transport([err(503), err(503), ok_text("Main-pool liquidity fell 40.0% since the last check. This looks like a rug pull.")])
        b = _sentinel_post(self.client).json()
        self.assertEqual(b["summary_mode"], "rule-based")
        self.assertIn("accusatory", b["note"])

    def test_agent_rejected_draft_is_not_reasked(self):
        planning = ok_parts([{"functionCall": {"name": "get_token_overview", "args": {}}},
                             {"functionCall": {"name": "calculate_risk_signals", "args": {}}}])
        invented = ok_text("Observation: Liquidity is $9,999,999.\nInterpretation: x\nRisks: x\nLimits: x")
        t = self.transport([planning, invented], default=ok_text("Observation: never requested"))
        body = self.client.post("/api/agent", json={"token_address": SAMPLE_TOKEN}).json()
        self.assertEqual(body["agent_mode"], "function-calling")
        self.assertEqual(body["explanation"]["source"], "rules")
        self.assertTrue(any(s["status"] == "fallback" and "rejected" in s["detail"] for s in body["steps"]))
        self.assertEqual(len(t.calls), 2)

    def test_retries_count_against_the_same_request(self):
        self.transport([err(503), err(503), ok_text(GROUNDED_BRIEFING)])
        _sentinel_post(self.client)
        self.assertEqual(sum(len(v) for v in main._AI_RATE.values()), 1)  # one AI request, however many attempts


def _sentinel_post(client):
    base = main.sentinel_diff(_snap("2026-12-10T08:00:00+00:00"), None,
                              _snap("2026-12-10T08:15:00+00:00", liq=60_000.0, mint=AUTH_A))
    return client.post("/api/sentinel/explain", json={
        "token": {"address": REAL_TOKEN, "name": "Pippin", "symbol": "PIPPIN"}, "mode": "live", "events": base["events"]})


def _snap(checked_at, liq=100_000.0, mint=None):
    def sec(endpoint, **kw):
        return {"available": True, "endpoint": endpoint, "source": "/" + endpoint, **kw}

    return {
        "token_address": REAL_TOKEN, "checked_at": checked_at, "mode": "live",
        "main_pool": {"available": True, "address": POOL_ADDR},
        "sections": {
            "price": sec("token_price_simple", value_usd=1.0),
            "liquidity": sec("pool_state", value_usd=liq, pool_address=POOL_ADDR),
            "top_holders": sec("top_holders", top10_share_pct=30.0),
            "holders": sec("token_holders_chart", count=10_000),
            "authorities": sec("Solana RPC getAccountInfo", mint_authority=mint, freeze_authority=None),
            "liquidity_events": sec("pool_liquidity_events", events=[]),
            "trades": sec("token_trades", count=20, sell_share_pct=40.0, sell_volume_usd=400.0,
                          buy_volume_usd=600.0, buy_count=10, sell_count=10),
        },
    }


class ThinkingConfigTests(unittest.TestCase):
    def test_gemini_2_0_gets_no_thinking_config(self):
        # 2.0 models have no thinking mode; a thinkingConfig risks an
        # HTTP 400, which fails fast and would cut off later fallbacks.
        self.assertEqual(main._thinking_config("gemini-2.0-flash"), {})

    def test_other_models_keep_their_thinking_config(self):
        self.assertEqual(main._thinking_config("gemini-2.5-flash-lite"),
                         {"thinkingBudget": 512})
        self.assertEqual(main._thinking_config("gemini-3-flash"),
                         {"thinkingLevel": "low"})
        self.assertEqual(main._thinking_config("gemini-flash-latest"),
                         {"thinkingLevel": "low"})


if __name__ == "__main__":
    unittest.main()

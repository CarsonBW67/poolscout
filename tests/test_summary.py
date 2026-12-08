"""Offline tests for POST /api/summary (no network, no Gemini key needed).

CoinGecko is forced into SAMPLE mode by making app.coingecko._get raise a
404, and Gemini is either absent (rule-based path) or stubbed.
"""

import pytest
from fastapi.testclient import TestClient

import app.coingecko as cg
import app.main as main

SAMPLE_POOL = "SampLe1WifSoLPooLAddre55xxxxxxxxxxxxxxxxxx"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def not_found(path):
        raise cg.CoinGeckoError("offline test", status=404)

    monkeypatch.setattr(cg, "_get", not_found)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    for cache in (main._SUMMARY_FEED_CACHE, main._SUMMARY_OHLCV_CACHE, main._SUMMARY_STATS_CACHE,
                  main._SUMMARY_TEXT_CACHE, main._SUMMARY_STATS_RATE, main._AI_RATE):
        cache.clear()
    yield


client = TestClient(main.app)


def test_auto_stats_pack_ranks_feed_and_explains_picks():
    r = client.post("/api/summary", json={"selection": "auto", "ai": False})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"] is None
    pack = body["stats"]
    assert pack["mode"] == "sample"
    assert 0 < len(pack["coins"]) <= main.SUMMARY_MAX_COINS
    for coin in pack["coins"]:
        assert coin["picked_for"], "every pick must say why it was picked"
        assert set(coin["trends"]) == set(main.SUMMARY_TREND_RANGES)
        assert coin["verdict"] in main._SUMMARY_VERDICTS


def test_ai_summary_falls_back_to_labelled_rules_without_gemini():
    r = client.post("/api/summary", json={"selection": "auto", "ai": True})
    assert r.status_code == 200
    s = r.json()["summary"]
    assert s["source"] == "rules" and s["summary_mode"] == "rule-based"
    assert set(s["sections"]) == {"standouts", "trends", "watch_outs"}
    assert s["text"].startswith("Standouts:")
    assert main._summary_ungrounded(s["text"], s["facts"]) == []


def test_gemini_draft_with_invented_figure_is_rejected(monkeypatch):
    async def fake(prompt):
        return "Standouts: A moved +999.9%.\nTrends: all up.\nWatch-outs: none.", "gemini-test"

    monkeypatch.setattr(main, "_gemini_generate", fake)
    s = client.post("/api/summary", json={"selection": "auto", "ai": True}).json()["summary"]
    assert s["summary_mode"] == "rule-based"
    assert "not in the stats pack" in s["note"]


def test_grounded_gemini_draft_is_accepted(monkeypatch):
    pack = client.post("/api/summary", json={"selection": "auto"}).json()["stats"]
    lead = pack["coins"][0]
    text = (
        f"Standouts: {lead['name']} shows {lead['display']['change_24h']} over 24h.\n"
        f"Trends: The median 24h change is {pack['set']['display']['median_change_24h']}.\n"
        "Watch-outs: Some coins show Higher risk signals."
    )

    async def fake(prompt):
        return text, "gemini-test"

    monkeypatch.setattr(main, "_gemini_generate", fake)
    main._SUMMARY_TEXT_CACHE.clear()
    s = client.post("/api/summary", json={"selection": "auto", "ai": True}).json()["summary"]
    assert s["summary_mode"] == "gemini"


def test_custom_selection_validation_and_resolution():
    assert client.post("/api/summary", json={"selection": "custom", "addresses": []}).status_code == 400
    assert client.post("/api/summary", json={"selection": "custom", "addresses": "x"}).status_code == 400
    r = client.post("/api/summary", json={"selection": "custom", "addresses": [SAMPLE_POOL, "not a valid address!"]})
    pack = r.json()["stats"]
    assert [c["address"] for c in pack["coins"]] == [SAMPLE_POOL]
    assert pack["coins"][0]["picked_for"][0]["category"] == "custom"


def test_ai_requests_share_the_agent_rate_limit():
    codes = [client.post("/api/summary", json={"selection": "auto", "ai": True}).status_code
             for _ in range(main._AI_RATE_MAX + 1)]
    assert codes[-1] == 429

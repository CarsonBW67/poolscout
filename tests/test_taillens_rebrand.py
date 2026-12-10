"""TailLens rebrand checks (stdlib unittest; also collected by pytest).

PoolScout is renamed TailLens. User-visible text carries the new name;
internal identifiers that existing browsers have stored data under
(localStorage keys) are deliberately kept, so nothing stored is lost.
The rename is naming only.
"""
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402

OLD_KEYS = (
    "poolscout_imports_v1", "poolscout_likes_v1", "poolscout_pagesize_v1", "poolscout_share_charts_v1",
    "poolscout_ai_results_v1", "poolscout_sentinel_watchlist", "poolscout_sentinel_alerts", "poolscout_sentinel_settings",
)


class TestTailLensBranding(unittest.TestCase):
    def setUp(self):
        self.html = main.INDEX_HTML

    def test_page_title_wordmark_tagline_and_footer(self):
        self.assertIn("<title>TailLens — Discover, Investigate, Monitor Solana Tokens</title>", self.html)
        self.assertIn('<span class="word-pool">Tail</span><span class="word-scout">Lens</span>', self.html)
        self.assertIn("Discover, Investigate, Monitor &mdash; one evidence-grounded research lifecycle", self.html)
        self.assertIn("TailLens — Discover, Investigate, Monitor. Built for the Superteam Earn", self.html)
        self.assertEqual(main.app.title, "TailLens")

    def test_no_user_visible_poolscout_left(self):
        visible = self.html
        for k in OLD_KEYS:
            visible = visible.replace("'" + k + "'", "")
        visible = visible.replace("'poolscout-sentinel-'", "")  # internal notification tag, never shown
        self.assertIsNone(re.search(r"pool\s*scout", visible, re.I), "PoolScout still appears in the page")
        self.assertIn("a.download = 'taillens-ai-results-'", self.html)

    def test_existing_local_storage_keys_are_kept(self):
        for k in OLD_KEYS:
            self.assertIn("'" + k + "'", self.html, k)
        self.assertIn("const LS_SENTINEL_WATCH_KEY = 'poolscout_sentinel_watchlist';", self.html)

    def test_sentinel_notifications_and_discord_prefix(self):
        self.assertIn("new Notification('TailLens Sentinel · '", self.html)
        self.assertIn("const body = '**TailLens Sentinel — '", self.html)
        self.assertIn("username: 'TailLens Sentinel'", self.html)
        self.assertIn("sentinelPostDiscord('TailLens Sentinel test message", self.html)

    def test_backend_user_facing_text_and_prompts(self):
        src = (Path(__file__).resolve().parent.parent / "app" / "main.py").read_text(encoding="utf-8")
        python_part = src[src.index('"""', src.index('INDEX_HTML = """') + 20) + 3:]
        self.assertNotIn("PoolScout", python_part)
        text = main._rules_explain({"name": "T", "symbol": "T", "breakdown": {}, "risk_signals": [], "unknowns": []})
        self.assertIn("TailLens does not audit contract code", text)
        self.assertIn("This is research information, not investment advice.", text)

    def test_routes_unchanged(self):
        paths = {r.path for r in main.app.routes}
        for p in ("/api/scout", "/api/diligence/{token_address}", "/api/agent", "/api/summary", "/api/sentinel/check",
                  "/api/sentinel/diff", "/api/sentinel/explain", "/api/sentinel/rules", "/healthz"):
            self.assertIn(p, paths)
        self.assertEqual(TestClient(main.app).get("/healthz").json(), {"ok": True})


if __name__ == "__main__":
    unittest.main()

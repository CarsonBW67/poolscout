# PoolScout

**Discover. Investigate. Explain.**

PoolScout is an AI-powered Solana research agent for new-pool discovery,
token due diligence and evidence-grounded market-move analysis, built on
top of the CoinGecko API's onchain data (network: `solana`).
**Live demo:** https://poolscout-fawn.vercel.app
**Demo video (3:01):** https://www.youtube.com/watch?v=mPiETz1_hK8
**Development log:** see [HACKATHON_CHANGELOG.md](HACKATHON_CHANGELOG.md) — everything was built during the hackathon (1–15 Dec 2026); the project build started 5 Dec 2026.

**Solana positioning:** market data comes from CoinGecko's onchain API
(network: solana). Mint / freeze authority and total supply are additionally
verified **directly against Solana RPC** (`getAccountInfo` on the mint
account) — see "How Solana is used".

It has five views, plus a per-token detail page:
- **Scout** — pulls new and trending Solana pools from CoinGecko (the
feed merges several pages of each source, de-duplicated, into 50 pools),
scores each one against a transparent set of risk rules, and shows a daily brief
with the exact reasons for every score. Verdicts describe observed risk
signals (lower / mixed / higher) from public market data — they are
research signals, not investment advice.
- **Diligence** — paste any Solana token address and get a one-page memo:
price, market cap, FDV, liquidity, pool age, 24h volume, and whatever
security/metadata CoinGecko's onchain API exposes for that token. Every
figure is shown next to the exact endpoint it came from.
- **Discover (on Scout)** — keyword search, one unified filter + sort zone
(All / Imported / Liked), heart likes, and an **Import** button that pulls
any Solana token by address into the list as a scored row (violet glass
"Imported" badge). Imports and likes persist in the browser
(localStorage), so they are still there on the next visit.
- **Trends** — pick pools (the shared checkbox picker, with the same
Imported / Liked filters) and compare their price or volume-per-interval
history from CoinGecko OHLCV over 1H / 24H / 7D / 30D, with a sortable
results table, a current-liquidity strip, rule-based observations, and an
AI investigation button that explains the comparison.
- **Share** — Market Share & Compare: the same coin selection as Trends
(with the same Imported / Liked filters and price / score sorting) shown
as a share pie with a dashed market-average (equal-share) overlay that can
be toggled off, plus a multiples bar chart where the smallest selected
coin counts as 100% and hovering shows exact figures. A frosted-glass
switch flips the metric between market share (liquidity) and value
(price), and an AI investigation button summarises the comparison.
- **Summary** — an AI summary over the most outstanding coins in the
current Scout feed (Top 10, 20, 50 or a custom count; server-ranked from
a computed stats pack: biggest 24h
gainers and decliners, highest 24h volume, highest liquidity, highest
Scout score), each shown with a "why it was picked" chip. "My picks"
reuses the Trends/Share checkbox picker (All / Imported / Liked filters,
same saved likes and imports, max 50). A compact stats table comes first
(price, 24h change, 24h volume, liquidity, age, Scout score/verdict, 24H
and 7D OHLCV trend direction); "Generate AI summary" then writes
Standouts / Trends / Watch-outs from those figures only, labelled as
Gemini-written or rule-based.
Every number on screen is either a live CoinGecko API response or, when no
live data is available, built-in **SAMPLE** data clearly labelled with a
banner: "SAMPLE DATA — add a CoinGecko API key for live data". The one
exception is mint / freeze authority and total supply, which are verified
**directly against Solana RPC** rather than through CoinGecko — see
"How Solana is used".
Built for the Superteam Earn **"Long Tail: AI Agents with CoinGecko Data"**
hackathon. Project build started 5 Dec 2026, during the hackathon period (from 1 Dec 2026).

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# edit .env if you have a CoinGecko API key, otherwise leave it as-is
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Then open `http://localhost:8000` in a browser.

### Docker

```bash
docker build -t poolscout .
docker run --rm -p 8000:8000 --env-file .env poolscout
```

## Configuration

PoolScout is configured entirely through environment variables — no key is
ever hardcoded or committed:

| Variable | Meaning |
|----------|---------|
| `COINGECKO_API_KEY` | Your CoinGecko API key. Leave empty to run in sample mode. |
| `COINGECKO_API_PLAN` | `pro` for an Analyst/Pro key, `demo` for a Demo key or no key. |
| `PORT` | Port uvicorn listens on (default `8000`). |
| `GEMINI_API_KEY` | Google Gemini key for the AI explanation layer. Leave empty to use the built-in rule-based summaries (clearly labelled). |
| `SOLANA_RPC_URL` | Solana JSON-RPC endpoint for the direct mint check (default `https://api.mainnet-beta.solana.com`; no key required). |

Base URL / header selection:
- `COINGECKO_API_KEY` set **and** `COINGECKO_API_PLAN=pro`
  → `https://pro-api.coingecko.com/api/v3` with header `x-cg-pro-api-key`
- `COINGECKO_API_KEY` set, any other plan (`demo`)
  → `https://api.coingecko.com/api/v3` with header `x-cg-demo-api-key`
- No `COINGECKO_API_KEY`
  → `https://api.coingecko.com/api/v3`, no auth header (public access)

If a live call fails for any reason (no key, invalid key, rate limit,
network error, unexpected response shape), PoolScout automatically falls
back to realistic, clearly-labelled **SAMPLE MODE** data rather than
crashing or showing a blank page.

## How the CoinGecko API is used

All endpoint paths live in one config block at the top of
`app/coingecko.py` so they're easy to audit or fix against
docs.coingecko.com. PoolScout calls these onchain endpoints, always on the
`solana` network:

| Endpoint | Drives |
|----------|--------|
| `GET /onchain/networks/solana/new_pools` | The Scout tab's "new pools" feed |
| `GET /onchain/networks/solana/trending_pools` | The Scout tab's "trending pools" feed (merged with new pools) |
| `GET /onchain/networks/solana/tokens/{address}/info` | Diligence memo: name, symbol, description, websites, GT score |
| `GET /onchain/networks/solana/tokens/{address}` | Diligence memo: price, market cap, FDV, liquidity, 24h volume |
| `GET /onchain/networks/solana/tokens/{address}/pools` | Diligence memo: pool age, pools found for the token |

CoinGecko's onchain endpoints return a JSON:API-style `{data, included}`
shape. PoolScout parses this defensively throughout — if an attribute is
missing, the UI shows `n/a` instead of crashing.

## How Solana is used

PoolScout is Solana-only: every CoinGecko onchain call is pinned to
`network = "solana"` in `app/coingecko.py`. The Scout tab surfaces pools on
Solana DEXs (new and trending), and the Diligence tab accepts a
user-supplied **Solana token address** (an SPL token mint address) and
looks up its price, liquidity, pools and metadata via CoinGecko's Solana
onchain data.

One check does talk to Solana directly: `app/solana.py` reads a token's
mint account via Solana JSON-RPC (`getAccountInfo`, public mainnet
endpoint by default, `SOLANA_RPC_URL` to override) and parses the SPL
Token / Token-2022 mint layout, so mint authority, freeze authority and
total supply are verified on-chain rather than only through an API. It
powers `GET /api/solana/{token_address}` and runs as a step of the
research agent, whose authority signals prefer the RPC result whenever
it is available.

## Risk rules

Shown next to every pool in the Scout tab, and implemented in
`app/scoring.py`. Score starts at 100:

| Condition | Deduction |
|-----------|-----------|
| Liquidity < $10,000 | -40 |
| $10,000 ≤ Liquidity < $50,000 | -20 |
| Pool age < 1 hour (brand new) | -15 |
| 1 hour ≤ Pool age < 24 hours | -5 |
| 24h volume / liquidity ratio > 20 (unusually high — a signal, not proof of wash trading) | -15 |
| 24h volume / liquidity ratio < 0.05 (very low activity) | -10 |
| 24h buys = 0 or 24h sells = 0 (one-sided flow) | -10 |
| Reserve (liquidity) data missing | -10 |
| Price data missing | -10 |

## Research agent

`POST /api/agent` runs the PoolScout research agent on one token address.
When `GEMINI_API_KEY` is configured, the agent runs as a **Gemini
function-calling loop**: the model plans the investigation itself, chooses
and orders the tools below, may batch independent calls in one turn, and
writes the final summary from the tool results it gathered. Every number
is computed by Python — the model never calculates scores — and each
executed tool is listed in the report's step trace.

| Tool | What it does |
| --- | --- |
| `get_token_overview` | CoinGecko token info + data + pools (fetched in parallel), holder count / distribution, CoinGecko-reported mint/freeze authority |
| `get_top_holders` | Top holders and their combined supply share (CoinGecko) |
| `get_mint_authorities` | Mint / freeze authority, supply and decimals read directly from Solana RPC |
| `get_pool_ohlcv` | Main-pool OHLCV price change over 1H / 24H / 7D / 30D |
| `calculate_risk_signals` | The Python risk engine: score, verdict, breakdown, risk / positive / unknown signals, data confidence |

The report presents **Risk signals**, **Positive signals** and
**Unknowns** separately, with a **Data Confidence** rating kept apart from
the risk score (missing data is unknown, not automatically risky). If the
function-calling loop is unavailable (no key, an API failure, or a 35 s
budget overrun), the agent falls back to a deterministic pipeline that
collects the same data — with the independent collectors running in
parallel — and the summary falls back further to a clearly labelled
rule-based text when Gemini cannot be reached. Set `GEMINI_API_KEY` in
the environment to enable the AI agent.

## AI Summary

`POST /api/summary` powers the Summary tab. The server first computes a
stats pack — the top N outstanding feed coins (N selectable: 10, 20, 50
or a custom number up to 50; round-robin over the biggest 24h
gainers/decliners, highest 24h volume, highest liquidity and highest
Scout score), or a custom selection sent as
`{selection, addresses?, pools?, ai, top_n?}` — including per-coin 24H and 7D
OHLCV trend direction and momentum, set-level aggregates and risk signals.
Only then may Gemini write the Standouts / Trends / Watch-outs prose, and
only from the pack's formatted figures: the draft is checked for the
three sections, for any figure not present in the pack, and for advice
or prediction language, and is replaced by a deterministic rule-based
summary from the same pack when any check fails or Gemini is unavailable.
Every response labels its mode (`summary_mode`: `gemini` or `rule-based`)
and includes the facts object the prose was written from. A fresh default
summary costs about 22 CoinGecko calls (feed + 2 OHLCV ranges × 10 coins)
and is cached for 2 minutes; trend ranges are the single setting
`SUMMARY_TREND_RANGES = ("24H", "7D")` in `app/main.py`.

**Drivers — why prices moved.** The brief adds a fourth section that
tries to explain the biggest 24h moves (coins moving 5% or more, up to 3
per brief). The agent investigates with three CoinGecko evidence tools —
it chooses which coins and which tools to call, or a deterministic
pipeline investigates the biggest movers when the agent loop is
unavailable:

- `get_category_moves` — the token's GeckoTerminal/CoinGecko categories
  and each category's 24h/6h volume change (from `/onchain/categories`),
  to test whether a move was category-wide.
- `get_new_pool_activity` — every pool trading the token: how many
  opened in the last 24h and the liquidity they added (the inflow
  evidence; outflows can't be measured from a snapshot, and the
  evidence says so), plus 1h/6h volume against the 24h hourly average
  and 24h buy/sell counts.
- `get_coin_insights` — CoinGecko Coin Insights (`/insights`), the
  AI-generated insight titles for the coin from the last 7 days, when
  the token is listed on CoinGecko and the plan provides them.

Python fetches and formats every figure; the model only phrases the
result. The Drivers paragraph is verified like the rest of the brief,
plus a hedging check: any sentence that states a cause ("due to",
"driven by", …) must also hedge ("likely", "consistent with", …), or
the paragraph is replaced by labelled rule-based inferences, which are
always hedged. Endpoints a plan doesn't include report "unavailable" —
never invented values — and no network calls are made in SAMPLE mode.

## Limitations

- Scores are a single-point-in-time snapshot of public market data.
- Holder concentration and mint/freeze authority are shown when CoinGecko
  reports them for a token, and listed as Unknowns when it does not.
- PoolScout does not audit contract code and does not execute trades.
  Nothing here is investment advice.

Score is clamped to 0–100. Verdicts:
- **70+** → "Lower risk signals"
- **40–69** → "Mixed risk signals"
- **below 40** → "Higher risk signals"

## API endpoints

- `GET /` — the single-page app (Scout / Diligence / Trends / Share / Summary tabs + token detail view)
- `POST /api/summary` — `{selection, addresses?, pools?, ai, top_n?}` → stats pack for the top N outstanding feed coins (or custom picks) and, when `ai` is true, a Standouts / Trends / Watch-outs / Drivers summary (`summary_mode`: `gemini` or `rule-based`)
- `GET /api/token/{token_address}` — a scored Scout-style pool entry for any token address (powers homepage Import)
- `GET /api/solana/{token_address}` — direct Solana RPC mint-account read (mint / freeze authority, supply, token program), independent of CoinGecko
- `POST /api/share/explain` — `{metric, coins}` → Gemini investigation summary for the Share comparison (rule-based fallback)
- `GET /api/scout` — `{mode: "live"|"sample", pools: [...]}`
- `POST /api/trends/explain` — `{addresses, metric, range}` → Gemini investigation summary of the selected Trends pools (rule-based fallback)
- `POST /api/agent` — `{token_address}` → research-agent report (tool steps, risk / positive / unknown signals, data confidence, explanation)
- `GET /api/diligence/{token_address}` — `{mode, token_address, memo}` where
every memo field is `{value, source}`, or a clear error JSON if the token
can't be resolved
- `GET /healthz` — `{"ok": true}`

Quick checks against the live deployment (BONK as the example token):

```bash
curl https://poolscout-fawn.vercel.app/api/diligence/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
curl https://poolscout-fawn.vercel.app/api/solana/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
curl -X POST https://poolscout-fawn.vercel.app/api/agent -H 'Content-Type: application/json' -d '{"token_address": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"}'
```

## Screenshots

**Scout tab — live CoinGecko pools with scores, verdicts and risk reasons:**

![Scout tab with live pools](screenshots/scout-live.png)

**Diligence memo — Bonk (live data, every figure sourced from CoinGecko):**

![Diligence memo for Bonk](screenshots/diligence-memo.png)

**Research Agent — visible tool steps, risk / positive / unknown signals, and a Gemini-written summary grounded in the computed facts (Bonk):**

![Research Agent report](screenshots/agent-report.png)

**Summary — AI brief over the most outstanding coins, with the Drivers section explaining why prices moved (evidence tools: categories, new-pool activity, Coin Insights):**

![Summary with Drivers](screenshots/summary-drivers.png)

## Project layout

```
app/main.py        FastAPI app, routes, and the embedded frontend
app/coingecko.py   CoinGecko API client, endpoint config, sample data, fallback logic
app/scoring.py     Transparent risk scoring rules
requirements.txt
Dockerfile
.env.example
README.md
.gitignore
```

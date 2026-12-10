# TailLens

**Discover. Investigate. Monitor.**

Other tools discover tokens, score risks or monitor changes. TailLens connects
all three into one evidence-grounded research lifecycle — Discover,
Investigate, Monitor.

TailLens is an AI-powered Solana research agent for new-pool discovery,
token due diligence, evidence-grounded market-move analysis and watchlist
monitoring, built on top of the CoinGecko API's onchain data (network: `solana`).

> **Formerly PoolScout.** The project was renamed to TailLens on 10 Dec 2026
> because the old name collides with many same-named hackathon repositories.
> The rename is naming only — it does not change any functionality. The live
> demo URL, the demo video and the screenshots below predate the rename and
> still show the PoolScout name.

**Live demo:** https://poolscout-fawn.vercel.app
**Demo video (2:57):** https://www.youtube.com/watch?v=ZdCEJn61fTE — recorded on 9 Dec 2026, before the Sentinel tab existed and before the rename (it shows the PoolScout name); it walks through the first five tabs (Scout, Diligence, Trends, Share, Summary) and does not show Sentinel.
**Development log:** see [HACKATHON_CHANGELOG.md](HACKATHON_CHANGELOG.md) — everything was built during the hackathon (1–15 Dec 2026); the project build started 5 Dec 2026.

**Solana positioning:** market data comes from CoinGecko's onchain API
(network: solana). Mint / freeze authority and total supply are additionally
verified **directly against Solana RPC** (`getAccountInfo` on the mint
account) — see "How Solana is used".

It has six views, plus a per-token detail page:
- **Scout** — pulls new and trending Solana pools from CoinGecko (the
feed merges several pages of each source, de-duplicated, into the first 50
pools), scores each one against a transparent set of risk rules, and shows a daily brief
with the exact reasons for every score. The feed grows on demand: paging
past the last loaded page loads the next block of 50 pools
(`/api/scout?limit=`), up to 200 pools; the first 50 are unchanged.
Verdicts describe observed risk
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
current Scout feed (analysis depth Top 10, 20, 50, 100, 150 or 200, or a
custom count up to 200; server-ranked from
a computed stats pack: biggest 24h
gainers and decliners, highest 24h volume, highest liquidity, highest
Scout score), each shown with a "why it was picked" chip. "My picks"
reuses the Trends/Share checkbox picker (All / Imported / Liked filters,
same saved likes and imports, max 50). A compact stats table comes first
(price, 24h change, 24h volume, liquidity, age, Scout score/verdict, 24H
and 7D OHLCV trend direction); "Generate AI summary" then writes
Standouts / Trends / Watch-outs from those figures only, labelled as
Gemini-written or rule-based.
- **Sentinel** — a watchlist monitor (up to 20 tokens) that re-checks each
watched token and raises an alert when one of six rule categories fires:
liquidity drop / large liquidity removal, price move, top-10 holder
concentration, holder count, mint/freeze authority change, and sell-heavy
recent trading. Severity is decided by Python rules; Gemini only writes
the alert briefing, with a labelled rule-based fallback. Warning and
critical alerts are then **investigated automatically** by the Research
Agent's tools, which attach an evidence-based report to the alert (info
alerts can be investigated on request). Checks run on
demand or automatically every 5, 15 or 30 minutes **while the page is
open** — Sentinel is not a 24/7 or background monitor. See "Sentinel".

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
docker build -t taillens .
docker run --rm -p 8000:8000 --env-file .env taillens
```

### Tests

```bash
pip install pytest
python -m pytest -q          # or: python -m unittest discover -s tests -v
```

The suite has 249 offline tests in `tests/` (CoinGecko, Solana RPC and
Gemini are stubbed — nothing touches the network).

## Configuration

TailLens is configured entirely through environment variables — no key is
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
network error, unexpected response shape), TailLens automatically falls
back to realistic, clearly-labelled **SAMPLE MODE** data rather than
crashing or showing a blank page.

## How the CoinGecko API is used

All endpoint paths live in one config block (`ENDPOINTS`) at the top of
`app/coingecko.py` so they're easy to audit or fix against
docs.coingecko.com. TailLens calls these 14 endpoints, always on the
`solana` network where a network applies:

| Endpoint | Drives |
|----------|--------|
| `GET /onchain/networks/solana/new_pools` | The Scout tab's "new pools" feed |
| `GET /onchain/networks/solana/trending_pools` | The Scout tab's "trending pools" feed (merged with new pools) |
| `GET /onchain/networks/solana/tokens/{address}/info` | Diligence memo: name, symbol, description, websites, GT score |
| `GET /onchain/networks/solana/tokens/{address}` | Diligence memo: price, market cap, FDV, liquidity, 24h volume |
| `GET /onchain/networks/solana/tokens/{address}/pools` | Diligence memo: pool age, pools found for the token; Import; Sentinel main-pool resolution |
| `GET /onchain/networks/solana/pools/{pool_address}/ohlcv/{timeframe}` | Trends, token detail chart, research agent `get_pool_ohlcv`, Summary 24H / 7D trends |
| `GET /onchain/networks/solana/tokens/{address}/top_holders` | Research agent `get_top_holders`; Sentinel top-10 holder share |
| `GET /onchain/categories` | Summary Drivers: `get_category_moves` |
| `GET /insights` | Summary Drivers: `get_coin_insights` (CoinGecko Coin Insights) |
| `GET /onchain/networks/solana/pools/{pool_address}/liquidity_events` | Sentinel: recent add / remove-liquidity events on the main pool |
| `GET /onchain/networks/solana/tokens/{token_address}/trades` | Sentinel: buy / sell split of recent trades |
| `GET /onchain/networks/solana/tokens/{token_address}/holders_chart` | Sentinel: latest holder count |
| `GET /onchain/simple/networks/solana/token_price/{addresses}` | Sentinel: current token price |
| `GET /onchain/networks/solana/pools/{address}` | Sentinel: current main-pool liquidity (and a labelled price fallback) |

CoinGecko's onchain endpoints return a JSON:API-style `{data, included}`
shape. TailLens parses this defensively throughout — if an attribute is
missing, the UI shows `n/a` instead of crashing.

## How Solana is used

TailLens is Solana-only: every CoinGecko onchain call is pinned to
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
powers `GET /api/solana/{token_address}`, runs as a step of the
research agent, whose authority signals prefer the RPC result whenever
it is available, and is re-read on every Sentinel check for the
mint/freeze authority rule.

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

`POST /api/agent` runs the TailLens research agent on one token address.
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
the risk score (missing data is unknown, not automatically risky).

**Holder concentration — methodology.** Instead of one unexplained top-10
figure, the report shows four separately labelled figures: the **raw top-10
holder concentration** (as returned by CoinGecko), the **identified LP /
pool wallet share** within the top 10, the **known staked share** and the
**unclassified remainder**. LP / pool wallets are identified only
deterministically — a top-holder address that exactly equals one of the
token's known pool addresses (from the token-pools data the agent already
fetches), or a wallet that CoinGecko's own top-holders payload labels as a
pool / LP (or staking) wallet, cited as CoinGecko-labelled. Wallet types are
never guessed. When neither method identifies anything, only the raw figure
is shown, with a note that it includes any LP / staking wallets and that
adjusted concentration cannot be established from the available data. Every
risk line that cites holder concentration names the figure it is based on
(raw top-10, or top-10 excluding identified LP / pool wallets) and keeps the
hedge that top wallets may include LP or exchange wallets. Note: on Solana,
pool reserves usually sit in token accounts owned by the pool program, so an
exact pool-address match is often not possible — in that case the raw
figure and the methodology note are what you will see. If the
function-calling loop is unavailable (no key, an API failure, or a 35 s
budget overrun), the agent falls back to a deterministic pipeline that
collects the same data — with the independent collectors running in
parallel — and the summary falls back further to a clearly labelled
rule-based text when Gemini cannot be reached. Transient Gemini errors
(HTTP 429 / 5xx, timeouts) first get one short retry and then the next
model in the list, inside the same request deadline, and the model that
answered is named in the step trace. Set `GEMINI_API_KEY` in
the environment to enable the AI agent.

## AI Summary

`POST /api/summary` powers the Summary tab. The server first computes a
stats pack — the top N outstanding feed coins (analysis depth selectable:
Top 10, 20, 50, 100, 150 or 200, or a custom number up to 200; a depth
above 50 rounds up to the next block of 50 and first grows the ranked
Scout feed to that size; round-robin over the biggest 24h
gainers/decliners, highest 24h volume, highest liquidity and highest
Scout score), or a custom selection (max 50 coins) sent as
`{selection, addresses?, pools?, ai, top_n?}` — including per-coin 24H and 7D
OHLCV trend direction and momentum (fetched for the first 10 coins; the
rest show "not loaded"), set-level aggregates and risk signals.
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

## Sentinel

The Sentinel tab monitors a watchlist of up to 20 tokens for changes in
public onchain data. **Monitoring runs only while the TailLens page is
open in your browser** — there is no server-side scheduler and no 24/7 or
background monitoring; closing the tab stops it.

How a check works:
1. `GET /api/sentinel/check?address=` takes one snapshot of the token:
   main pool (most liquid), current liquidity, price, top-10 holder share,
   holder count, mint / freeze authority (direct Solana RPC read), recent
   liquidity events and recent trades. Every section carries its endpoint
   and source; a section that fails is marked unavailable with the reason —
   never fabricated. SAMPLE snapshots are labelled `SAMPLE`, and top
   holders and authorities are not queried in SAMPLE mode.
2. The first check records the token's **baseline**. Each later check is
   sent with the baseline and the last check to `POST /api/sentinel/diff`,
   one pure Python function that decides which rules fired and their
   severity. A rule whose data is unavailable is listed under `skipped`
   with the reason — never guessed.
3. When an event fires, `POST /api/sentinel/explain` writes a 2–4 sentence
   briefing. Gemini only phrases the events it is given: the draft is
   rejected if it quotes a figure not in the alert evidence, uses advice
   or prediction language, uses accusatory wording, or states a cause as
   fact, and is then replaced by a labelled rule-based list of the fired
   events. Without `GEMINI_API_KEY` the rule-based text is used directly.
4. **AI investigation.** Warning and critical alerts then trigger
   `POST /api/sentinel/investigate`, which reuses the Research Agent's tools
   to fetch **fresh** data for the token — token overview and pools, main-pool
   OHLCV, related pool activity, top holders (with the holder methodology
   above) and the direct Solana RPC authority read, chosen per rule — runs the
   Python risk engine, and attaches a report with five sections: **What
   changed** (the Sentinel event and its figures), **What the data shows**
   (every figure listed with the endpoint it came from, or labelled SAMPLE),
   **Possible explanations** (always hedged — correlation is not causation),
   **Unknowns** and the **observation timestamp**. Gemini may only phrase the
   report from the tool payloads; a draft is rejected if it quotes a figure
   not in those payloads, gives advice or a prediction, uses accusatory
   wording ("rug", "scam", "manipulation", …), states a cause as fact, or
   (in SAMPLE mode) fails to say the figures are SAMPLE data — and a clearly
   labelled rule-based investigation built from the same evidence is shown
   instead. Cost is bounded: at most one automatic investigation per alert,
   a 30-minute cooldown for the same token + rule (enforced in the browser
   and on the server), info-level alerts (sell pressure) only on request via
   an **Investigate** button, a fixed rule-driven tool set with a 45 s budget,
   and the shared AI rate limit. Every alert card can re-run its
   investigation. A failed or rate-limited investigation leaves the alert
   itself untouched, with a short note and the retry button. The Discord
   webhook message is unchanged (it does not include the investigation).

The six rule categories (thresholds from `GET /api/sentinel/rules`):

| Rule | Fires when | Compares | Severity |
|------|-----------|----------|----------|
| Liquidity drop | main-pool liquidity down ≥ 20% since the last check, or one remove-liquidity event ≥ 15% of current pool liquidity (only events with a valid timestamp strictly after the last check count; undated events are excluded and reported under `skipped`) | last check | warning; critical at ≥ 40% drop |
| Price move | price up or down ≥ 25% | last check | warning |
| Holder concentration up | top-10 holder share up ≥ 5 percentage points | baseline (fires once when crossed) | warning |
| Holder count down | holder count down ≥ 10% | baseline (fires once when crossed) | warning |
| Mint/freeze authority changed | mint or freeze authority differs from the last check, including a return to the baseline value (baseline kept as context; compared with the baseline when the last check is unavailable) | last check | critical |
| Recent trades skew to sells | sells ≥ 70% of the USD volume of the last 20 trades (needs at least 5 trades; describes trade flow only) | now (fires once when crossed) | info |

Delivery and storage:
- **Auto-check** every 5, 15 or 30 minutes while the page is open (or
  "Check all now"). Tokens are checked one at a time, cycles never
  overlap, and the next cycle starts one full interval after the previous
  one finished.
- **Browser notifications** (after you grant permission) for warning and
  critical alerts.
- **Optional Discord webhook** that you provide: warning and critical
  alerts are posted from your browser to that webhook only. Leave it empty
  to disable.
- The watchlist (with each token's baseline and last snapshot), the alert
  history (last 50 alerts, each with its investigation report, bounded in
  size) and these settings are stored **locally in your browser**
  (localStorage); "Clear stored data" removes them too. The localStorage
  keys keep their original `poolscout_*` names, so data stored before the
  rename keeps working; the one new key (investigation cooldowns) is
  `taillens_sentinel_invest_cooldown`.

Alerts describe observed changes in public onchain data. They are not
accusations and not investment advice.

## Limitations

- Scores are a single-point-in-time snapshot of public market data.
- Holder concentration and mint/freeze authority are shown when CoinGecko
  reports them for a token, and listed as Unknowns when it does not. The
  top-10 holder figure includes any LP, staking or exchange wallets unless
  they can be identified deterministically (see "Holder concentration —
  methodology").
- Sentinel investigations explain an alert with possible, hedged
  explanations from public data; they cannot establish who caused a change
  or why.
- Sentinel monitors only while the page is open; it can miss changes that
  happen and revert between two checks.
- TailLens does not audit contract code and does not execute trades.
  Nothing here is investment advice.

Score is clamped to 0–100. Verdicts:
- **70+** → "Lower risk signals"
- **40–69** → "Mixed risk signals"
- **below 40** → "Higher risk signals"

## API endpoints

- `GET /` — the single-page app (Scout / Diligence / Trends / Share / Summary / Sentinel tabs + token detail view)
- `POST /api/summary` — `{selection, addresses?, pools?, ai, top_n?}` → stats pack for the top N outstanding feed coins (depth up to 200) or custom picks (up to 50) and, when `ai` is true, a Standouts / Trends / Watch-outs / Drivers summary (`summary_mode`: `gemini` or `rule-based`)
- `GET /api/token/{token_address}` — a scored Scout-style pool entry for any token address (powers homepage Import)
- `GET /api/solana/{token_address}` — direct Solana RPC mint-account read (mint / freeze authority, supply, token program), independent of CoinGecko
- `POST /api/share/explain` — `{metric, coins}` → Gemini investigation summary for the Share comparison (rule-based fallback)
- `GET /api/scout?limit=` — `{mode: "live"|"sample", pools: [...], feed_target, exhausted}`; `limit` grows the feed in blocks of 50 (50 / 100 / 150 / 200, default 50; values between blocks round up, above 200 clamp to 200)
- `POST /api/trends/explain` — `{addresses, metric, range}` → Gemini investigation summary of the selected Trends pools (rule-based fallback)
- `POST /api/agent` — `{token_address}` → research-agent report (tool steps, risk / positive / unknown signals, data confidence, holder-concentration methodology, explanation)
- `GET /api/diligence/{token_address}` — `{mode, token_address, memo}` where
every memo field is `{value, source}`, or a clear error JSON if the token
can't be resolved
- `GET /api/sentinel/rules` — the six Sentinel rules with their named thresholds, the auto-check intervals (5 / 15 / 30 min), the watchlist and alert-history limits
- `GET /api/sentinel/check?address=` — one Sentinel snapshot of a token (every section with endpoint + source, or unavailable with the reason; never a 500)
- `POST /api/sentinel/diff` — `{baseline, last, current}` → the fired events, the skipped rules with reasons, and the top severity (pure rule function)
- `POST /api/sentinel/explain` — `{token, mode, events}` → the alert briefing (`summary_mode`: `gemini` or `rule-based`), severity from the rules
- `POST /api/sentinel/investigate` — `{token, mode, events, trigger: "auto"|"manual", alert_checked_at?}` → `{status: "ok", investigation}` with the five-section report (`sections`), the sourced `evidence`, `holder_concentration`, tool `steps` and `summary_mode` (`gemini` or `rule-based`); `{status: "skipped", reason: "cooldown"}` for a repeat automatic run; 400 for an automatic run on an info-only alert; 429 when the AI rate limit is reached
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
app/main.py        FastAPI app, routes, Sentinel rules, and the embedded frontend
app/coingecko.py   CoinGecko API client, endpoint config, sample data, fallback logic
app/solana.py      Direct Solana RPC mint-account read (mint / freeze authority, supply)
app/scoring.py     Transparent risk scoring rules
api/index.py       Vercel serverless entry point
tests/             Offline test suite (stdlib unittest, also collected by pytest)
requirements.txt
Dockerfile
vercel.json
.env.example
README.md
HACKATHON_CHANGELOG.md
.gitignore
```

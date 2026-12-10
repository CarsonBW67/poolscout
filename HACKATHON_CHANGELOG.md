# Hackathon Changelog

TailLens (formerly PoolScout) was built from scratch for the Superteam Earn **"Long Tail: AI
Agents with CoinGecko Data"** hackathon. Project build started **5 Dec 2026**, during the hackathon (which runs from 1 Dec 2026).
This log records what was added, and when, so the development history is easy
to verify against the git history of this repository.

## 2026-12-05 — Project created

- Initial build: **Scout** (Solana new + trending pools from the CoinGecko
  onchain API, scored by a transparent rule engine in `app/scoring.py`) and
  **Diligence** (per-token memo where every figure is shown next to the exact
  CoinGecko endpoint it came from).
- Live / SAMPLE data modes: when no live data is available the app falls back
  to clearly labelled built-in SAMPLE data, never presented as real.
- Deployed to Vercel (FastAPI on serverless); public GitHub repository.
- CoinGecko Analyst API access granted for the hackathon and wired in.

## 2026-12-06 — Trends, redesign, demo

- Diligence verified end-to-end against live CoinGecko data.
- Full frontend redesign (dark theme, verdict filters, sortable columns,
  skeleton loading, mobile card layout).
- **Trends** tab: compare up to 8 pools by price or volume over 1H / 24H /
  7D / 30D using CoinGecko OHLCV. Liquidity has no OHLCV history, so it is
  shown as a current-value strip and never presented as a trend.
- Chart gridlines and end-of-line value labels.
- README screenshots; 3-minute demo video recorded and published on YouTube
  (link in README).

## 2026-12-07 — Light redesign, token detail, research agent

- Light **Liquid Glass** redesign (frosted-glass panels, animated ambient
  background, interactive data throughout).
- **Token detail view**: stat cards, price chart with range switching, all
  pools for the token, and the Scout risk card — opened by clicking any pool
  row in Scout.
- **Score breakdown**: every score is decomposed into five categories
  (liquidity, age, volume, activity, data), shown as chips in Scout and bars
  in the detail view. A **scoring-criteria selector** lets users exclude a
  category and watch scores, verdicts and reasons recompute — the default is
  all categories on, i.e. the original criteria.
- **Neutral verdicts** ("Lower / Mixed / Higher risk signals") and softened
  risk wording: signals are described as observations with limits (e.g. a
  high volume/liquidity ratio "cannot establish wash trading" on its own).
- **Agent notes** (Observation / Interpretation / Limits) on the risk card,
  and a last-updated timestamp on the Scout data status.
- **AI Research Agent** (`POST /api/agent`): orchestrates CoinGecko tools
  (token info + data + pools, top holders, pool OHLCV), runs the risk
  engine, and presents Risk signals / Positive signals / Unknowns plus a
  separate **Data Confidence** rating. The explanation layer is written by
  Google Gemini (free tier) from the computed facts only — it is instructed
  never to invent numbers — and falls back to a clearly labelled rule-based
  summary when no Gemini key is configured.
- Holder concentration and mint/freeze authority are surfaced when
  CoinGecko reports them, and listed under **Unknowns** when it does not.
- The token detail header gained **Diligence** and **+ Trends** actions
  next to the token name, acting on the selected token (its main pool for
  Trends); a pool added from a token page stays selected in Trends.
- Trends gained a **Run AI investigation** button beside Compare (Gemini
  comparison summary of the selected pools), and the Compare, Trends
  investigation and detail-page investigation buttons share one
  high-saturation red frosted-glass material.
- Homepage discovery: keyword search, a unified filter + sort zone
  (All / Imported / Liked), heart likes, and **Import** — any Solana token
  address becomes a scored Scout row (`GET /api/token/{address}`), marked
  with a violet glass "Imported" badge; imports and likes persist in
  localStorage. Trends' coin picker gained the same Imported / Liked
  filters and price / score sorting.
- New **Share** tab (Market Share & Compare): share pie with a toggleable
  dashed market-average overlay, a multiples bar chart (smallest selected
  coin = 100%, hover for exact figures), a frosted-glass share / price
  metric switch, and a Gemini investigation summary
  (`POST /api/share/explain`).
- Polish pass: fixed tall `.reveal` sections (including the Scout table)
  staying invisible under the scroll-reveal threshold; the Import bar is
  now permanent; Share descriptions use the grey glass note style; the
  metric switch slides with an animated thumb; the market-average toggle
  moved into the pie card; average markers are now thick black dashed
  lines drawn over the charts (equal-share boundaries on the pie, a single
  "avg · Nx" tag under the last bar); both chart cards gained the glass
  sheen sweep and hover data tooltips.
- Research Agent upgraded to a Gemini function-calling loop: the model
  now plans each investigation itself - choosing and ordering five
  tools (get_token_overview, get_top_holders, get_mint_authorities,
  get_pool_ohlcv, calculate_risk_signals), batching independent calls
  in one turn, and writing the summary from the tool results it
  gathered. Python still computes every number; the step trace shows
  the model's actual choices. A 35-second loop budget inside a
  52-second global request deadline (the Vercel limit is 60s) and any
  loop failure fall back to the deterministic pipeline, which now also runs its
  independent collectors (top holders, Solana RPC mint read, OHLCV)
  in parallel via asyncio.gather, as does the three-way CoinGecko
  fetch inside the diligence lookup. The report carries an
  agent_mode field (function-calling / pipeline) shown in the UI.
- Reliability fixes from an external code audit: Data Confidence now
  requires BOTH buy and sell counts before the field counts as present
  (it previously checked buys only, so a pool missing sell data could
  still show High 5/5); the Diligence liquidity field now attributes
  its source to the pools endpoint when the value falls back to the
  best pool's reserve instead of always citing the token-data
  endpoint; /api/solana returns 404 only for a genuinely missing
  account, 400 for a non-mint account and 502 for upstream RPC
  failures; the Gemini model chain tries the model that works with
  current keys first, so a successful call no longer pays for two
  failed attempts; holder count alone is no longer listed as a
  positive signal (it is data availability, already reflected in Data
  Confidence); Share labels now say "liquidity share among selected
  pools" / "unit price comparison" instead of the broader "market
  share"; a Python SyntaxWarning from a JS regex escape in the
  embedded page is fixed.
- README screenshots refreshed to the current light Liquid Glass UI
  (the old set still showed the retired dark theme) and extended from
  three to six: Scout, token detail, Diligence memo, Research Agent
  report, Trends and Share - all captured with live CoinGecko data.
- Trends sort arrows now sit in their own span with a small gap after
  the header text and fade in gradually only while the mouse hovers the
  header row, instead of sitting permanently next to the label.
- Trends data sorting: the comparison table's data headers (Start, End,
  % Change, High, Low) are clickable and sort the compared pools in
  place - the active header shows ∨ (descending, the default) or ∧
  (ascending), and clicking it again flips direction; the chart legend,
  chart draw order and table all follow without refetching.
- Direct Solana RPC mint check (`app/solana.py`): `getAccountInfo` on the
  mint account, SPL Token / Token-2022 layout parsed on-chain - mint /
  freeze authority and supply verified without CoinGecko. Exposed as
  `GET /api/solana/{address}` and as a research-agent step whose signals
  prefer the RPC result. Docs aligned: `.env.example` and the README
  Configuration table now include `GEMINI_API_KEY` and `SOLANA_RPC_URL`,
  the Solana positioning is stated up top, curl examples were added, and
  the build-start date now reads 5 Dec 2026 everywhere (matching git).
- Share graphics pass: the chart graphics themselves are glass now (a
  radial glass highlight over the pie, glass-gradient bar fills) with
  hover light-and-shadow instead of a card sheen sweep; the
  market-average button uses the AI-investigation red glass material when
  on and colourless glass when off; the metric switch thumb is positioned
  from measured element rects (pixel-exact) and re-measured on resize and
  font load.

- Second audit round (same day): tool calls inside one model turn now
  run in enforced dependency stages - overview first, data collection
  (holders / Solana RPC / OHLCV) in parallel, risk calculation last -
  so the backend, not the model's good behaviour, guarantees ordering.
  Holder concentration is now a three-tier signal (>=50% risk, 25-50%
  "concentration observed - context required", <25% lower concentration)
  and both Gemini prompts must repeat Python's signal classifications
  faithfully instead of re-framing a positive as a risk. CoinGecko
  errors carry their HTTP status: 429 returns 429 and 5xx/network
  failures return 502 on the diligence/import routes instead of being
  misreported as "token not found" (only a genuine 404 falls back to
  SAMPLE). The public AI endpoints gained a per-IP rate limit
  (12 requests / 5 minutes per instance) and successful agent reports
  are cached per token for 120 seconds. All user-facing rendering of
  external token data (names, descriptions, sources) is now escaped,
  and a stdlib unittest suite (tests/test_core.py, 11 tests) covers
  scoring, signal rules, error classification and model config.

## 2026-12-08 — AI Summary tab + UX optimization round

- New **Summary** tab and `POST /api/summary`: server-computed stats pack
  over the 10 most outstanding feed coins (round-robin over biggest 24h
  gainers/decliners, highest 24h volume, highest liquidity, highest Scout
  score; each pick labelled with why), or a custom selection reusing the
  Trends/Share picker with All / Imported / Liked filters. Gemini writes
  Standouts / Trends / Watch-outs from the pack's figures only; drafts are
  verified (structure, figure grounding, no advice language) and replaced
  by a labelled rule-based summary on any failure. 6 new offline tests
  (17 total, all passing).
- Mobile layout tightened (smaller page padding, denser cards, 3-column
  hero stats); the tab bar is now a sticky frosted bar whose five tabs fit
  fully at 360px — the Share tab is no longer clipped.
- Header recomposed: the three stat cards and the CoinGecko source line
  now sit in one frosted panel on the right instead of a lone pill in an
  empty row.
- Buttons share one click feedback: a 2px blue (#2563eb) rectangular
  outline on press / keyboard focus; sticky hover lift/glow removed on
  touch devices.
- Fixed a stray `</div>` after the Trends section that pushed Share and
  the token detail view outside the centred page column.
- Design and specification for this round by AWS Quick; implementation
  integrated and verified locally (unit tests + real-browser checks at
  1280px and 360/390/430px) before deployment.

## 2026-12-08 — v3: glass UI, unified Filters panel, 50-pool feed, price-move Drivers

- **Glass + cursor light:** panels, tables, cards, dialogs and the
  right-edge buttons share one frosted-glass style set; a subtle light
  highlight follows the mouse (transform/opacity only, off on touch,
  coarse pointers and reduced-motion).
- **One Filters panel on every coin list** (Scout, Trends, Share,
  Summary), modelled on CoinGecko's own Filters panel: Quick Filters
  chips (On the Move, Blue Chips, Growing Projects, Active Small Caps,
  Recent Breakouts — all computed from real pool fields), then Market
  Cap, 24h Volume, Price Changes (1h/6h/24h), Liquidity, FDV and Market
  Cap / FDV bands, each with Custom min/max, plus the risk-verdict
  section and Sort by. The old per-page verdict chips and sort dropdowns
  are gone; All / Imported / Liked stays as a simple per-page switch,
  and active filters show as removable chips. The pool normaliser now
  carries `market_cap_usd`, `fdv_usd`, 1h/6h price changes and 1h/6h
  volume (market cap is null for unverified tokens — those are banded
  by FDV, and the panel says so).
- **Import bar pinned to the top of the site** (sticky dock above the
  tabs), so every page can import; feedback shows in the bar, as a
  toast and in the page status line.
- **50-pool feed + pagination:** the Scout feed merges new_pools and
  trending_pools pages in parallel, interleaved and de-duplicated, up
  to 50 pools, cached 60s and shared by Scout, Summary and
  Trends-explain. Scout and Summary are paginated with a per-page
  setting (10/25/50/100 presets or custom, remembered).
- **Timestamps:** every AI output (Research Agent, Trends, Share,
  Summary) carries `generated_at` to the second and shows "Generated
  HH:MM:SS" in the viewer's local time; cached results keep their
  original time.
- **Share page:** new comparison charts for 24h volume, price change,
  market cap, FDV, liquidity and Scout score alongside the pie and
  multiples; a Charts picker chooses which are shown (default: pie +
  multiples, remembered); one tooltip follows the mouse on every chart
  (name, colour, value); chart cards show only title + statistics.
- **Right-edge function buttons:** frosted-glass squares stacked from
  the bottom-right (name on hover). "Clear stored data" wipes imports,
  likes, saved AI results and settings only after a centred
  confirmation that lists exactly what will be removed. "AI results"
  opens the overview panel.
- **AI results store + panel:** every AI output is saved locally
  (newest first, up to 100) with page, coins, timestamp and a Markdown
  copy; the panel slides in over the right half of the screen while a
  frosted overlay fades over the left; results can be ticked (or
  Select all) and downloaded as one `.md` file. Existing localStorage
  keys for imports and likes are unchanged.
- **Summary fixes:** the Top outstanding / My picks toggle no longer
  makes the page jump (table stays mounted, fixed-height mode panel,
  fixed column widths, late responses ignored, stable scrollbar
  gutter; a stale brief is dimmed and marked instead of hidden). Top N
  is selectable — 10 / 20 / 50 or custom (server caps at 50, rejects
  non-integers); OHLCV trends load for the first 10 coins only, the
  rest show "not loaded" rather than "no history". Summary coins get
  the homepage-style All / Imported / Liked + Filters treatment and a
  Like heart in the coin cell, sharing the Scout likes store.
- **Summary AI explains price moves (Drivers):** for coins that moved
  ≥ 5% in 24h (up to 3 per brief), the agent investigates with three
  CoinGecko evidence tools — Coin Insights (`/insights`), category
  movements (token `gt_category_ids` against `/onchain/categories`),
  and new-pool activity around the token — choosing coins and tools
  itself via function calling, with a deterministic pipeline as
  fallback. The Drivers paragraph must hedge every causal claim
  ("likely", "consistent with", …) or it is replaced by labelled
  rule-based inferences. Also: stricter percentage grounding (a %
  figure now needs % evidence — "980 buys" no longer grounds a
  percentage) and the same grounding/advice verification now covers
  the Trends and Share AI text.
- 14 new offline tests in `tests/test_v3.py` (31 total, all passing).
- Design and specification for this round by AWS Quick; implementation
  integrated and verified locally (unit tests, JS syntax check,
  SAMPLE-mode server smoke test) before deployment.
- The blue button press outline added in the v2 round was removed the
  same evening at the user's direction: press feedback is now a
  neutral inset shadow, and the keyboard focus ring is grey.

## 2026-12-08 — v3.1 polish: Filters chip material, detail-pool sorting

- **Filters panel chips unified to the site glass material:** every
  option chip in the Filters panel (Quick Filters, band chips, Custom,
  sort options) now uses the same frosted-glass recipe as the site's
  other glass controls (glass gradient, blur 12px + saturate, glass
  border, top highlight, soft shadow); the selected state keeps its
  lime tint in the same material, and press feedback is the neutral
  inset shadow (no outline, no blue). Chip size and typography are
  unchanged.
- **"Pools for this token" is sortable** on the token detail view with
  the same interaction as the Scout table: clickable headers
  (Liquidity, 24h Volume, Price, 24h %, Age), first click descending,
  second click flips, gold direction triangle and `aria-sort`; a new
  24h % column was added so price-change sorting has something to
  sort (the field was already in the pool data). Sorting is
  client-side over the pools already loaded (no refetch, no new
  localStorage key), missing values sort last, the default order is
  the API ranking, and the chosen order survives the chart-range
  buttons and resets when a different token is opened.
- Specification by AWS Quick; integrated and verified locally
  (31/31 tests, headless-browser checks of the chip material and the
  sort behaviour in both directions) before deployment.

## 2026-12-08 — v3.2: Filters panel buttons turn red

- At the user's direction, every button inside the Filters panel is
  now red frosted glass: the option chips (light red glass, dark-red
  text; the selected state is a stronger red in the same material),
  Reset (light red glass, scoped so the shared ghost-button style used
  by other modals is untouched), Apply Filter (red gradient, white
  text) and the panel's close button. The glass recipe (blur, border,
  highlight) from v3.1 is unchanged — only the colour changed.
  Verified locally (31/31 tests; computed styles checked headlessly)
  before deployment.

## 2026-12-09 — Audit fix rounds and final demo

- External (GPT) audit fix round: Research Agent gained a hard
  global deadline (52s shared across the function-calling attempt
  and the deterministic fallback, inside Vercel's 60s limit) with a
  clearly labelled partial report on timeout; Trends Insights
  observations are HTML-escaped; the top-holders step gained an
  honest "fallback" status when the overview holder distribution is
  substituted; liquidity figures are labelled "Main Pool Liquidity"
  vs "Total Token Liquidity (All Pools)". README corrected (build
  window 1–15 Dec, Trends listed, Solana RPC credited as a data
  source, Summary-with-Drivers screenshot). 37 tests passing.
- AWS Quick code review of the full codebase, then a full fix round
  (FIX-1..14, all applied and verified): the headline find was that
  the top-holders response parser did not match CoinGecko's
  documented format, so the endpoint had never succeeded on a live
  token — fixed and verified live (BONK: get_top_holders ok). Also:
  upstream CoinGecko errors are no longer reported as "Token not
  found" by the agent; /api/summary and /api/trends/explain gained
  deadline budgets and no longer mislabel upstream failures as
  SAMPLE data; address validation at every entry point; agent AI
  text now passes the same grounding verification as the other AI
  surfaces; OHLCV requests include empty intervals so labelled
  ranges are exact; rate limiting keys on the real client IP;
  Solana RPC URL is redacted to host-only in API responses. 33 new
  tests added — 70 passing in total.
- Demo v9 recorded: one-take screen recording (1080p, 60 fps,
  2:57) covering all five tabs with a live Gemini-written Summary
  and Drivers investigation on camera.

## 2026-12-10 — Sentinel tab, 200-pool feed, Summary depth 200, review fixes

- New **Sentinel** tab (sixth view): a watchlist monitor for up to 20
  tokens that runs **only while the page is open** — no server-side
  scheduler, no 24/7 or background monitoring. Each check
  (`GET /api/sentinel/check`) snapshots the main-pool liquidity, price,
  top-10 holder share, holder count, mint / freeze authority (direct
  Solana RPC read), recent liquidity events and recent trades, every
  section with its endpoint and source or marked unavailable with the
  reason. One pure Python function (`POST /api/sentinel/diff`) compares
  the baseline, the last check and the current check across six rule
  categories — liquidity drop / large removal, price move, top-10
  concentration, holder count, mint/freeze authority change, sell-heavy
  recent trades — and decides severity; rules with missing data are
  skipped with a reason, never guessed. Gemini only writes the alert
  briefing (`POST /api/sentinel/explain`), checked for grounding, advice,
  accusatory wording and unhedged causes, with a labelled rule-based
  fallback. Thresholds are exposed by `GET /api/sentinel/rules`.
  Auto-check every 5 / 15 / 30 minutes, browser notifications and an
  optional user-provided Discord webhook for warning and critical
  alerts; watchlist, alert history (last 50) and settings are stored
  locally in the browser. Five new CoinGecko onchain endpoints
  (pool liquidity events, token trades, holders chart, simple token
  price, pool state) bring the total to 14. Tests:
  `tests/test_sentinel.py` (34).
- **Scout feed grows to 200 pools:** paging past the last loaded page
  loads the next block of 50 (`GET /api/scout?limit=`, blocks of
  50 / 100 / 150 / 200); the first 50 pools are unchanged. Tests:
  `tests/test_feed_growth.py` (18).
- **Summary analysis depth up to 200:** Top 10 / 20 / 50 / 100 / 150 /
  200 presets plus a custom count; a depth above 50 rounds up to the
  next block of 50 and ranks over the grown feed, while "My picks" stays
  capped at 50. Tests: `tests/test_summary_depth.py` (21).
- Fixes from an external code review of Sentinel:
  - **P1 — undated remove-liquidity events:** a remove event now counts
    toward the large-removal check only when it has a valid timestamp
    strictly newer than the last check. Events with a missing or invalid
    timestamp (or a last check without a valid timestamp) are excluded
    and reported under `skipped`, so they can no longer re-trigger the
    alert on every check; the %-drop part of the rule still evaluates.
    Naive timestamps are read as UTC instead of failing the comparison.
  - **P1 — authority change back to the baseline value:** mint / freeze
    authority change detection now compares the last check with the
    current one, so A → B and B → A both fire (CRITICAL) while A → A and
    B → B stay silent; the baseline value stays in the message and
    evidence as context. With no usable last check (unavailable, or a
    different data mode) the rule compares against the baseline as
    before, and the first change after the baseline keeps its original
    wording. The rule's published description was updated to match.
  - **P2 — auto-check timer:** the fixed-rate interval timer was replaced
    by a self-rescheduling `setTimeout` armed after each check cycle
    finishes, so the gap between cycles is the selected interval and the
    displayed next-check time is the real one. The in-flight guard still
    prevents overlapping cycles, and stopping auto-check or changing the
    interval cancels the pending timeout without leaving orphaned timers.
- 24 new offline tests in `tests/test_sentinel_fixes.py` (177 total).
- README and changelog brought up to date with the six-view product
  (Sentinel section and endpoints, 14 CoinGecko endpoints, feed and
  Summary depth to 200, test count). The demo video predates Sentinel
  and is described as such; screenshots are unchanged.
- Fix round and documentation by AWS Quick.
- **Renamed from PoolScout to TailLens** (the old name collides with many
  same-named hackathon repositories). Positioning: other tools discover
  tokens, score risks or monitor changes; TailLens connects all three into
  one evidence-grounded research lifecycle — Discover, Investigate,
  Monitor. User-visible branding changed throughout (page title, wordmark,
  tagline, footer, rule-based texts, Sentinel notifications, the Discord
  webhook message prefix and username, the AI-results export). Naming
  only: no functionality changed by the rename. API routes and function
  names are unchanged, and the existing `poolscout_*` localStorage keys
  were deliberately kept, so data stored in a browser before the rename
  keeps working. Live demo URL, demo video and screenshots are unchanged
  and still show the old name.
- **Sentinel alerts trigger an AI investigation** (`POST
  /api/sentinel/investigate`): warning and critical alerts are
  investigated automatically by the Research Agent's tools (token
  overview + pools, main-pool OHLCV, related pool activity, top holders,
  direct Solana RPC authority read, Python risk engine — chosen per rule),
  and the alert card gains a five-section report: What changed, What the
  data shows (each figure with its endpoint, or SAMPLE), Possible
  explanations (hedged), Unknowns, observation timestamp. Gemini only
  phrases the report and its draft is rejected for ungrounded figures,
  advice / prediction, accusatory wording, unhedged causes or an
  unlabelled SAMPLE report, falling back to a labelled rule-based
  investigation from the same evidence. Cost bounds: at most one automatic
  investigation per alert, a 30-minute token + rule cooldown (browser and
  server), info alerts on request only (Investigate button), every card
  can re-run, shared AI rate limit, 45 s budget. A failed or rate-limited
  investigation leaves the alert intact with a note and a retry button.
  Reports are stored with the alert (50-alert cap kept, report size
  bounded). Discord delivery unchanged; still page-open monitoring only.
- **Holder concentration methodology** (Research Agent / Diligence): the
  raw top-10 figure, the identified LP / pool wallet share (exact match
  against the token's known pool addresses, or CoinGecko's own wallet
  label), the known staked share and the unclassified remainder are shown
  as separate labelled figures. With nothing identified, only the raw
  figure is shown with a methodology note — no unsupported "adjusted"
  number. Holder-concentration risk wording now names the figure it is
  based on (raw vs identified-LP-excluded). The top-holders parser now
  keeps CoinGecko's `label` field.
- 41 new offline tests: `tests/test_sentinel_investigate.py` (21),
  `tests/test_holder_methodology.py` (14), `tests/test_taillens_rebrand.py`
  (6) — 218 total.
- Rename, Sentinel investigation and holder methodology by AWS Quick.
- **Gemini retry + fallback-model resilience** (by AWS Quick): all Gemini
  calls share one path — HTTP 429 / 5xx and timeouts get one jittered
  same-model retry, then the next model, inside each endpoint's existing
  deadline; 400 / 401 / 403 fail fast to the labelled rule-based fallback;
  the answering model is named; grounding checks, rate limits and cooldowns
  unchanged. 29 new offline tests in `tests/test_gemini_resilience.py`
  (249 total).

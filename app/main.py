"""
PoolScout — Solana new-pool risk scout + token due-diligence agent powered by
the CoinGecko API (onchain data, network "solana").
Built for the Superteam Earn "Long Tail: AI Agents with CoinGecko Data"
hackathon, starting 1 Dec 2026.
The frontend is a single vanilla HTML/CSS/JS page embedded in this file and
served directly by FastAPI — no build step, no separate static files.
"""
from __future__ import annotations
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from app.coingecko import (
    CoinGeckoError,
    fetch_pools_live,
    fetch_token_diligence_live,
    get_sample_pools,
    get_sample_token,
    list_sample_token_addresses,
)
from app.scoring import score_pool

app = FastAPI(title="PoolScout")

# ---------------------------------------------------------------------------
# Frontend — single-page app, dark UI, two tabs (Scout / Diligence).
# ---------------------------------------------------------------------------
INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PoolScout — Solana Risk Scout</title>
<style>
:root {
--bg: #0b0f14;
--panel: #121820;
--panel-2: #182230;
--border: #243040;
--text: #e6edf3;
--muted: #8b98a5;
--accent: #4ad9a8;
--warn: #f0b429;
--danger: #ff5c5c;
--worth: #4ad9a8;
--spec: #f0b429;
--avoid: #ff5c5c;
}
* { box-sizing: border-box; }
body {
margin: 0;
font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
background: var(--bg);
color: var(--text);
}
header {
display: flex;
align-items: center;
justify-content: space-between;
padding: 20px 28px;
border-bottom: 1px solid var(--border);
}
header h1 { margin: 0; font-size: 22px; }
header h1 span { color: var(--accent); }
.attribution { font-size: 12px; color: var(--muted); }
#sample-banner {
display: none;
background: #3a2a0d;
color: var(--warn);
border-bottom: 1px solid #5a4218;
padding: 10px 28px;
font-size: 13px;
font-weight: 600;
text-align: center;
}
nav.tabs {
display: flex;
gap: 8px;
padding: 16px 28px 0;
}
nav.tabs button {
background: var(--panel);
color: var(--text);
border: 1px solid var(--border);
border-bottom: none;
padding: 10px 18px;
border-radius: 8px 8px 0 0;
cursor: pointer;
font-size: 14px;
}
nav.tabs button.active {
background: var(--panel-2);
color: var(--accent);
font-weight: 600;
}
main {
padding: 24px 28px 60px;
}
.tab-content { display: none; }
.tab-content.active { display: block; }
.toolbar {
display: flex;
gap: 10px;
align-items: center;
margin-bottom: 16px;
flex-wrap: wrap;
}
button.primary {
background: var(--accent);
color: #04140f;
border: none;
padding: 10px 16px;
border-radius: 6px;
font-weight: 600;
cursor: pointer;
}
button.primary:hover { opacity: 0.9; }
input[type="text"] {
background: var(--panel);
border: 1px solid var(--border);
color: var(--text);
padding: 10px 12px;
border-radius: 6px;
width: 420px;
font-size: 14px;
}
.muted { color: var(--muted); font-size: 13px; }
table {
width: 100%;
border-collapse: collapse;
background: var(--panel);
border: 1px solid var(--border);
border-radius: 8px;
overflow: hidden;
}
th, td {
text-align: left;
padding: 10px 12px;
border-bottom: 1px solid var(--border);
font-size: 13px;
vertical-align: top;
}
th { color: var(--muted); font-weight: 600; text-transform: uppercase; font-size: 11px; }
tr:last-child td { border-bottom: none; }
.verdict {
display: inline-block;
padding: 3px 10px;
border-radius: 999px;
font-weight: 700;
font-size: 12px;
}
.verdict.worth { background: rgba(74,217,168,0.15); color: var(--worth); }
.verdict.speculative { background: rgba(240,180,41,0.15); color: var(--spec); }
.verdict.avoid { background: rgba(255,92,92,0.15); color: var(--avoid); }
.reasons { margin: 4px 0 0; padding-left: 16px; color: var(--muted); font-size: 12px; }
.score { font-size: 18px; font-weight: 700; }
.memo-grid {
display: grid;
grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
gap: 12px;
margin-top: 16px;
}
.memo-card {
background: var(--panel);
border: 1px solid var(--border);
border-radius: 8px;
padding: 14px;
}
.memo-card .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }
.memo-card .value { font-size: 18px; font-weight: 600; margin: 6px 0; overflow-wrap: anywhere; }
.memo-card .value.small { font-size: 13px; font-weight: 400; line-height: 1.5; }
.memo-card .source { color: var(--muted); font-size: 11px; overflow-wrap: anywhere; }
.memo-card.wide { grid-column: 1 / -1; }
#diligence-error { color: var(--danger); margin-top: 12px; }
footer {
padding: 20px 28px;
color: var(--muted);
font-size: 12px;
border-top: 1px solid var(--border);
}
</style>
</head>
<body>
<header>
<h1>Pool<span>Scout</span></h1>
<div class="attribution">Data: CoinGecko (onchain, network: solana)</div>
</header>
<div id="sample-banner">SAMPLE DATA — add a CoinGecko API key for live data</div>
<nav class="tabs">
<button id="tab-btn-scout" class="active" onclick="showTab('scout')">Scout</button>
<button id="tab-btn-diligence" onclick="showTab('diligence')">Diligence</button>
</nav>
<main>
<section id="tab-scout" class="tab-content active">
<div class="toolbar">
<button class="primary" onclick="loadScout()">Refresh daily brief</button>
<span class="muted" id="scout-status">Loading…</span>
</div>
<table>
<thead>
<tr>
<th>Pool</th>
<th>Score</th>
<th>Verdict</th>
<th>Liquidity</th>
<th>Age</th>
<th>24h Volume</th>
<th>24h Txns</th>
<th>Source</th>
</tr>
</thead>
<tbody id="scout-body"></tbody>
</table>
</section>
<section id="tab-diligence" class="tab-content">
<div class="toolbar">
<input type="text" id="token-address" placeholder="Paste a Solana token address…">
<button class="primary" onclick="loadDiligence()">Run due diligence</button>
</div>
<p class="muted">No live key handy? Try a sample token — known samples are labelled SAMPLE in the memo below.</p>
<div id="diligence-error"></div>
<div class="memo-grid" id="diligence-body"></div>
</section>
</main>
<footer>
PoolScout — built for the Superteam Earn "Long Tail: AI Agents with CoinGecko Data" hackathon.
Every figure above is sourced live from CoinGecko's onchain API, or clearly marked SAMPLE.
</footer>
<script>
function showTab(name) {
document.querySelectorAll('.tab-content').forEach(el => el.classList.remove('active'));
document.querySelectorAll('nav.tabs button').forEach(el => el.classList.remove('active'));
document.getElementById('tab-' + name).classList.add('active');
document.getElementById('tab-btn-' + name).classList.add('active');
}
function setSampleBanner(isSample) {
document.getElementById('sample-banner').style.display = isSample ? 'block' : 'none';
}
function fmtUsd(value) {
if (value === null || value === undefined || value === 'n/a') return 'n/a';
const num = Number(value);
if (Number.isNaN(num)) return 'n/a';
if (Math.abs(num) >= 1000) {
return '$' + num.toLocaleString(undefined, {maximumFractionDigits: 0});
}
return '$' + num.toLocaleString(undefined, {maximumFractionDigits: 6});
}
function fmtHours(value) {
if (value === null || value === undefined || value === 'n/a') return 'n/a';
const num = Number(value);
if (Number.isNaN(num)) return 'n/a';
if (num < 1) return Math.round(num * 60) + 'm';
if (num < 48) return num.toFixed(1) + 'h';
return (num / 24).toFixed(1) + 'd';
}
function fmtMemoValue(key, value) {
if (value === null || value === undefined) return 'n/a';
if (Array.isArray(value)) return value.join(', ');
if (typeof value === 'boolean' || typeof value === 'object') return String(value);
const num = Number(value);
if (Number.isNaN(num)) return String(value);
if (key === 'price_usd') return '$' + Number(num.toPrecision(4)).toString();
if (key.endsWith('_usd')) return fmtUsd(num);
if (key === 'gt_score') return num.toFixed(2);
if (key === 'pool_age_hours') return fmtHours(num);
if (!Number.isInteger(num)) return num.toLocaleString(undefined, {maximumFractionDigits: 2});
return num.toLocaleString();
}
function verdictClass(verdict) {
if (verdict === 'Worth a look') return 'worth';
if (verdict === 'Speculative') return 'speculative';
return 'avoid';
}
async function loadScout() {
const status = document.getElementById('scout-status');
const body = document.getElementById('scout-body');
status.textContent = 'Loading…';
body.innerHTML = '';
try {
const res = await fetch('/api/scout');
const data = await res.json();
setSampleBanner(data.mode === 'sample');
status.textContent = data.mode === 'live'
? 'Live from CoinGecko · ' + data.pools.length + ' pools'
: 'SAMPLE data · ' + data.pools.length + ' pools';
data.pools.forEach(pool => {
const tr = document.createElement('tr');
const txns = pool.txns_24h || {};
tr.innerHTML = `
<td><strong>${pool.name}</strong><br><span class="muted">${pool.address}</span></td>
<td class="score">${pool.score}</td>
<td><span class="verdict ${verdictClass(pool.verdict)}">${pool.verdict}</span>
<ul class="reasons">${pool.reasons.map(r => '<li>' + r + '</li>').join('')}</ul>
</td>
<td>${fmtUsd(pool.liquidity_usd)}</td>
<td>${fmtHours(pool.age_hours)}</td>
<td>${fmtUsd(pool.volume_24h_usd)}</td>
<td>${(txns.buys ?? 'n/a')} buys / ${(txns.sells ?? 'n/a')} sells</td>
<td class="muted">${pool.source}</td>
`;
body.appendChild(tr);
});
} catch (err) {
status.textContent = 'Failed to load scout data: ' + err;
}
}
async function loadDiligence() {
const address = document.getElementById('token-address').value.trim();
const errorEl = document.getElementById('diligence-error');
const body = document.getElementById('diligence-body');
errorEl.textContent = '';
body.innerHTML = '';
if (!address) {
errorEl.textContent = 'Paste a Solana token address first.';
return;
}
try {
const res = await fetch('/api/diligence/' + encodeURIComponent(address));
const data = await res.json();
setSampleBanner(data.mode === 'sample');
if (data.error) {
errorEl.textContent = data.error;
return;
}
Object.entries(data.memo).forEach(([key, field]) => {
const card = document.createElement('div');
card.className = 'memo-card';
const label = key.replace(/_/g, ' ');
const value = fmtMemoValue(key, field.value);
const isDesc = key === 'description';
if (isDesc) card.classList.add('wide');
card.innerHTML = `
<div class="label">${label}</div>
<div class="value${isDesc ? ' small' : ''}">${value}</div>
<div class="source">source: ${field.source}</div>
`;
body.appendChild(card);
});
} catch (err) {
errorEl.textContent = 'Failed to load diligence memo: ' + err;
}
}
loadScout();
</script>
</body>
</html>
"""


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}


@app.get("/api/scout")
async def api_scout() -> JSONResponse:
    try:
        raw_pools = await fetch_pools_live()
        mode = "live"
    except CoinGeckoError:
        raw_pools = get_sample_pools()
        mode = "sample"
    scored = [score_pool(pool) for pool in raw_pools]
    scored.sort(key=lambda p: p["score"], reverse=True)
    return JSONResponse({"mode": mode, "pools": scored})


@app.get("/api/diligence/{token_address}")
async def api_diligence(token_address: str) -> JSONResponse:
    try:
        memo = await fetch_token_diligence_live(token_address)
        return JSONResponse({"mode": "live", "token_address": token_address, "memo": memo})
    except CoinGeckoError:
        sample_memo = get_sample_token(token_address)
        if sample_memo is not None:
            return JSONResponse(
                {"mode": "sample", "token_address": token_address, "memo": sample_memo}
            )
        return JSONResponse(
            {
                "mode": "sample",
                "token_address": token_address,
                "error": (
                    "No live CoinGecko data available and this address is not one of the "
                    "built-in SAMPLE tokens. Add a CoinGecko API key for live lookups, or try "
                    f"a sample address: {', '.join(list_sample_token_addresses())}"
                ),
            },
            status_code=404,
        )


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return INDEX_HTML

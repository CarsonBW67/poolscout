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
import asyncio

from app.coingecko import (
    RANGE_PARAMS,
    CoinGeckoError,
    fetch_pool_ohlcv_live,
    fetch_pools_live,
    fetch_token_diligence_live,
    get_sample_ohlcv,
    get_sample_pools,
    get_sample_token,
    list_sample_token_addresses,
)
from app.scoring import score_pool

app = FastAPI(title="PoolScout")

# ---------------------------------------------------------------------------
# Frontend — single-page app, dark UI, three tabs (Scout / Diligence / Trends).
# ---------------------------------------------------------------------------
INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PoolScout — Solana Risk Scout</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
:root {
--bg: #111113;
--panel: #19191c;
--panel-2: #202024;
--border: #2d2d32;
--text: #ecebee;
--muted: #94939c;
--red: #e8463f;
--red-dim: rgba(232,70,63,0.14);
--gold: #e8b23d;
--gold-dim: rgba(232,178,61,0.14);
--worth: #4ad9a8;
--spec: #f0b429;
--avoid: #ff5c5c;
--shadow: 0 2px 10px rgba(0,0,0,0.45);
}
* { box-sizing: border-box; }
html, body { margin: 0; width: 100%; overflow-x: hidden; }
body {
font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
background: var(--bg);
color: var(--text);
}
.page { max-width: 1180px; margin: 0 auto; padding: 0 24px; }
a { color: var(--gold); }

/* ---------- hero ---------- */
.hero {
border-bottom: 1px solid var(--border);
background: radial-gradient(circle at 15% 0%, rgba(232,70,63,0.08), transparent 55%),
            radial-gradient(circle at 85% 10%, rgba(232,178,61,0.07), transparent 55%),
            var(--bg);
}
.hero-inner {
max-width: 1180px;
margin: 0 auto;
padding: 44px 24px 28px;
display: flex;
flex-wrap: wrap;
align-items: flex-end;
justify-content: space-between;
gap: 16px;
}
.hero-title-block { min-width: 0; }
.hero-title {
margin: 0;
font-family: 'Anton', 'Archivo Black', sans-serif;
font-size: clamp(44px, 9vw, 104px);
line-height: 0.88;
letter-spacing: -0.01em;
text-transform: uppercase;
color: var(--text);
position: relative;
display: inline-block;
}
.hero-word-wrap { position: relative; display: inline-block; }
.hero-word-wrap svg.scribble-circle {
position: absolute;
left: -6%;
top: -30%;
width: 56%;
height: 165%;
z-index: 0;
pointer-events: none;
}
.word-pool, .word-scout { position: relative; z-index: 1; }
.word-scout { color: var(--gold); }
svg.underline-stroke {
display: block;
width: 100%;
max-width: 420px;
height: 22px;
margin-top: -6px;
}
.hero-tagline {
margin: 10px 0 0;
color: var(--muted);
font-size: 15px;
max-width: 480px;
}
.attribution {
font-size: 12px;
color: var(--muted);
white-space: nowrap;
padding: 7px 12px;
border: 1px solid var(--border);
border-radius: 999px;
background: var(--panel);
}
/* ---------- sample banner ---------- */
#sample-banner {
display: none;
background: var(--gold-dim);
color: var(--gold);
border-bottom: 1px solid var(--border);
padding: 10px 24px;
font-size: 13px;
font-weight: 700;
text-align: center;
letter-spacing: 0.02em;
}

/* ---------- tabs ---------- */
nav.tabs {
display: flex;
gap: 8px;
padding: 20px 24px 0;
max-width: 1180px;
margin: 0 auto;
}
nav.tabs button {
background: var(--panel);
color: var(--muted);
border: 1px solid var(--border);
padding: 10px 20px;
border-radius: 999px;
cursor: pointer;
font-size: 14px;
font-weight: 600;
transition: all 0.15s ease;
}
nav.tabs button:hover { color: var(--text); }
nav.tabs button.active {
background: var(--red);
color: #1a0605;
border-color: var(--red);
}

main { padding: 24px 24px 72px; }
.tab-content { display: none; }
.tab-content.active { display: block; }

/* ---------- toolbar ---------- */
.toolbar {
display: flex;
gap: 12px;
align-items: center;
margin-bottom: 18px;
flex-wrap: wrap;
}
button.primary {
background: var(--red);
color: #220805;
border: none;
padding: 11px 18px;
border-radius: 8px;
font-weight: 700;
cursor: pointer;
box-shadow: var(--shadow);
transition: transform 0.15s ease, opacity 0.15s ease;
}
button.primary:hover { opacity: 0.92; transform: translateY(-1px); }
input[type="text"] {
background: var(--panel);
border: 1px solid var(--border);
color: var(--text);
padding: 11px 14px;
border-radius: 8px;
width: 420px;
max-width: 100%;
font-size: 14px;
}
input[type="text"]:focus { outline: 2px solid var(--gold); outline-offset: 1px; }
.muted { color: var(--muted); font-size: 13px; }

.filter-group { display: flex; gap: 6px; flex-wrap: wrap; margin-left: auto; }
.filter-group button {
background: var(--panel);
border: 1px solid var(--border);
color: var(--muted);
padding: 7px 14px;
border-radius: 999px;
font-size: 12px;
font-weight: 600;
cursor: pointer;
transition: all 0.15s ease;
}
.filter-group button:hover { color: var(--text); }
.filter-group button.active {
background: var(--gold-dim);
color: var(--gold);
border-color: var(--gold);
}

/* ---------- table ---------- */
.table-wrap {
background: var(--panel);
border: 1px solid var(--border);
border-radius: 12px;
box-shadow: var(--shadow);
overflow: hidden;
}
table { width: 100%; border-collapse: collapse; }
th, td {
text-align: left;
padding: 12px 14px;
border-bottom: 1px solid var(--border);
font-size: 13px;
vertical-align: top;
}
th {
color: var(--muted);
font-weight: 700;
text-transform: uppercase;
font-size: 11px;
letter-spacing: 0.04em;
background: var(--panel-2);
}
th.sortable { cursor: pointer; user-select: none; }
th.sortable:hover { color: var(--text); }
th .sort-icon { display: inline-block; width: 10px; color: var(--gold); font-size: 10px; }
tbody tr:hover td { background: rgba(255,255,255,0.02); }
tr:last-child td { border-bottom: none; }
.verdict {
display: inline-block;
padding: 3px 11px;
border-radius: 999px;
font-weight: 700;
font-size: 12px;
}
.verdict.worth { background: rgba(74,217,168,0.15); color: var(--worth); }
.verdict.speculative { background: rgba(240,180,41,0.15); color: var(--spec); }
.verdict.avoid { background: rgba(255,92,92,0.15); color: var(--avoid); }
.reasons { margin: 6px 0 0; padding-left: 16px; color: var(--muted); font-size: 12px; }
.score { font-size: 17px; font-weight: 800; font-family: 'Inter', sans-serif; }

.addr-row { display: flex; align-items: center; gap: 6px; margin-top: 2px; }
.addr-text {
color: var(--muted);
font-size: 12px;
overflow-wrap: anywhere;
word-break: break-all;
}
.copy-btn {
background: var(--panel-2);
border: 1px solid var(--border);
color: var(--muted);
border-radius: 6px;
padding: 2px 7px;
font-size: 11px;
cursor: pointer;
line-height: 1.6;
flex-shrink: 0;
transition: all 0.15s ease;
}
.copy-btn:hover { color: var(--gold); border-color: var(--gold); }
.copy-btn.copied { color: var(--worth); border-color: var(--worth); }
.copy-btn.inline { margin-left: 6px; vertical-align: middle; }

.empty-state, .error-row {
text-align: center;
color: var(--muted);
padding: 40px 20px !important;
font-size: 14px;
}
.empty-state .big-icon { font-size: 28px; display: block; margin-bottom: 10px; }

/* ---------- skeleton loading ---------- */
.skeleton-bar {
height: 13px;
border-radius: 4px;
background: linear-gradient(90deg, var(--panel-2) 25%, #2a2a30 37%, var(--panel-2) 63%);
background-size: 400% 100%;
animation: shimmer 1.4s ease infinite;
width: 80%;
}
.skeleton-card .skeleton-bar { margin-bottom: 8px; }
.skeleton-card .skeleton-bar.w60 { width: 60%; height: 10px; }
.skeleton-card .skeleton-bar.w90 { width: 90%; height: 16px; }
.skeleton-card .skeleton-bar.w40 { width: 40%; height: 10px; }

/* ---------- diligence ---------- */
.diligence-address-row {
display: flex;
align-items: center;
gap: 10px;
flex-wrap: wrap;
background: var(--panel);
border: 1px solid var(--border);
border-radius: 10px;
padding: 12px 16px;
margin-bottom: 16px;
box-shadow: var(--shadow);
}
.diligence-address-row .label {
color: var(--muted);
font-size: 11px;
text-transform: uppercase;
letter-spacing: 0.04em;
}
.diligence-address-row .addr-text { font-size: 13px; color: var(--text); }
#diligence-error {
color: var(--avoid);
margin-top: 4px;
margin-bottom: 12px;
font-size: 13px;
}
.memo-grid {
display: grid;
grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
gap: 14px;
margin-top: 4px;
}
.memo-card {
background: var(--panel);
border: 1px solid var(--border);
border-radius: 10px;
padding: 16px;
box-shadow: var(--shadow);
min-width: 0;
}
.memo-card .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }
.memo-card .value { font-size: 18px; font-weight: 700; margin: 8px 0; overflow-wrap: anywhere; }
.memo-card .value.small { font-size: 13px; font-weight: 400; line-height: 1.6; color: var(--text); }
.memo-card .source { color: var(--muted); font-size: 11px; overflow-wrap: anywhere; word-break: break-all; }
.memo-card.wide { grid-column: 1 / -1; }
/* ---------- trends ---------- */
select.trends-select {
background: var(--panel);
border: 1px solid var(--border);
color: var(--text);
padding: 10px 12px;
border-radius: 8px;
font-size: 13px;
}
.trends-pool-picker { padding: 14px 16px; margin-bottom: 18px; }
.trends-pool-picker-header {
display: flex;
align-items: center;
justify-content: space-between;
margin-bottom: 10px;
}
.trends-pool-picker-header .label {
color: var(--muted);
font-size: 11px;
text-transform: uppercase;
letter-spacing: 0.04em;
}
#trends-pool-list { display: flex; flex-wrap: wrap; }
.trends-pool-label {
display: inline-flex;
align-items: center;
gap: 6px;
margin: 0 14px 10px 0;
font-size: 13px;
color: var(--text);
cursor: pointer;
}
.trends-pool-label input[type="checkbox"] { accent-color: var(--red); cursor: pointer; }
#trends-liquidity-strip {
display: flex;
flex-wrap: wrap;
gap: 12px;
margin-bottom: 18px;
}
.trends-liquidity-card {
background: var(--panel);
border: 1px solid var(--border);
border-radius: 10px;
padding: 12px 14px;
box-shadow: var(--shadow);
min-width: 170px;
}
.trends-liquidity-card .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }
.trends-liquidity-card .value { font-size: 15px; font-weight: 700; margin: 6px 0 4px; }
.trends-liquidity-card .note { color: var(--muted); font-size: 10.5px; line-height: 1.4; }
.trends-chart-card { padding: 16px; margin-bottom: 4px; }
#trends-chart-legend {
display: flex;
flex-wrap: wrap;
gap: 12px;
margin: 10px 2px 18px;
}
.trends-legend-item { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: var(--text); }
.trends-legend-dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; flex-shrink: 0; }
.trends-table-card { margin-bottom: 18px; }
#trends-insights .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }
#trends-insights-list { margin: 10px 0 0; padding-left: 18px; color: var(--text); font-size: 13px; line-height: 1.7; }

footer {
padding: 24px 24px;
color: var(--muted);
font-size: 12px;
border-top: 1px solid var(--border);
max-width: 1180px;
margin: 0 auto;
line-height: 1.6;
}

@keyframes shimmer { 0% { background-position: 100% 0; } 100% { background-position: -100% 0; } }

/* ---------- mobile: table -> stacked cards ---------- */
@media (max-width: 760px) {
.hero-inner { padding: 32px 20px 22px; }
.attribution { white-space: normal; }
table, thead, tbody, tr, th, td { display: block; width: 100%; }
.table-wrap thead { display: none; }
.table-wrap tbody tr {
border-bottom: 1px solid var(--border);
padding: 14px 14px 16px;
}
.table-wrap tbody tr.skeleton-row, .table-wrap tbody tr.empty-row { padding: 20px 14px; }
.table-wrap td {
border-bottom: none;
padding: 6px 0;
}
.table-wrap td[data-label]::before {
content: attr(data-label);
display: block;
font-size: 10px;
color: var(--muted);
text-transform: uppercase;
letter-spacing: 0.05em;
margin-bottom: 3px;
}
.filter-group { margin-left: 0; }
input[type="text"] { width: 100%; }
}
</style>
</head>
<body>
<div class="hero">
<div class="hero-inner">
<div class="hero-title-block">
<h1 class="hero-title">
<span class="hero-word-wrap">
<svg class="scribble-circle" viewBox="0 0 220 140" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<path d="M20,78 C8,42 46,10 90,9 C136,8 172,24 176,58 C180,96 140,122 90,120 C46,118 24,112 20,78 Z" fill="none" stroke="#e8463f" stroke-width="6" stroke-linecap="round"/>
<path d="M25,72 C16,44 50,16 88,15 C128,14 158,27 163,54" fill="none" stroke="#e8463f" stroke-width="3" stroke-linecap="round" opacity="0.5"/>
</svg>
<span class="word-pool">Pool</span><span class="word-scout">Scout</span>
</span>
<svg class="underline-stroke" viewBox="0 0 440 34" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<path d="M4,18 C70,30 150,6 220,16 C290,26 370,6 436,18" fill="none" stroke="#e8b23d" stroke-width="8" stroke-linecap="round" fill-opacity="0"/>
</svg>
</h1>
<p class="hero-tagline">Solana new-pool risk scout &amp; token due-diligence agent.</p>
</div>
<div class="attribution">Data: CoinGecko (onchain, network: solana)</div>
</div>
</div>
<div id="sample-banner">SAMPLE DATA — add a CoinGecko API key for live data</div>
<nav class="tabs">
<button id="tab-btn-scout" class="active" onclick="showTab('scout')">Scout</button>
<button id="tab-btn-diligence" onclick="showTab('diligence')">Diligence</button>
<button id="tab-btn-trends" onclick="showTab('trends')">Trends</button>
</nav>
<main>
<div class="page" style="padding:0;">
<section id="tab-scout" class="tab-content active">
<div class="toolbar">
<button class="primary" onclick="loadScout()">Refresh daily brief</button>
<span class="muted" id="scout-status">Loading…</span>
<div class="filter-group" id="scout-filter-group">
<button class="active" data-filter="all" onclick="setVerdictFilter('all', this)">All</button>
<button data-filter="worth" onclick="setVerdictFilter('worth', this)">Worth a look</button>
<button data-filter="speculative" onclick="setVerdictFilter('speculative', this)">Speculative</button>
<button data-filter="avoid" onclick="setVerdictFilter('avoid', this)">Avoid</button>
</div>
</div>
<div class="table-wrap">
<table>
<thead>
<tr>
<th>Pool</th>
<th class="sortable" onclick="sortScout('score')">Score <span class="sort-icon" id="sort-icon-score"></span></th>
<th>Verdict</th>
<th class="sortable" onclick="sortScout('liquidity')">Liquidity <span class="sort-icon" id="sort-icon-liquidity"></span></th>
<th class="sortable" onclick="sortScout('age')">Age <span class="sort-icon" id="sort-icon-age"></span></th>
<th class="sortable" onclick="sortScout('volume')">24h Volume <span class="sort-icon" id="sort-icon-volume"></span></th>
<th>24h Txns</th>
<th>Source</th>
</tr>
</thead>
<tbody id="scout-body"></tbody>
</table>
</div>
</section>
<section id="tab-diligence" class="tab-content">
<div class="toolbar">
<input type="text" id="token-address" placeholder="Paste a Solana token address…">
<button class="primary" onclick="loadDiligence()">Run due diligence</button>
</div>
<p class="muted">No live key handy? Try a sample token — known samples are labelled SAMPLE in the memo below.</p>
<div id="diligence-error"></div>
<div id="diligence-body"></div>
</section>
<section id="tab-trends" class="tab-content">
<div class="toolbar">
<div class="filter-group" id="trends-range-group">
<button class="active" data-range="1H" onclick="setTrendsRange('1H', this)">1H</button>
<button data-range="24H" onclick="setTrendsRange('24H', this)">24H</button>
<button data-range="7D" onclick="setTrendsRange('7D', this)">7D</button>
<button data-range="30D" onclick="setTrendsRange('30D', this)">30D</button>
</div>
</div>
<div class="toolbar">
<label class="muted" for="trends-metric-select">Metric</label>
<select id="trends-metric-select" class="trends-select" onchange="onTrendsMetricChange()">
<option value="price">Price</option>
<option value="volume">24h Volume (per interval)</option>
</select>
<button class="primary" id="trends-compare-btn" onclick="loadTrends()">Compare</button>
<span class="muted" id="trends-status">Pick up to 8 pools, then Compare.</span>
</div>
<div class="table-wrap trends-pool-picker" id="trends-pool-picker-wrap">
<div class="trends-pool-picker-header">
<span class="label">Select pools (max 8)</span>
<button class="copy-btn" type="button" onclick="toggleAllTrendsPools()">Select all</button>
</div>
<div id="trends-pool-list" class="muted">Load the Scout tab first to populate pools.</div>
</div>
<div id="trends-liquidity-strip"></div>
<div class="table-wrap trends-chart-card">
<svg id="trends-chart" width="100%" height="320" viewBox="0 0 960 320" preserveAspectRatio="none"></svg>
</div>
<div id="trends-chart-legend"></div>
<div class="table-wrap trends-table-card">
<table>
<thead>
<tr><th>Pool</th><th>Start</th><th>End</th><th>% Change</th><th>High</th><th>Low</th><th>Source</th></tr>
</thead>
<tbody id="trends-table-body"></tbody>
</table>
</div>
<div class="memo-card wide" id="trends-insights">
<div class="label">What this suggests</div>
<ul id="trends-insights-list"><li>Pick one or more pools and hit Compare to see observations here.</li></ul>
</div>
</section>
</div>
</main>
<footer>
PoolScout — built for the Superteam Earn "Long Tail: AI Agents with CoinGecko Data" hackathon.
Every figure above is sourced live from CoinGecko's onchain API, or clearly marked SAMPLE.
</footer>
<script>
let scoutData = [];
let scoutSort = { field: null, dir: 1 };
let scoutFilter = 'all';
let trendsSelectedRange = '1H';
let trendsSelectedPools = new Set();
const TRENDS_MAX_POOLS = 8;
const TRENDS_COLORS = ['#e8463f', '#e8b23d', '#4ad9a8', '#5aa9e6', '#c17fe0', '#ff8c42', '#7fd1b9', '#e65a9d'];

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
if (num === 0) return '$0';
const abs = Math.abs(num);
if (abs >= 1000) {
return '$' + num.toLocaleString(undefined, {maximumFractionDigits: 0});
}
if (abs >= 1) {
return '$' + num.toLocaleString(undefined, {maximumFractionDigits: 2});
}
return '$' + Number(num.toPrecision(4)).toString();
}
function fmtHours(value) {
if (value === null || value === undefined || value === 'n/a') return 'n/a';
const num = Number(value);
if (Number.isNaN(num)) return 'n/a';
if (num < 1) return Math.round(num * 60) + 'm';
if (num < 48) return num.toFixed(1) + 'h';
return (num / 24).toFixed(1) + 'd';
}
function fmtScore(value) {
const num = Number(value);
if (Number.isNaN(num)) return 'n/a';
return num.toFixed(2);
}
function fmtMemoValue(key, value) {
if (value === null || value === undefined) return 'n/a';
if (Array.isArray(value)) return value.join(', ');
if (typeof value === 'boolean' || typeof value === 'object') return String(value);
const num = Number(value);
if (Number.isNaN(num)) return String(value);
if (key === 'price_usd') {
if (num === 0) return '$0';
return '$' + Number(num.toPrecision(4)).toString();
}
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
function verdictMatchesFilter(verdict) {
if (scoutFilter === 'all') return true;
if (scoutFilter === 'worth') return verdict === 'Worth a look';
if (scoutFilter === 'speculative') return verdict === 'Speculative';
if (scoutFilter === 'avoid') return verdict !== 'Worth a look' && verdict !== 'Speculative';
return true;
}
function setVerdictFilter(filter, btnEl) {
scoutFilter = filter;
document.querySelectorAll('#scout-filter-group button').forEach(b => b.classList.remove('active'));
if (btnEl) btnEl.classList.add('active');
renderScoutTable();
}
function getSortValue(pool, field) {
if (field === 'score') return Number(pool.score) || 0;
if (field === 'liquidity') return Number(pool.liquidity_usd) || 0;
if (field === 'age') return Number(pool.age_hours) || 0;
if (field === 'volume') return Number(pool.volume_24h_usd) || 0;
return 0;
}
function updateSortIndicators() {
['score', 'liquidity', 'age', 'volume'].forEach(f => {
const el = document.getElementById('sort-icon-' + f);
if (!el) return;
el.textContent = scoutSort.field === f ? (scoutSort.dir === 1 ? '▲' : '▼') : '';
});
}
function sortScout(field) {
if (scoutSort.field === field) {
scoutSort.dir *= -1;
} else {
scoutSort.field = field;
scoutSort.dir = 1;
}
updateSortIndicators();
renderScoutTable();
}
function copyAddress(btn) {
const text = btn.getAttribute('data-copy');
if (!text) return;
const onDone = () => {
const original = btn.textContent;
btn.textContent = '✓';
btn.classList.add('copied');
setTimeout(() => { btn.textContent = original; btn.classList.remove('copied'); }, 1100);
};
if (navigator.clipboard && navigator.clipboard.writeText) {
navigator.clipboard.writeText(text).then(onDone).catch(() => fallbackCopy(text, onDone));
} else {
fallbackCopy(text, onDone);
}
}
function fallbackCopy(text, cb) {
const ta = document.createElement('textarea');
ta.value = text;
ta.style.position = 'fixed';
ta.style.opacity = '0';
document.body.appendChild(ta);
ta.select();
try { document.execCommand('copy'); } catch (e) {}
document.body.removeChild(ta);
if (cb) cb();
}
function renderSkeletonRows(n) {
let rows = '';
for (let i = 0; i < n; i++) {
let cells = '';
for (let c = 0; c < 8; c++) {
cells += '<td><div class="skeleton-bar"></div></td>';
}
rows += '<tr class="skeleton-row">' + cells + '</tr>';
}
return rows;
}
function renderDiligenceSkeleton() {
let html = '<div class="memo-grid">';
for (let i = 0; i < 6; i++) {
html += '<div class="memo-card skeleton-card"><div class="skeleton-bar w60"></div><div class="skeleton-bar w90"></div><div class="skeleton-bar w40"></div></div>';
}
html += '</div>';
return html;
}
function renderScoutTable() {
const body = document.getElementById('scout-body');
body.innerHTML = '';
if (scoutData.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="8" class="empty-state"><span class="big-icon">🔍</span>No pools returned right now — try refreshing in a moment.</td></tr>';
return;
}
let rows = scoutData.filter(p => verdictMatchesFilter(p.verdict));
if (scoutSort.field) {
rows = rows.slice().sort((a, b) => (getSortValue(a, scoutSort.field) - getSortValue(b, scoutSort.field)) * scoutSort.dir);
}
if (rows.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="8" class="empty-state"><span class="big-icon">🗂️</span>No pools match this filter.</td></tr>';
return;
}
rows.forEach(pool => {
const tr = document.createElement('tr');
const txns = pool.txns_24h || {};
tr.innerHTML = `
<td data-label="Pool"><strong>${pool.name}</strong><div class="addr-row"><span class="addr-text">${pool.address}</span><button class="copy-btn" type="button" data-copy="${pool.address}" onclick="copyAddress(this)" title="Copy address">⧉</button></div></td>
<td data-label="Score" class="score">${fmtScore(pool.score)}</td>
<td data-label="Verdict"><span class="verdict ${verdictClass(pool.verdict)}">${pool.verdict}</span>
<ul class="reasons">${pool.reasons.map(r => '<li>' + r + '</li>').join('')}</ul>
</td>
<td data-label="Liquidity">${fmtUsd(pool.liquidity_usd)}</td>
<td data-label="Age">${fmtHours(pool.age_hours)}</td>
<td data-label="24h Volume">${fmtUsd(pool.volume_24h_usd)}</td>
<td data-label="24h Txns">${(txns.buys ?? 'n/a')} buys / ${(txns.sells ?? 'n/a')} sells</td>
<td data-label="Source" class="muted">${pool.source}</td>
`;
body.appendChild(tr);
});
}
async function loadScout() {
const status = document.getElementById('scout-status');
const body = document.getElementById('scout-body');
status.textContent = 'Loading…';
body.innerHTML = renderSkeletonRows(5);
try {
const res = await fetch('/api/scout');
const data = await res.json();
setSampleBanner(data.mode === 'sample');
status.textContent = data.mode === 'live'
? 'Live from CoinGecko · ' + data.pools.length + ' pools'
: 'SAMPLE data · ' + data.pools.length + ' pools';
scoutData = data.pools;
renderScoutTable();
renderTrendsPoolPicker();
} catch (err) {
status.textContent = 'Failed to load scout data.';
body.innerHTML = '<tr class="empty-row"><td colspan="8" class="empty-state"><span class="big-icon">⚠️</span>Could not reach the PoolScout backend. ' + err + '</td></tr>';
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
body.innerHTML = renderDiligenceSkeleton();
try {
const res = await fetch('/api/diligence/' + encodeURIComponent(address));
const data = await res.json();
setSampleBanner(data.mode === 'sample');
if (data.error) {
body.innerHTML = '';
errorEl.textContent = data.error;
return;
}
body.innerHTML = '';
const header = document.createElement('div');
header.className = 'diligence-address-row';
header.innerHTML = `
<span class="label">Token</span>
<span class="addr-text">${data.token_address}</span>
<button class="copy-btn" type="button" data-copy="${data.token_address}" onclick="copyAddress(this)" title="Copy address">⧉</button>
`;
body.appendChild(header);
const grid = document.createElement('div');
grid.className = 'memo-grid';
Object.entries(data.memo).forEach(([key, field]) => {
const card = document.createElement('div');
card.className = 'memo-card';
const label = key.replace(/_/g, ' ');
const value = fmtMemoValue(key, field.value);
const isDesc = key === 'description';
const isAddr = /address$/i.test(key) && typeof field.value === 'string';
if (isDesc) card.classList.add('wide');
card.innerHTML = `
<div class="label">${label}</div>
<div class="value${isDesc ? ' small' : ''}">${value}${isAddr ? ' <button class="copy-btn inline" type="button" data-copy="' + field.value + '" onclick="copyAddress(this)" title="Copy">⧉</button>' : ''}</div>
<div class="source">source: ${field.source}</div>
`;
grid.appendChild(card);
});
body.appendChild(grid);
} catch (err) {
body.innerHTML = '';
errorEl.textContent = 'Failed to load diligence memo: ' + err;
}
}
// ---------------------------------------------------------------------------
// Trends tab — pool picker, range/metric controls, SVG chart, comparison
// table, and rule-based "What this suggests" observations.
// ---------------------------------------------------------------------------
function renderTrendsPoolPicker() {
const container = document.getElementById('trends-pool-list');
if (!scoutData || scoutData.length === 0) {
container.innerHTML = '<span class="muted">No pools available — refresh the Scout tab first.</span>';
return;
}
const validAddresses = new Set(scoutData.map(p => p.address));
Array.from(trendsSelectedPools).forEach(addr => { if (!validAddresses.has(addr)) trendsSelectedPools.delete(addr); });
container.innerHTML = scoutData.map(pool => {
const checked = trendsSelectedPools.has(pool.address) ? 'checked' : '';
return '<label class="trends-pool-label"><input type="checkbox" value="' + pool.address + '" ' + checked + ' onchange="onTrendsPoolToggle(this)">' + pool.name + '</label>';
}).join('');
renderTrendsLiquidityStrip();
}

function onTrendsPoolToggle(checkbox) {
const address = checkbox.value;
if (checkbox.checked) {
if (trendsSelectedPools.size >= TRENDS_MAX_POOLS) {
checkbox.checked = false;
document.getElementById('trends-status').textContent = 'You can compare up to ' + TRENDS_MAX_POOLS + ' pools at a time.';
return;
}
trendsSelectedPools.add(address);
} else {
trendsSelectedPools.delete(address);
}
renderTrendsLiquidityStrip();
}

function toggleAllTrendsPools() {
const allSelected = scoutData.length > 0 && scoutData.every(p => trendsSelectedPools.has(p.address));
trendsSelectedPools.clear();
if (!allSelected) {
scoutData.slice(0, TRENDS_MAX_POOLS).forEach(p => trendsSelectedPools.add(p.address));
if (scoutData.length > TRENDS_MAX_POOLS) {
document.getElementById('trends-status').textContent = 'Only the first ' + TRENDS_MAX_POOLS + ' pools were selected.';
}
}
renderTrendsPoolPicker();
}

function setTrendsRange(range, btnEl) {
trendsSelectedRange = range;
document.querySelectorAll('#trends-range-group button').forEach(b => b.classList.remove('active'));
if (btnEl) btnEl.classList.add('active');
}

function onTrendsMetricChange() {
// No-op hook: the comparison only (re)runs when the user clicks Compare,
// so switching metric doesn't fire a request on every keystroke/click.
}

function renderTrendsLiquidityStrip() {
const strip = document.getElementById('trends-liquidity-strip');
const selected = scoutData.filter(p => trendsSelectedPools.has(p.address));
if (selected.length === 0) {
strip.innerHTML = '';
return;
}
strip.innerHTML = selected.map(p => (
'<div class="trends-liquidity-card">' +
'<div class="label">' + p.name + '</div>' +
'<div class="value">' + fmtUsd(p.liquidity_usd) + '</div>' +
'<div class="note">Current liquidity — not a trend. CoinGecko’s OHLCV endpoint has no historical reserve data.</div>' +
'</div>'
)).join('');
}

function colorForAddress(address, series) {
const idx = series.findIndex(s => s.address === address);
return TRENDS_COLORS[(idx >= 0 ? idx : 0) % TRENDS_COLORS.length];
}

function renderTrendsLegend(series) {
const wrap = document.getElementById('trends-chart-legend');
if (!series || series.length === 0) {
wrap.innerHTML = '';
return;
}
wrap.innerHTML = series.map(s => {
const color = colorForAddress(s.address, series);
const hasHistory = s.points && s.points.length >= 2;
const dimStyle = hasHistory ? '' : ' style="opacity:0.5;"';
const badge = s.mode === 'sample' ? 'SAMPLE' : 'live';
const name = s.name || s.address;
return '<span class="trends-legend-item"' + dimStyle + '><span class="trends-legend-dot" style="background:' + color + '"></span>' + name + ' <span class="muted">(' + badge + ')</span></span>';
}).join('');
}

function renderTrendsChart(series) {
const svg = document.getElementById('trends-chart');
const width = 960, height = 320;
const padding = { top: 20, right: 74, bottom: 26, left: 54 };
const plottable = series.filter(s => s.points && s.points.length >= 2);
if (plottable.length === 0) {
svg.innerHTML = '<text x="' + (width / 2) + '" y="' + (height / 2) + '" fill="#94939c" font-size="13" text-anchor="middle">Not enough history to chart (need at least 2 points per pool).</text>';
renderTrendsLegend(series);
return;
}
const normalized = plottable.map(s => {
const base = s.points[0].value;
const times = s.points.map(p => new Date(p.t).getTime());
const pct = s.points.map(p => (base ? ((p.value - base) / base) * 100 : 0));
return { address: s.address, times: times, pct: pct };
});
let minPct = 0, maxPct = 0, minT = Infinity, maxT = -Infinity;
normalized.forEach(s => {
s.pct.forEach(v => { if (v < minPct) minPct = v; if (v > maxPct) maxPct = v; });
s.times.forEach(t => { if (t < minT) minT = t; if (t > maxT) maxT = t; });
});
if (minPct === maxPct) { minPct -= 1; maxPct += 1; }
const padAmt = (maxPct - minPct) * 0.1;
minPct -= padAmt; maxPct += padAmt;
if (minT === maxT) { minT -= 1; maxT += 1; }
const plotW = width - padding.left - padding.right;
const plotH = height - padding.top - padding.bottom;
const xFor = t => padding.left + ((t - minT) / (maxT - minT)) * plotW;
const yFor = v => padding.top + plotH - ((v - minPct) / (maxPct - minPct)) * plotH;
const parts = [];
// Horizontal guide lines at "nice" percentage steps, each labelled on the left.
const spanPct = maxPct - minPct;
const stepChoices = [1, 2, 5, 10, 20, 25, 50, 100, 200, 500];
let gridStep = stepChoices[stepChoices.length - 1];
for (const c of stepChoices) { if (spanPct / c <= 6) { gridStep = c; break; } }
const firstGrid = Math.ceil(minPct / gridStep) * gridStep;
for (let v = firstGrid; v <= maxPct; v += gridStep) {
const y = yFor(v);
const isZero = Math.abs(v) < 1e-9;
parts.push('<line x1="' + padding.left + '" y1="' + y.toFixed(1) + '" x2="' + (width - padding.right) + '" y2="' + y.toFixed(1) + '" stroke="' + (isZero ? '#3d3d44' : '#232327') + '" stroke-width="' + (isZero ? '1.4' : '1') + '"' + (isZero ? '' : ' stroke-dasharray="3 4"') + ' />');
parts.push('<text x="' + (padding.left - 8) + '" y="' + (y + 4).toFixed(1) + '" fill="#94939c" font-size="11" text-anchor="end">' + (v > 0 ? '+' : '') + v + '%</text>');
}
// Vertical guide lines with time labels along the bottom.
const spanMs = maxT - minT;
const fmtAxisTime = t => {
const d = new Date(t);
if (spanMs <= 2 * 24 * 3600 * 1000) {
return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}
return (d.getMonth() + 1) + '/' + d.getDate();
};
const vDivs = 4;
for (let i = 0; i <= vDivs; i++) {
const t = minT + (spanMs * i) / vDivs;
const x = xFor(t);
parts.push('<line x1="' + x.toFixed(1) + '" y1="' + padding.top + '" x2="' + x.toFixed(1) + '" y2="' + (height - padding.bottom) + '" stroke="#232327" stroke-width="1" stroke-dasharray="3 4" />');
const anchor = i === 0 ? 'start' : (i === vDivs ? 'end' : 'middle');
parts.push('<text x="' + x.toFixed(1) + '" y="' + (height - 8) + '" fill="#94939c" font-size="11" text-anchor="' + anchor + '">' + fmtAxisTime(t) + '</text>');
}
normalized.forEach(s => {
const color = colorForAddress(s.address, series);
const d = s.times.map((t, i) => (i === 0 ? 'M' : 'L') + xFor(t).toFixed(1) + ',' + yFor(s.pct[i]).toFixed(1)).join(' ');
parts.push('<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />');
const lastIdx = s.times.length - 1;
const lastX = xFor(s.times[lastIdx]);
const lastY = yFor(s.pct[lastIdx]);
parts.push('<circle cx="' + lastX.toFixed(1) + '" cy="' + lastY.toFixed(1) + '" r="3.5" fill="' + color + '" />');
// End-of-line value label: this pool's total % change over the range.
const lastPct = s.pct[lastIdx];
parts.push('<text x="' + (lastX + 8).toFixed(1) + '" y="' + (lastY + 4).toFixed(1) + '" fill="' + color + '" font-size="12" font-weight="700">' + (lastPct >= 0 ? '+' : '') + lastPct.toFixed(1) + '%</text>');
});
svg.innerHTML = parts.join('');
renderTrendsLegend(series);
}

function renderTrendsTable(series, metric) {
const body = document.getElementById('trends-table-body');
if (!series || series.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="7" class="empty-state">No data.</td></tr>';
return;
}
body.innerHTML = series.map(s => {
const pctText = (s.pct_change === null || s.pct_change === undefined)
? (s.insufficient_history ? 'n/a — insufficient history' : 'n/a')
: (s.pct_change >= 0 ? '+' : '') + s.pct_change.toFixed(2) + '%';
const sourceBadge = s.mode === 'sample' ? 'SAMPLE' : 'live';
return '<tr>' +
'<td data-label="Pool"><strong>' + (s.name || s.address) + '</strong></td>' +
'<td data-label="Start">' + fmtUsd(s.start) + '</td>' +
'<td data-label="End">' + fmtUsd(s.end) + '</td>' +
'<td data-label="% Change">' + pctText + '</td>' +
'<td data-label="High">' + fmtUsd(s.high) + '</td>' +
'<td data-label="Low">' + fmtUsd(s.low) + '</td>' +
'<td data-label="Source" class="muted">' + sourceBadge + '</td>' +
'</tr>';
}).join('');
}

function renderTrendsInsights(series, metric) {
const list = document.getElementById('trends-insights-list');
if (!series || series.length === 0) {
list.innerHTML = '<li>Pick one or more pools and hit Compare to see observations here.</li>';
return;
}
const liquidityByAddress = {};
scoutData.forEach(p => { liquidityByAddress[p.address] = p.liquidity_usd; });
const metricLabel = metric === 'price' ? 'price' : 'volume per interval';
const withHistory = series.filter(s => !s.insufficient_history && s.pct_change !== null && s.pct_change !== undefined);
const noHistory = series.filter(s => s.insufficient_history);
const observations = [];
withHistory.forEach(s => {
const liquidity = liquidityByAddress[s.address];
if (Math.abs(s.pct_change) >= 20 && liquidity !== undefined && liquidity !== null && liquidity < 10000) {
const dir = s.pct_change > 0 ? 'up' : 'down';
observations.push((s.name || s.address) + ' moved ' + dir + ' ' + Math.abs(s.pct_change).toFixed(0) + '% over ' + trendsSelectedRange + ' while sitting on only ' + fmtUsd(liquidity) + ' liquidity — thin liquidity can exaggerate moves, so treat this as a caution flag, not a signal.');
}
});
if (withHistory.length >= 2) {
const up = withHistory.filter(s => s.pct_change > 0).length;
const down = withHistory.filter(s => s.pct_change < 0).length;
if (up === withHistory.length) {
observations.push('All ' + withHistory.length + ' pools with enough history are trending up in ' + metricLabel + ' over ' + trendsSelectedRange + '.');
} else if (down === withHistory.length) {
observations.push('All ' + withHistory.length + ' pools with enough history are trending down in ' + metricLabel + ' over ' + trendsSelectedRange + '.');
}
}
if (metric === 'volume') {
withHistory.forEach(s => {
const liquidity = liquidityByAddress[s.address];
if (s.pct_change >= 50 && liquidity !== undefined && liquidity !== null && liquidity >= 50000) {
observations.push((s.name || s.address) + '’s volume per interval rose ' + s.pct_change.toFixed(0) + '% over ' + trendsSelectedRange + ' with ' + fmtUsd(liquidity) + ' liquidity behind it — rising activity on a liquid pool is healthier than a thin-pool spike.');
} else if (s.pct_change <= -50) {
observations.push((s.name || s.address) + '’s volume per interval fell ' + Math.abs(s.pct_change).toFixed(0) + '% over ' + trendsSelectedRange + '.');
}
});
}
if (noHistory.length > 0) {
const names = noHistory.map(s => s.name || s.address).join(', ');
observations.push(names + ' ' + (noHistory.length === 1 ? 'has' : 'have') + ' too little OHLCV history to compare — brand-new pools often have only a few candles, if any.');
}
const sampleCount = series.filter(s => s.mode === 'sample').length;
if (sampleCount === series.length) {
observations.push('Every series shown here is SAMPLE data — add a live CoinGecko key to see real market history.');
} else if (sampleCount > 0) {
observations.push(sampleCount + ' of ' + series.length + ' series fell back to SAMPLE data (live OHLCV unavailable for those pools).');
}
if (observations.length === 0) {
observations.push('No strong signals in ' + metricLabel + ' across the selected pools over ' + trendsSelectedRange + '.');
}
if (observations.length === 1) {
observations.push('Remember: liquidity above is a current snapshot only, not a trend — CoinGecko’s OHLCV endpoint has no historical reserve data.');
}
list.innerHTML = observations.slice(0, 4).map(o => '<li>' + o + '</li>').join('');
}

async function loadTrends() {
const status = document.getElementById('trends-status');
const addresses = Array.from(trendsSelectedPools);
if (addresses.length === 0) {
status.textContent = 'Select at least one pool first.';
return;
}
const metric = document.getElementById('trends-metric-select').value;
status.textContent = 'Loading…';
document.getElementById('trends-table-body').innerHTML = '<tr class="skeleton-row"><td colspan="7"><div class="skeleton-bar"></div></td></tr>';
try {
const url = '/api/trends?addresses=' + encodeURIComponent(addresses.join(',')) + '&metric=' + encodeURIComponent(metric) + '&range=' + encodeURIComponent(trendsSelectedRange);
const res = await fetch(url);
const data = await res.json();
if (data.error) {
status.textContent = 'Failed: ' + data.error;
document.getElementById('trends-table-body').innerHTML = '';
renderTrendsChart([]);
renderTrendsInsights([], metric);
return;
}
const nameByAddress = {};
scoutData.forEach(p => { nameByAddress[p.address] = p.name; });
const series = data.series.map(s => Object.assign({}, s, { name: nameByAddress[s.address] || s.address }));
const liveCount = series.filter(s => s.mode === 'live').length;
status.textContent = series.length + ' pool(s) · ' + liveCount + ' live, ' + (series.length - liveCount) + ' sample.';
renderTrendsChart(series);
renderTrendsTable(series, metric);
renderTrendsInsights(series, metric);
} catch (err) {
status.textContent = 'Failed to load trends: ' + err;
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


def _series_from_candles(address: str, metric: str, mode: str, candles: list[dict]) -> dict:
    """Turn one pool's oldest-first OHLCV candles into a Trends series: the
    chosen metric's value per candle plus start/end/% change/high/low.
    Handles 0-candle pools (brand new, no history yet) and 1-candle pools
    (one data point, no range to compare) without raising.
    """
    field = "c" if metric == "price" else "v"
    points = [
        {"t": candle["t"], "value": candle.get(field)}
        for candle in candles
        if candle.get(field) is not None
    ]
    if not points:
        return {
            "address": address,
            "mode": mode,
            "points": [],
            "start": None,
            "end": None,
            "pct_change": None,
            "high": None,
            "low": None,
            "insufficient_history": True,
        }
    values = [p["value"] for p in points]
    start, end = values[0], values[-1]
    pct_change = ((end - start) / start) * 100 if len(points) > 1 and start else None
    return {
        "address": address,
        "mode": mode,
        "points": points,
        "start": start,
        "end": end,
        "pct_change": pct_change,
        "high": max(values),
        "low": min(values),
        "insufficient_history": len(points) <= 1,
        }


@app.get("/api/trends")
async def api_trends(addresses: str, metric: str, range: str) -> JSONResponse:
    if metric not in ("price", "volume"):
        return JSONResponse(
            {"error": f"Unsupported metric '{metric}'. Use 'price' or 'volume'."}, status_code=400
        )
    if range not in RANGE_PARAMS:
        return JSONResponse(
            {"error": f"Unsupported range '{range}'. Use one of {list(RANGE_PARAMS)}."}, status_code=400
        )
    pool_addresses = [a.strip() for a in addresses.split(",") if a.strip()]
    if not pool_addresses:
        return JSONResponse({"error": "No pool addresses supplied."}, status_code=400)
    # Defensive cap mirroring the UI's own 8-pool limit on the checkbox list.
    pool_addresses = pool_addresses[:8]
    params = RANGE_PARAMS[range]

    async def build_series(address: str) -> dict:
        try:
            candles = await fetch_pool_ohlcv_live(
                address, params["timeframe"], params["aggregate"], params["limit"]
            )
            if not candles:
                # A pool can legitimately have zero candles (brand new, no
                # trades yet) without CoinGecko ever returning an error -
                # fall back to sample so the row still shows something,
                # tagged "sample" to stay honest about where it came from.
                raise CoinGeckoError(f"No OHLCV candles for {address}")
            mode = "live"
        except CoinGeckoError:
            candles = get_sample_ohlcv(address, range)
            mode = "sample"
        return _series_from_candles(address, metric, mode, candles)

    results = await asyncio.gather(*(build_series(address) for address in pool_addresses))
    return JSONResponse({"metric": metric, "range": range, "series": results})


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return INDEX_HTML

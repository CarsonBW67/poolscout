"""
TailLens (formerly PoolScout) — Solana token research lifecycle: Discover,
Investigate, Monitor. New-pool risk scout + token due-diligence agent powered by
the CoinGecko API (onchain data, network "solana").
Built for the Superteam Earn "Long Tail: AI Agents with CoinGecko Data"
hackathon, starting 1 Dec 2026.
The frontend is a single vanilla HTML/CSS/JS page embedded in this file and
served directly by FastAPI — no build step, no separate static files.
"""
from __future__ import annotations
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
import asyncio
import contextlib
import contextvars
import hashlib
import json
import math
import os
import random
import re
import time
import weakref
from datetime import datetime, timezone

import httpx

from app.solana import SolanaRPCError, fetch_mint_info_rpc

import app.coingecko as _cg
from app.coingecko import (
    FEED_BLOCK_SIZE,
    FEED_MAX_POOLS,
    FEED_TARGET_POOLS,
    RANGE_PARAMS,
    CoinGeckoError,
    fetch_coin_insights_live,
    fetch_onchain_categories_live,
    fetch_token_move_context_live,
    fetch_pool_ohlcv_live,
    fetch_pools_feed_live,
    fetch_pools_live,
    fetch_token_diligence_live,
    fetch_top_holders_live,
    get_sample_ohlcv,
    get_sample_pools,
    get_sample_pools_for_token,
    get_sample_token,
    list_sample_token_addresses,
    # v4 Sentinel
    SAMPLE_SOURCE_TAG,
    fetch_pool_liquidity_events_live,
    fetch_pool_state_live,
    fetch_token_holders_chart_live,
    fetch_token_pools_live,
    fetch_token_price_simple_live,
    fetch_token_trades_live,
    get_sample_holders_chart,
    get_sample_liquidity_events,
    get_sample_pool_state,
    get_sample_token_price,
    get_sample_token_trades,
    sentinel_paths,
    sentinel_unavailable,
    pool_ohlcv_path,
)
from app.scoring import score_pool

app = FastAPI(title="TailLens")

# ---------------------------------------------------------------------------
# Frontend — single-page app, light UI, six tabs (Scout / Diligence / Trends / Share / Summary / Sentinel).
# ---------------------------------------------------------------------------
INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>TailLens — Discover, Investigate, Monitor Solana Tokens</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
:root {
--bg: #f6f5f1;
--panel: #ffffff;
--panel-2: #f1efe7;
--border: #e4e0d4;
--text: #1c1b18;
--muted: #6b6a62;
--red: #e8463f;
--red-ink: #c23128;
--red-dim: rgba(217,58,48,0.08);
--gold: #e8b23d;
--gold-ink: #93650f;
--gold-dim: rgba(232,178,61,0.18);
--worth: #0f9d68;
--worth-dim: rgba(15,157,104,0.12);
--spec: #9a6b08;
--spec-dim: rgba(232,178,61,0.20);
--avoid: #c62828;
--avoid-dim: rgba(198,40,40,0.10);
--shadow: 0 2px 10px rgba(30,25,10,0.08);
--glow-red: 0 0 0 1px rgba(217,58,48,0.32), 0 10px 26px rgba(217,58,48,0.14);
--glow-gold: 0 0 0 1px rgba(232,178,61,0.45), 0 10px 26px rgba(232,178,61,0.16);
--ease: cubic-bezier(0.22, 1, 0.36, 1);
--chart-grid: #e7e3d6;
--chart-zero: #c9c4b2;
--chart-muted: #726f63;
--chart-crosshair: #b7b19f;
}
* { box-sizing: border-box; }
html, body { margin: 0; width: 100%; overflow-x: hidden; }
body {
font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
background: var(--bg);
color: var(--text);
position: relative;
}
body::before {
content: '';
position: fixed;
inset: 0;
z-index: -2;
pointer-events: none;
background:
radial-gradient(circle at 18% 12%, rgba(217,58,48,0.10), transparent 45%),
radial-gradient(circle at 82% 88%, rgba(232,178,61,0.11), transparent 45%),
radial-gradient(circle at 60% 40%, rgba(217,58,48,0.06), transparent 55%);
background-size: 180% 180%;
animation: bgDrift 26s ease-in-out infinite alternate;
}
body::after {
content: '';
position: fixed;
inset: 0;
z-index: -1;
pointer-events: none;
opacity: 0.025;
mix-blend-mode: multiply;
background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/></filter><rect width='120' height='120' filter='url(%23n)' opacity='0.55'/></svg>");
}
@keyframes bgDrift {
0% { transform: scale(1) translate(0, 0); }
100% { transform: scale(1.15) translate(-2%, -2%); }
}
.page { max-width: 1180px; margin: 0 auto; padding: 0 24px; }
a { color: var(--gold-ink); }
/* ---------- hero ---------- */
.hero {
border-bottom: 1px solid var(--border);
background: radial-gradient(circle at 15% 0%, rgba(217,58,48,0.06), transparent 55%),
radial-gradient(circle at 85% 10%, rgba(232,178,61,0.08), transparent 55%),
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
.word-scout { color: var(--gold-ink); }
svg.scribble-circle path, svg.underline-stroke path {
transition: stroke-dashoffset 1.3s var(--ease);
}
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
.hero-stats { display: flex; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
.hero-stat {
background: var(--panel);
border: 1px solid var(--border);
border-radius: 10px;
padding: 10px 16px;
min-width: 108px;
box-shadow: var(--shadow);
transition: transform 0.2s var(--ease), box-shadow 0.2s var(--ease);
}
.hero-stat:hover { transform: translateY(-2px); box-shadow: var(--glow-gold); }
.hero-stat .hero-stat-num {
font-family: 'Anton', sans-serif;
font-size: 22px;
color: var(--gold-ink);
line-height: 1;
}
.hero-stat .hero-stat-label {
font-size: 10.5px;
color: var(--muted);
text-transform: uppercase;
letter-spacing: 0.04em;
margin-top: 4px;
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
color: var(--gold-ink);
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
color: #fff8f6;
border-color: var(--red);
}
main { padding: 24px 24px 72px; }
.tab-content { display: none; }
.tab-content.active { display: block; animation: tabIn 0.38s var(--ease); }
@keyframes tabIn {
from { opacity: 0; transform: translateY(6px); }
to { opacity: 1; transform: translateY(0); }
}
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
color: #fff8f6;
border: none;
padding: 11px 18px;
border-radius: 8px;
font-weight: 700;
cursor: pointer;
box-shadow: var(--shadow);
transition: transform 0.15s ease, opacity 0.15s ease, box-shadow 0.15s ease;
}
button.primary:hover { opacity: 0.92; transform: translateY(-1px); box-shadow: var(--glow-red); }
.ai-run-btn {
  background: linear-gradient(135deg, rgba(255, 36, 36, 0.88), rgba(213, 0, 44, 0.84));
  -webkit-backdrop-filter: blur(14px) saturate(1.9);
  backdrop-filter: blur(14px) saturate(1.9);
  border: 1px solid rgba(255, 255, 255, 0.5);
  color: #ffffff;
  font-weight: 800;
  letter-spacing: 0.02em;
  border-radius: 999px;
  padding: 9px 18px;
  cursor: pointer;
  box-shadow: 0 10px 26px rgba(230, 0, 40, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.55), inset 0 -8px 16px rgba(120, 0, 20, 0.25);
  transition: transform 0.15s ease, box-shadow 0.15s ease, filter 0.15s ease, opacity 0.15s ease;
}
.ai-run-btn:hover { transform: translateY(-1px); filter: saturate(1.15) brightness(1.05); box-shadow: 0 14px 32px rgba(230, 0, 40, 0.46), inset 0 1px 0 rgba(255, 255, 255, 0.6), inset 0 -8px 16px rgba(120, 0, 20, 0.25); }
.ai-run-btn:disabled { opacity: 0.65; cursor: wait; transform: none; }
.discover-bar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin: 12px 0 4px; }
.discover-bar input[type="text"] { flex: 1 1 220px; padding: 9px 14px; border-radius: 999px; border: 1px solid var(--border); background: rgba(255, 255, 255, 0.55); -webkit-backdrop-filter: blur(14px) saturate(1.6); backdrop-filter: blur(14px) saturate(1.6); color: var(--text); font-size: 13px; }
.import-panel { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin: 8px 0 4px; padding: 12px 14px; border-radius: 16px; background: linear-gradient(135deg, rgba(139, 92, 246, 0.14), rgba(255, 255, 255, 0.5)); border: 1px solid rgba(139, 92, 246, 0.35); -webkit-backdrop-filter: blur(16px) saturate(1.6); backdrop-filter: blur(16px) saturate(1.6); }
.import-panel input[type="text"] { flex: 1 1 320px; padding: 9px 14px; border-radius: 999px; border: 1px solid var(--border); background: rgba(255, 255, 255, 0.7); color: var(--text); font-size: 13px; }
.imported-badge { display: inline-block; margin-left: 8px; padding: 2px 9px; border-radius: 999px; font-size: 10px; font-weight: 800; letter-spacing: 0.05em; text-transform: uppercase; color: #5b21b6; background: linear-gradient(135deg, rgba(196, 181, 253, 0.65), rgba(139, 92, 246, 0.35)); border: 1px solid rgba(255, 255, 255, 0.6); -webkit-backdrop-filter: blur(10px) saturate(1.7); backdrop-filter: blur(10px) saturate(1.7); vertical-align: middle; }
tr.imported-row { background: linear-gradient(90deg, rgba(139, 92, 246, 0.10), rgba(139, 92, 246, 0.03)); box-shadow: inset 3px 0 0 rgba(139, 92, 246, 0.65); }
.like-btn { width: 30px; height: 30px; border-radius: 50%; border: 1.5px solid rgba(120, 120, 140, 0.55); background: rgba(255, 255, 255, 0.45); -webkit-backdrop-filter: blur(10px) saturate(1.5); backdrop-filter: blur(10px) saturate(1.5); color: #8a8a99; display: inline-flex; align-items: center; justify-content: center; cursor: pointer; padding: 0; transition: transform 0.15s ease, box-shadow 0.15s ease, background 0.15s ease; }
.like-btn svg { width: 16px; height: 16px; }
.like-btn svg path { fill: none; stroke: currentColor; stroke-width: 2; }
.like-btn:hover { transform: translateY(-1px) scale(1.06); }
.like-btn.liked { color: #ffffff; border-color: rgba(255, 255, 255, 0.6); background: linear-gradient(135deg, rgba(255, 36, 36, 0.88), rgba(213, 0, 44, 0.84)); box-shadow: 0 6px 18px rgba(230, 0, 40, 0.4), inset 0 1px 0 rgba(255, 255, 255, 0.55); }
.like-btn.liked svg path { fill: #ffffff; stroke: #ffffff; }
.picker-controls { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin: 8px 0; }
.glass-switch { display: inline-flex; padding: 3px; border-radius: 999px; background: rgba(255, 255, 255, 0.5); border: 1px solid rgba(255, 255, 255, 0.6); -webkit-backdrop-filter: blur(14px) saturate(1.7); backdrop-filter: blur(14px) saturate(1.7); box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.7); }
.glass-switch button { border: none; background: transparent; padding: 6px 14px; border-radius: 999px; font-weight: 700; font-size: 12.5px; color: var(--muted); cursor: pointer; }
.glass-switch button.active { color: #ffffff; background: linear-gradient(135deg, rgba(255, 36, 36, 0.88), rgba(213, 0, 44, 0.84)); box-shadow: 0 4px 14px rgba(230, 0, 40, 0.35); }
.share-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 12px; }
@media (max-width: 860px) { .share-grid { grid-template-columns: 1fr; } }
.share-bar-row { display: grid; grid-template-columns: 110px 1fr 86px; gap: 10px; align-items: center; margin: 9px 0; font-size: 12.5px; }
.share-bar-track { position: relative; height: 22px; border-radius: 8px; background: rgba(20, 20, 40, 0.06); }
.share-bar-fill { height: 100%; border-radius: 8px; -webkit-backdrop-filter: blur(6px) saturate(1.6); backdrop-filter: blur(6px) saturate(1.6); }
.share-avg-line { position: absolute; top: -4px; bottom: -4px; width: 0; border-left: 2px dashed rgba(60, 60, 80, 0.75); }
.sortable-th { cursor: pointer; user-select: none; white-space: nowrap; }
.sortable-th:hover { text-decoration: underline; }
.sort-arrow { display: inline-block; margin-left: 7px; opacity: 0; transition: opacity 0.25s ease; }
thead tr:hover .sort-arrow, .sortable-th:hover .sort-arrow { opacity: 1; }
.share-avg-tag { position: absolute; top: calc(100% + 3px); transform: translateX(-50%); font-size: 10.5px; font-weight: 700; color: #14141c; white-space: nowrap; }
.share-avg-line { border-left: 3px dashed #14141c; }
#share-bars { padding-bottom: 22px; }
.glass-note { color: rgba(86, 90, 106, 0.95); text-shadow: 0 1px 0 rgba(255, 255, 255, 0.65); letter-spacing: 0.01em; }
#share-pie-legend { color: rgba(86, 90, 106, 0.95); }
.glass-switch { position: relative; }
.glass-switch button { position: relative; z-index: 1; transition: color 0.3s ease; }
.glass-switch button.active { background: transparent; box-shadow: none; }
.switch-thumb { position: absolute; top: 3px; bottom: 3px; left: 0; width: 0; border-radius: 999px; background: linear-gradient(135deg, rgba(255, 36, 36, 0.88), rgba(213, 0, 44, 0.84)); box-shadow: 0 4px 14px rgba(230, 0, 40, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.5); transition: transform 0.38s cubic-bezier(0.6, 0, 0.2, 1.4), width 0.38s ease; pointer-events: none; }
.share-chart-card { position: relative; overflow: hidden; }
.share-bar-fill { background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.5), rgba(255, 255, 255, 0.06) 55%, rgba(0, 0, 0, 0.05)); box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.65), inset 0 -1px 0 rgba(0, 0, 0, 0.06); transition: filter 0.25s ease, box-shadow 0.25s ease; }
.share-bar-fill:hover { filter: brightness(1.12); box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8), 0 0 0 1px rgba(255, 255, 255, 0.65), 0 6px 18px rgba(30, 30, 60, 0.25); }
#share-pie path, #share-pie circle { transition: filter 0.25s ease; }
#share-pie path:hover, #share-pie circle:hover { filter: brightness(1.16) drop-shadow(0 0 10px rgba(255, 255, 255, 0.75)) drop-shadow(0 4px 10px rgba(30, 30, 60, 0.3)); }
#share-avg-btn { border: 1px solid rgba(255, 255, 255, 0.65); border-radius: 999px; padding: 9px 18px; font-size: 13.5px; font-weight: 800; cursor: pointer; color: var(--text); background: linear-gradient(135deg, rgba(255, 255, 255, 0.55), rgba(255, 255, 255, 0.22)); -webkit-backdrop-filter: blur(14px) saturate(1.6); backdrop-filter: blur(14px) saturate(1.6); box-shadow: 0 6px 18px rgba(31, 38, 135, 0.12), inset 0 1px 0 rgba(255, 255, 255, 0.7); transition: background 0.3s ease, color 0.3s ease, box-shadow 0.3s ease; }
#share-avg-btn.avg-on { color: #ffffff; border-color: rgba(255, 255, 255, 0.55); background: linear-gradient(135deg, rgba(255, 36, 36, 0.88), rgba(213, 0, 44, 0.84)); box-shadow: 0 8px 22px rgba(230, 0, 40, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.55), inset 0 -8px 16px rgba(120, 0, 20, 0.25); text-shadow: 0 1px 2px rgba(90, 0, 10, 0.35); }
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
color: var(--gold-ink);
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
.table-wrap tbody tr { transition: transform 0.15s var(--ease); }
tbody tr:hover td { background: rgba(20,16,8,0.025); }
.table-wrap tbody tr:hover { transform: translateY(-1px); }
tr:last-child td { border-bottom: none; }
.verdict {
display: inline-block;
padding: 3px 11px;
border-radius: 999px;
font-weight: 700;
font-size: 12px;
}
.verdict.worth { background: var(--worth-dim); color: var(--worth); }
.verdict.speculative { background: var(--spec-dim); color: var(--spec); }
.verdict.avoid { background: var(--avoid-dim); color: var(--avoid); }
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
.copy-btn:hover { color: var(--gold-ink); border-color: var(--gold); }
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
background: linear-gradient(90deg, var(--panel-2) 25%, #e4e0d2 37%, var(--panel-2) 63%);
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
transition: transform 0.2s var(--ease), box-shadow 0.2s var(--ease), border-color 0.2s var(--ease);
}
.memo-card:hover {
transform: translateY(-3px);
box-shadow: var(--glow-red);
border-color: rgba(217,58,48,0.35);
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
transition: transform 0.2s var(--ease), box-shadow 0.2s var(--ease), border-color 0.2s var(--ease);
}
.trends-liquidity-card:hover {
transform: translateY(-3px);
box-shadow: var(--glow-gold);
border-color: rgba(232,178,61,0.45);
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
.reveal {
opacity: 0;
transform: translateY(16px);
transition: opacity 0.6s var(--ease), transform 0.6s var(--ease);
}
.reveal.is-visible { opacity: 1; transform: translateY(0); }
.pool-actions { display: flex; gap: 6px; margin-top: 6px; flex-wrap: wrap; }
.action-pill {
background: var(--panel-2);
border: 1px solid var(--border);
color: var(--muted);
border-radius: 999px;
padding: 3px 10px;
font-size: 11px;
font-weight: 600;
cursor: pointer;
transition: all 0.15s ease;
}
.action-pill:hover { color: var(--gold-ink); border-color: var(--gold); }
.action-pill.trends-pill:hover { color: var(--red-ink); border-color: var(--red); }
.pool-name-link { cursor: pointer; }
.pool-name-link:hover { color: var(--gold-ink); text-decoration: underline; }
.trends-chart-wrap { position: relative; }
.trends-chart-wrap svg { display: block; cursor: crosshair; }
.trends-tooltip {
position: absolute;
pointer-events: none;
background: var(--panel);
border: 1px solid var(--border);
border-radius: 8px;
padding: 8px 10px;
font-size: 12px;
box-shadow: var(--shadow);
opacity: 0;
transition: opacity 0.1s ease;
white-space: nowrap;
max-width: 240px;
z-index: 5;
color: var(--text);
}
.trends-tooltip.visible { opacity: 1; }
.trends-tooltip .tt-time {
color: var(--muted);
font-size: 10.5px;
text-transform: uppercase;
letter-spacing: 0.03em;
margin-bottom: 4px;
}
.trends-tooltip .tt-row { display: flex; align-items: center; gap: 6px; padding: 1px 0; }
.trends-tooltip .tt-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
.trends-legend-item { cursor: pointer; transition: opacity 0.15s ease; user-select: none; }
.trends-legend-item.is-hidden { opacity: 0.35; text-decoration: line-through; }
.trends-legend-item.is-active { font-weight: 700; }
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

/* ---------- token detail view ---------- */
.detail-header {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 18px;
  flex-wrap: wrap;
}
.detail-back-btn {
  background: var(--panel);
  border: 1px solid var(--border);
  color: var(--text);
  padding: 9px 16px;
  border-radius: 8px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: var(--shadow);
  transition: all 0.15s ease;
  flex-shrink: 0;
}
.detail-back-btn:hover { border-color: var(--gold); color: var(--gold-ink); }
.detail-header-main { min-width: 0; flex: 1; }
.detail-title-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.detail-token-name {
  font-family: 'Anton', sans-serif;
  font-size: 28px;
  margin: 0;
  color: var(--text);
  text-transform: uppercase;
  letter-spacing: 0.01em;
  overflow-wrap: anywhere;
}
.symbol-badge {
  background: var(--panel-2);
  border: 1px solid var(--border);
  color: var(--muted);
  padding: 3px 11px;
  border-radius: 999px;
  font-weight: 700;
  font-size: 12px;
  text-transform: uppercase;
}
.mode-badge {
  padding: 3px 11px;
  border-radius: 999px;
  font-weight: 700;
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  background: var(--panel-2);
  color: var(--muted);
}
.mode-badge.mode-live { background: var(--worth-dim); color: var(--worth); }
.mode-badge.mode-sample { background: var(--gold-dim); color: var(--gold-ink); }
#detail-error { color: var(--avoid); margin-bottom: 12px; font-size: 13px; }
.detail-stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}
.stat-card .value { font-size: 17px; }
.detail-main-grid {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 16px;
  margin-bottom: 18px;
  align-items: start;
}
@media (max-width: 900px) { .detail-main-grid { grid-template-columns: 1fr; } }
.detail-chart-card { padding: 16px; }
.detail-chart-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.pct-badge {
  padding: 4px 12px;
  border-radius: 999px;
  font-weight: 700;
  font-size: 13px;
  background: var(--panel-2);
  color: var(--muted);
}
.pct-badge.pct-up { background: var(--worth-dim); color: var(--worth); }
.pct-badge.pct-down { background: var(--avoid-dim); color: var(--avoid); }
.detail-scout-risk-card { padding: 16px; align-self: start; }
.detail-scout-risk-card .score-row { display: flex; align-items: center; gap: 10px; margin: 8px 0; }
.detail-pools-card { padding: 0; margin-top: 4px; }
.detail-pools-header { padding: 14px 16px 0; }
.detail-pools-header .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }
@media (max-width: 760px) {
.detail-header { flex-wrap: wrap; }
}
/* ---------- v2 polish: header panel, sticky tabs, buttons, summary ---------- */
html, body { overflow-x: hidden; }
body { max-width: 100vw; }
button { -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
button:focus { outline: none; }
button:active { outline: none; box-shadow: inset 0 2px 6px rgba(31, 41, 55, 0.18); }
button:focus-visible { outline: 2px solid rgba(107, 114, 128, 0.65); outline-offset: 2px; }
@media (hover: none) {
button.primary:hover, .ai-run-btn:hover, .hero-stat:hover, .like-btn:hover { transform: none; }
}
.hero-inner { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 20px; }
.hero-panel {
background: var(--panel);
border: 1px solid var(--border);
border-radius: 16px;
box-shadow: var(--shadow);
padding: 14px 16px;
-webkit-backdrop-filter: blur(14px) saturate(1.6);
backdrop-filter: blur(14px) saturate(1.6);
}
.hero-panel .hero-stats { margin-top: 0; }
.hero-source { display: flex; align-items: center; gap: 7px; margin-top: 10px; font-size: 12px; color: var(--muted); flex-wrap: wrap; }
.live-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--gold-ink); flex: none; }
.live-dot.live { background: #0f9d68; box-shadow: 0 0 0 3px rgba(15, 157, 104, 0.18); }
nav.tabs {
position: sticky;
top: 0;
z-index: 60;
background: rgba(246, 245, 241, 0.88);
-webkit-backdrop-filter: blur(14px) saturate(1.6);
backdrop-filter: blur(14px) saturate(1.6);
border-bottom: 1px solid var(--border);
padding: 12px 24px;
flex-wrap: wrap;
}
.pick-chip { display: inline-block; margin: 2px 4px 2px 0; padding: 2px 9px; border-radius: 999px; font-size: 10.5px; font-weight: 700; background: var(--panel-2); border: 1px solid var(--border); color: var(--muted); }
.summary-sections h4 { margin: 12px 0 4px; font-size: 13px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--gold-ink); }
.summary-sections p { margin: 0 0 6px; line-height: 1.55; }
.trend-up { color: var(--worth); font-weight: 700; }
.trend-down { color: var(--avoid); font-weight: 700; }
.trend-flat { color: var(--muted); font-weight: 700; }
@media (max-width: 760px) {
main { padding: 16px 12px 48px; }
.hero-inner { grid-template-columns: 1fr; padding: 26px 16px 20px; gap: 14px; }
.hero-panel { width: 100%; }
.hero-panel .hero-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.hero-stat { min-width: 0; padding: 8px 10px; }
.hero-stat .hero-stat-num { font-size: 18px; }
nav.tabs { padding: 10px 12px; gap: 6px; }
.toolbar { margin-bottom: 12px; gap: 8px; }
.table-wrap tbody tr { padding: 10px 12px 12px; }
}
@media (max-width: 560px) {
nav.tabs { display: grid; grid-template-columns: repeat(5, 1fr); }
nav.tabs button { padding: 9px 2px; font-size: 12.5px; min-height: 40px; }
}
@media (max-width: 340px) {
nav.tabs { grid-template-columns: repeat(3, 1fr); }
}

/* ---------- density, whole-row detail trigger, score breakdown, light play ---------- */
#tab-scout table { border-collapse: separate; border-spacing: 0; }
#scout-body tr { cursor: pointer; transition: transform 0.25s var(--ease), box-shadow 0.25s var(--ease); }
#scout-body tr:hover { position: relative; z-index: 2; transform: translateY(-2px); box-shadow: 0 18px 38px rgba(20,16,8,0.18), 0 4px 12px rgba(20,16,8,0.10); }
#tab-scout th, #tab-scout td { padding: 9px 12px; }
#tab-scout .reasons { margin: 4px 0 0; }
#tab-scout .reasons li { margin: 1px 0; line-height: 1.35; }
#tab-scout .addr-text { font-size: 11px; }
#trends-liquidity-strip { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 10px; }
.trends-liquidity-card { min-width: 0; padding: 10px 12px; }
.breakdown-chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; }
.bd-chip { font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 999px; background: var(--avoid-dim); color: var(--avoid); letter-spacing: 0.01em; }
.bd-chip.bd-ok { background: var(--worth-dim); color: var(--worth); }
.bd-list { margin-top: 10px; display: grid; gap: 6px; }
.bd-row { display: grid; grid-template-columns: 74px 1fr 34px; align-items: center; gap: 8px; font-size: 11px; }
.bd-row .bd-label { color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: 0.03em; }
.bd-track { height: 6px; border-radius: 999px; background: var(--panel-2); overflow: hidden; }
.bd-fill { height: 100%; border-radius: 999px; background: var(--red); }
.bd-row .bd-val { text-align: right; font-weight: 700; color: var(--avoid); }
.bd-row.bd-zero .bd-val { color: var(--worth); }
.memo-card, .stat-card, .trends-liquidity-card { position: relative; overflow: hidden; }
.memo-card::after, .stat-card::after, .trends-liquidity-card::after {
  content: ''; position: absolute; top: 0; bottom: 0; left: -80%; width: 55%;
  background: linear-gradient(105deg, transparent, rgba(255,255,255,0.55), transparent);
  transform: skewX(-18deg); transition: left 0.9s var(--ease); pointer-events: none;
}
.memo-card:hover::after, .stat-card:hover::after, .trends-liquidity-card:hover::after { left: 130%; }

/* ---------- scoring criteria + liquid glass ---------- */
.criteria-bar { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; border-radius: 12px; padding: 10px 14px; margin: 12px 0 14px; font-size: 13px; }
.criteria-bar .criteria-title { font-weight: 800; }
.criteria-bar label { display: inline-flex; gap: 6px; align-items: center; cursor: pointer; font-weight: 600; }
.criteria-bar input[type="checkbox"] { accent-color: var(--red); width: 16px; height: 16px; cursor: pointer; }
.criteria-note { font-size: 11.5px; }
.bd-row.bd-off { opacity: 0.38; }
.bd-chip.bd-off { background: var(--panel-2); color: var(--muted); }
body::before {
  background:
    radial-gradient(circle at 18% 12%, rgba(217,58,48,0.13), transparent 45%),
    radial-gradient(circle at 82% 88%, rgba(232,178,61,0.15), transparent 45%),
    radial-gradient(circle at 60% 40%, rgba(31,143,138,0.09), transparent 55%),
    radial-gradient(circle at 88% 8%, rgba(47,111,176,0.09), transparent 40%);
}
.table-wrap, .memo-card, .stat-card, .trends-liquidity-card, .hero-stat, .trends-tooltip, .criteria-bar {
  background: linear-gradient(135deg, rgba(255,255,255,0.62), rgba(255,255,255,0.38));
  -webkit-backdrop-filter: blur(18px) saturate(1.7);
  backdrop-filter: blur(18px) saturate(1.7);
  border: 1px solid rgba(255,255,255,0.65);
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.85), inset 0 -1px 0 rgba(255,255,255,0.25), 0 12px 32px rgba(20,16,8,0.10);
}
nav.tabs button, .filter-group button, .action-pill {
  background: rgba(255,255,255,0.45);
  -webkit-backdrop-filter: blur(12px) saturate(1.6);
  backdrop-filter: blur(12px) saturate(1.6);
  border: 1px solid rgba(255,255,255,0.6);
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.8), 0 4px 14px rgba(20,16,8,0.06);
}
input[type="text"], select.trends-select {
  background: rgba(255,255,255,0.5);
  -webkit-backdrop-filter: blur(12px) saturate(1.6);
  backdrop-filter: blur(12px) saturate(1.6);
  border: 1px solid rgba(255,255,255,0.6);
}
thead th { background: rgba(255,255,255,0.35); }

.agent-notes { margin-top: 12px; display: grid; gap: 5px; font-size: 12.5px; line-height: 1.5; background: rgba(255,255,255,0.4); border: 1px solid rgba(255,255,255,0.6); border-radius: 10px; padding: 10px 12px; }
.agent-notes-title { font-weight: 800; font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--gold-ink); }

.detail-agent-panel { padding: 16px; margin-top: 14px; }
.agent-panel-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.agent-steps { display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0 8px; }
.agent-step { font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px; background: var(--panel-2); color: var(--muted); }
.agent-step-ok { background: var(--worth-dim); color: var(--worth); }
.agent-step-unavailable { background: var(--avoid-dim); color: var(--avoid); }
.agent-step-sample { background: rgba(232,178,61,0.18); color: var(--gold-ink); }
.agent-step-fallback, .agent-step-partial { background: rgba(232,178,61,0.18); color: var(--gold-ink); }
.agent-meta { font-size: 12px; margin-bottom: 10px; }
.signals-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
@media (max-width: 760px) { .signals-grid { grid-template-columns: 1fr; } }
.sig-col h5 { margin: 0 0 6px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; }
.sig-col ul { margin: 0; padding-left: 16px; font-size: 12.5px; line-height: 1.5; }
.sig-risk { color: var(--avoid); }
.sig-pos { color: var(--worth); }
.sig-unk { color: var(--gold-ink); }
.agent-expl { margin-top: 12px; background: rgba(255,255,255,0.4); border: 1px solid rgba(255,255,255,0.6); border-radius: 10px; padding: 10px 12px; font-size: 13px; line-height: 1.55; }
.agent-expl-head { font-weight: 800; font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--gold-ink); margin-bottom: 6px; }
.agent-expl p { margin: 4px 0; }
.agent-error { color: var(--avoid); font-weight: 600; }
/* ---------- v3: glass + cursor light, top dock, filters, pager, share charts, edge dock, AI panel ---------- */
:root {
  --glass-bg: linear-gradient(135deg, rgba(255,255,255,0.66), rgba(255,255,255,0.32));
  --glass-border: rgba(255,255,255,0.72);
  --glass-blur: blur(20px) saturate(1.8);
  --glass-shadow: inset 0 1px 0 rgba(255,255,255,0.92), inset 0 -1px 0 rgba(255,255,255,0.28), 0 14px 36px rgba(20,16,8,0.10);
}
html { scrollbar-gutter: stable; }
.hero { background: radial-gradient(circle at 15% 0%, rgba(217,58,48,0.06), transparent 55%), radial-gradient(circle at 85% 10%, rgba(232,178,61,0.08), transparent 55%), rgba(246,245,241,0.42); }
.table-wrap, .memo-card, .stat-card, .trends-liquidity-card, .hero-stat, .criteria-bar, .hero-panel {
  background: var(--glass-bg);
  -webkit-backdrop-filter: var(--glass-blur);
  backdrop-filter: var(--glass-blur);
  border: 1px solid var(--glass-border);
  box-shadow: var(--glass-shadow);
}
.cursor-light, .cursor-spec { position: fixed; left: 0; top: 0; border-radius: 50%; pointer-events: none; opacity: 0; transition: opacity 0.5s ease; will-change: transform, opacity; }
.cursor-light { width: 640px; height: 640px; margin: -320px 0 0 -320px; z-index: -1; background: radial-gradient(circle, rgba(255,255,255,0.95) 0%, rgba(255,244,232,0.5) 30%, rgba(255,255,255,0) 66%); }
.cursor-spec { width: 280px; height: 280px; margin: -140px 0 0 -140px; z-index: 9990; mix-blend-mode: soft-light; background: radial-gradient(circle, rgba(255,255,255,0.8), rgba(255,255,255,0) 70%); }
.cursor-light.on { opacity: 1; }
.cursor-spec.on { opacity: 0.5; }
@media (hover: none), (pointer: coarse), (prefers-reduced-motion: reduce) { .cursor-light, .cursor-spec { display: none; } }
.top-dock { position: sticky; top: 0; z-index: 60; background: rgba(246,245,241,0.6); -webkit-backdrop-filter: blur(18px) saturate(1.7); backdrop-filter: blur(18px) saturate(1.7); border-bottom: 1px solid rgba(255,255,255,0.72); box-shadow: 0 8px 24px rgba(20,16,8,0.06); }
.top-dock nav.tabs { position: static; background: transparent; border-bottom: none; -webkit-backdrop-filter: none; backdrop-filter: none; padding-top: 6px; }
.import-bar { max-width: 1180px; margin: 0 auto; padding: 10px 24px 2px; }
.import-inner { display: flex; gap: 10px; align-items: center; padding: 5px 6px 5px 14px; border-radius: 999px; background: linear-gradient(135deg, rgba(139,92,246,0.14), rgba(255,255,255,0.55)); border: 1px solid rgba(139,92,246,0.32); box-shadow: inset 0 1px 0 rgba(255,255,255,0.8); }
.import-label { font-weight: 800; font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.05em; color: #5b21b6; flex: none; }
.import-inner input[type="text"] { flex: 1 1 240px; min-width: 0; width: auto; padding: 8px 14px; border-radius: 999px; font-size: 13px; }
.import-inner .ai-run-btn { flex: none; padding: 8px 16px; }
.import-status { flex: 0 1 340px; min-width: 0; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.filter-bar { display: flex; flex-wrap: wrap; gap: 8px 10px; align-items: center; margin: 10px 0; }
.filter-bar .filter-group { margin-left: 0; }
.filter-bar input[type="text"] { width: auto; flex: 1 1 200px; min-width: 0; padding: 8px 14px; border-radius: 999px; font-size: 13px; }
.filters-btn { display: inline-flex; align-items: center; gap: 7px; padding: 8px 14px; border-radius: 999px; border: 1px solid var(--glass-border); background: var(--glass-bg); -webkit-backdrop-filter: blur(12px) saturate(1.6); backdrop-filter: blur(12px) saturate(1.6); box-shadow: inset 0 1px 0 rgba(255,255,255,0.85), 0 4px 14px rgba(20,16,8,0.07); font-weight: 800; font-size: 12.5px; color: var(--text); cursor: pointer; }
.filters-btn svg { width: 15px; height: 15px; }
.filters-count { min-width: 18px; height: 18px; padding: 0 5px; border-radius: 999px; background: var(--red); color: #fff; font-size: 10.5px; display: inline-flex; align-items: center; justify-content: center; }
.filters-count:empty { display: none; }
.active-filters { display: flex; flex-wrap: wrap; gap: 6px; }
.af-chip { display: inline-flex; align-items: center; gap: 2px; font-size: 11px; font-weight: 700; padding: 3px 3px 3px 10px; border-radius: 999px; background: rgba(132,204,22,0.18); color: #3f6212; border: 1px solid rgba(101,163,13,0.3); }
.af-chip button { border: 0; background: transparent; cursor: pointer; font-size: 14px; line-height: 1; color: inherit; padding: 0 5px; }
.picker-hidden { display: block; width: 100%; font-size: 11.5px; margin-top: 4px; }
.modal-backdrop { position: fixed; inset: 0; z-index: 200; display: flex; align-items: center; justify-content: center; padding: 16px; background: rgba(28,27,24,0.26); -webkit-backdrop-filter: blur(6px); backdrop-filter: blur(6px); animation: v3FadeIn 0.2s ease; }
.modal-backdrop[hidden] { display: none; }
.modal-card { position: relative; width: min(980px, 100%); max-height: calc(100vh - 32px); overflow: auto; border-radius: 22px; padding: 22px 30px 0; background: linear-gradient(135deg, rgba(255,255,255,0.92), rgba(255,255,255,0.76)); -webkit-backdrop-filter: blur(24px) saturate(1.8); backdrop-filter: blur(24px) saturate(1.8); border: 1px solid rgba(255,255,255,0.85); box-shadow: 0 30px 80px rgba(20,16,8,0.25), inset 0 1px 0 #fff; animation: v3ModalIn 0.28s var(--ease); }
@keyframes v3ModalIn { from { opacity: 0; transform: translateY(10px) scale(0.98); } to { opacity: 1; transform: none; } }
@keyframes v3FadeIn { from { opacity: 0; } to { opacity: 1; } }
.modal-card h2 { margin: 8px 0 2px; font-size: 26px; font-weight: 800; }
.icon-btn { width: 36px; height: 36px; border-radius: 50%; border: 1px solid rgba(20,16,8,0.08); background: rgba(255,255,255,0.65); font-size: 22px; line-height: 1; cursor: pointer; color: var(--text); display: inline-flex; align-items: center; justify-content: center; flex: none; }
.f-sec { margin: 18px 0 0; }
.f-label { font-weight: 700; font-size: 14px; margin-bottom: 10px; }
.f-row { display: flex; flex-wrap: wrap; gap: 8px 10px; align-items: center; }
/* v3.1: Filters panel chips - one glass material (same recipe as .filters-btn / nav.tabs glass controls); base size/typography kept from the pre-v3.1 rule */
/* v3.2: Filters panel buttons are red frosted glass (user direction) */
.f-chip, .f-chip.quick { border: 1px solid rgba(248,113,113,0.5); background: linear-gradient(135deg, rgba(254,226,226,0.72), rgba(254,202,202,0.42)); -webkit-backdrop-filter: blur(12px) saturate(1.6); backdrop-filter: blur(12px) saturate(1.6); color: #991b1b; padding: 9px 16px; border-radius: 999px; font-weight: 700; font-size: 13.5px; cursor: pointer; transition: background 0.15s ease, color 0.15s ease; box-shadow: inset 0 1px 0 rgba(255,255,255,0.55), 0 2px 10px rgba(20,16,8,0.07); }
@media (hover:hover) {
.f-chip:hover { background: linear-gradient(135deg, rgba(254,202,202,0.85), rgba(252,165,165,0.5)); box-shadow: inset 0 1px 0 rgba(255,255,255,0.55), 0 2px 10px rgba(20,16,8,0.07); }
.f-chip.on:hover { background: linear-gradient(135deg, rgba(248,113,113,0.68), rgba(239,68,68,0.5)); }
}
.f-chip.on, .f-chip.quick.on { color: #7f1d1d; border-color: rgba(220,38,38,0.55); background: linear-gradient(135deg, rgba(248,113,113,0.6), rgba(239,68,68,0.42)); -webkit-backdrop-filter: blur(12px) saturate(1.6); backdrop-filter: blur(12px) saturate(1.6); box-shadow: inset 0 1px 0 rgba(255,255,255,0.55), 0 2px 10px rgba(20,16,8,0.07); }
/* press = the site's neutral inset shadow (same as global button:active); no outline, no blue */
.f-chip:active, .f-chip.on:active, .f-chip.quick.on:active { outline: none; box-shadow: inset 0 2px 6px rgba(31,27,16,0.18); }
.f-period { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 10px; }
.f-custom { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-top: 10px; font-size: 12.5px; font-weight: 600; }
.f-custom input { width: 150px; margin-left: 4px; padding: 8px 12px; border-radius: 10px; font-size: 13px; }
.f-note { font-size: 11.5px; color: var(--muted); margin: 6px 0 0; }
.filters-actions { position: sticky; bottom: 0; display: grid; grid-template-columns: 1fr 1.3fr; gap: 16px; padding: 18px 0 22px; margin-top: 18px; background: linear-gradient(180deg, rgba(255,255,255,0), rgba(255,255,255,0.94) 32%); }
.btn-ghost { padding: 13px; border-radius: 12px; border: 1.5px solid rgba(20,16,8,0.18); background: rgba(255,255,255,0.85); font-weight: 700; font-size: 15px; cursor: pointer; color: var(--text); }
.btn-apply { padding: 13px; border-radius: 12px; border: 0; background: linear-gradient(180deg, #2fa52f, #1f8a1f); color: #fff; font-weight: 800; font-size: 15px; cursor: pointer; box-shadow: 0 8px 20px rgba(31,138,31,0.3), inset 0 1px 0 rgba(255,255,255,0.35); }
/* v3.2: inside the Filters panel, Reset / Apply / close are red too (scoped - .btn-ghost is shared with other modals) */
.filters-actions .btn-ghost { border-color: rgba(248,113,113,0.55); background: rgba(254,226,226,0.7); color: #991b1b; }
.filters-actions .btn-apply { background: linear-gradient(180deg, #e05252, #c62828); box-shadow: 0 8px 20px rgba(198,40,40,0.3), inset 0 1px 0 rgba(255,255,255,0.35); }
.filters-card .modal-x { color: #b91c1c; }
.btn-danger { padding: 11px 18px; border-radius: 12px; border: 0; background: linear-gradient(135deg, rgba(255,36,36,0.92), rgba(200,0,40,0.9)); color: #fff; font-weight: 800; cursor: pointer; box-shadow: 0 8px 20px rgba(230,0,40,0.3); }
.confirm-card { width: min(440px, 100%); padding: 24px 24px 20px; }
.confirm-card h3 { margin: 0 0 8px; font-size: 19px; }
.confirm-card p { margin: 0; line-height: 1.55; font-size: 13.5px; color: var(--muted); }
.modal-actions { display: flex; gap: 10px; justify-content: flex-end; margin-top: 18px; }
.modal-actions .btn-ghost { padding: 11px 18px; font-size: 14px; }
.pager { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; justify-content: space-between; margin: 12px 0 4px; font-size: 12.5px; }
.pager:empty { display: none; }
.pg-pages, .pg-size { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.pg-size .muted { margin-right: 4px; }
.pg-btn { min-width: 32px; height: 32px; padding: 0 10px; border-radius: 999px; border: 1px solid rgba(255,255,255,0.72); background: rgba(255,255,255,0.5); -webkit-backdrop-filter: blur(10px); backdrop-filter: blur(10px); font-weight: 700; font-size: 12px; color: var(--muted); cursor: pointer; }
.pg-btn.on { background: var(--red); border-color: var(--red); color: #fff; }
.pg-btn:disabled { opacity: 0.4; cursor: default; }
.pg-size input { width: 76px; height: 32px; padding: 0 10px; border-radius: 999px; border: 1px solid var(--border); background: rgba(255,255,255,0.6); font-size: 12px; }
/* v5: Scout feed growth line (loaded count, loading, end-of-feed, retry note) */
.pg-feed { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; }
.pg-feed-end { font-size: 12px; font-weight: 700; color: var(--muted); }
.pg-feed-note { font-size: 12px; font-weight: 700; color: var(--red-ink); }
.pager[aria-busy="true"] .pg-feed-loading { font-weight: 700; }
.sub { font-size: 11px; margin-top: 2px; }
.chg-up { color: var(--worth); font-weight: 700; }
.chg-down { color: var(--avoid); font-weight: 700; }
tr.flash td { animation: v3RowFlash 1.6s ease; }
@keyframes v3RowFlash { 0%, 30% { background: rgba(139,92,246,0.22); } 100% { background: transparent; } }
.chart-picker { display: flex; flex-wrap: wrap; gap: 6px 8px; align-items: center; margin: 12px 0 0; }
.cp-label { font-size: 11px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin-right: 4px; }
.cp-chip { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 700; cursor: pointer; user-select: none; color: var(--muted); background: rgba(255,255,255,0.5); border: 1px solid rgba(255,255,255,0.72); }
.cp-chip input { accent-color: var(--red); margin: 0; }
.cp-chip.on { color: var(--text); background: rgba(255,255,255,0.88); box-shadow: 0 4px 12px rgba(20,16,8,0.08); }
.share-grid { gap: 12px; }
.share-chart-card { padding: 12px 14px 10px; min-width: 0; }
.chart-title { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; margin-bottom: 4px; font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.05em; color: var(--text); }
.chart-stat { font-weight: 600; text-transform: none; letter-spacing: 0; color: var(--muted); font-size: 11.5px; }
.share-bar-row { grid-template-columns: minmax(64px, 120px) minmax(0, 1fr) auto; margin: 6px 0; }
.share-bar-row > span:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.share-bar-track { cursor: crosshair; }
.share-bar-track.signed .share-zero { position: absolute; left: 50%; top: -3px; bottom: -3px; border-left: 1.5px solid rgba(20,16,8,0.35); }
.share-bar-track.signed .share-bar-fill { position: absolute; top: 0; }
#share-pie { display: block; max-height: 240px; }
.pie-legend-row { display: flex; align-items: center; gap: 6px; margin: 3px 0; font-size: 12px; cursor: default; }
.pie-legend-row .dot { width: 10px; height: 10px; border-radius: 3px; flex: none; }
.chart-tip { position: fixed; left: 0; top: 0; z-index: 300; pointer-events: none; display: flex; align-items: center; gap: 8px; padding: 7px 11px; border-radius: 10px; font-size: 12px; background: rgba(255,255,255,0.84); -webkit-backdrop-filter: blur(14px) saturate(1.7); backdrop-filter: blur(14px) saturate(1.7); border: 1px solid rgba(255,255,255,0.9); box-shadow: 0 10px 28px rgba(20,16,8,0.18); opacity: 0; transition: opacity 0.12s ease; will-change: transform, opacity; white-space: nowrap; max-width: 80vw; }
.chart-tip.show { opacity: 1; }
.chart-tip .tip-dot { width: 10px; height: 10px; border-radius: 3px; flex: none; box-shadow: 0 0 0 2px rgba(255,255,255,0.85); }
.chart-tip .tip-val { color: var(--muted); font-weight: 600; }
.summary-mode-panel { height: 150px; padding: 12px 14px; margin: 0 0 4px; overflow: hidden; }
.summary-pane { height: 100%; display: flex; flex-direction: column; gap: 8px; }
.summary-pane[hidden] { display: none; }
#summary-pane-auto { justify-content: center; }
.summary-topn { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
#summary-topn-group { margin-left: 0; align-items: center; }
#summary-topn-group input { width: 92px; padding: 6px 12px; border-radius: 999px; font-size: 12px; }
#summary-topn-group input.on { outline: 2px solid var(--gold); }
/* v6: Summary depth - basis line (pool count, end of feed, loading, retry note).
   Design invariant: no blue focus/press ring - keyboard focus on the custom box is the grey ring. */
#summary-topn-group input:focus { outline: none; }
#summary-topn-group input:focus-visible { outline: 2px solid rgba(107, 114, 128, 0.65); outline-offset: 2px; }
.summary-basis { min-height: 18px; margin: 0 2px 6px; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; font-size: 12px; }
.summary-basis .sb-end, .summary-basis .sb-loading { font-weight: 700; color: var(--muted); }
.summary-basis .sb-note { font-weight: 700; color: var(--red-ink); }
.summary-pool-list { flex: 1; min-height: 0; overflow: auto; display: flex; flex-wrap: wrap; align-content: flex-start; }
.summary-table { table-layout: fixed; }
.summary-table td { overflow-wrap: anywhere; }
.summary-table-wrap { min-height: 120px; transition: opacity 0.2s ease; }
.summary-table-wrap.is-loading { opacity: 0.55; }
.coin-cell { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; max-width: 100%; }
.like-btn.like-mini { width: 22px; height: 22px; flex: none; border-width: 1px; }
.like-btn.like-mini svg { width: 12px; height: 12px; }
.memo-card.is-stale { opacity: 0.6; }
.memo-card.is-stale::before { content: 'Generated for a previous selection - press Generate AI summary to refresh'; display: block; font-size: 11px; font-weight: 700; color: var(--gold-ink); margin-bottom: 6px; }
.infer-tag { font-size: 10px; padding: 2px 8px; border-radius: 999px; background: rgba(139,92,246,0.14); color: #5b21b6; text-transform: none; letter-spacing: 0; margin-left: 6px; vertical-align: middle; }
.driver-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 10px; margin: 10px 0; }
.driver-card { background: rgba(255,255,255,0.5); border: 1px solid rgba(255,255,255,0.75); border-radius: 12px; padding: 10px 12px; font-size: 12px; line-height: 1.5; min-width: 0; }
.driver-card h5 { margin: 0 0 4px; font-size: 13px; }
.driver-card ul { margin: 4px 0 0; padding-left: 16px; }
.ev-na { color: var(--muted); }
.ai-stamp { display: inline-block; font-size: 11px; font-weight: 700; color: var(--muted); background: rgba(255,255,255,0.6); border: 1px solid rgba(255,255,255,0.78); border-radius: 999px; padding: 2px 9px; font-variant-numeric: tabular-nums; }
.ai-stamp-row { margin: 8px 0 0; }
.edge-dock { position: fixed; right: 14px; bottom: 16px; z-index: 150; display: flex; flex-direction: column-reverse; gap: 10px; }
.edge-btn { position: relative; width: 46px; height: 46px; border-radius: 14px; border: 1px solid rgba(255,255,255,0.78); background: linear-gradient(135deg, rgba(238,238,242,0.8), rgba(212,212,220,0.55)); -webkit-backdrop-filter: blur(16px) saturate(1.6); backdrop-filter: blur(16px) saturate(1.6); box-shadow: 0 10px 24px rgba(20,16,8,0.16), inset 0 1px 0 rgba(255,255,255,0.92); color: #3c3c46; display: flex; align-items: center; justify-content: center; cursor: pointer; transition: transform 0.15s ease, box-shadow 0.15s ease; }
.edge-btn svg { width: 20px; height: 20px; }
.edge-btn:hover { transform: translateY(-1px); box-shadow: 0 14px 30px rgba(20,16,8,0.2), inset 0 1px 0 #fff; }
.edge-btn::after { content: attr(data-label); position: absolute; right: calc(100% + 10px); top: 50%; transform: translate(6px, -50%); opacity: 0; pointer-events: none; white-space: nowrap; font-size: 12px; font-weight: 700; padding: 6px 10px; border-radius: 8px; background: rgba(28,27,24,0.86); color: #fff; transition: opacity 0.15s ease, transform 0.15s ease; }
.edge-btn:hover::after, .edge-btn:focus-visible::after { opacity: 1; transform: translate(0, -50%); }
.edge-badge { position: absolute; top: -5px; right: -5px; min-width: 18px; height: 18px; padding: 0 5px; border-radius: 999px; background: var(--red); color: #fff; font-size: 10.5px; font-weight: 800; display: flex; align-items: center; justify-content: center; }
.edge-badge[hidden] { display: none; }
.ai-overlay { position: fixed; inset: 0; z-index: 180; background: rgba(238,238,244,0.3); -webkit-backdrop-filter: blur(7px) saturate(1.2); backdrop-filter: blur(7px) saturate(1.2); opacity: 0; visibility: hidden; transition: opacity 0.4s ease, visibility 0s linear 0.4s; }
.ai-overlay.open { opacity: 1; visibility: visible; transition: opacity 0.4s ease, visibility 0s; }
.ai-panel { position: fixed; top: 0; right: 0; bottom: 0; z-index: 190; width: 50vw; display: flex; flex-direction: column; background: linear-gradient(160deg, rgba(255,255,255,0.93), rgba(250,249,245,0.86)); -webkit-backdrop-filter: blur(22px) saturate(1.7); backdrop-filter: blur(22px) saturate(1.7); border-left: 1px solid rgba(255,255,255,0.88); box-shadow: -24px 0 60px rgba(20,16,8,0.18); transform: translateX(100%); visibility: hidden; transition: transform 0.45s var(--ease), visibility 0s linear 0.45s; }
.ai-panel.open { transform: translateX(0); visibility: visible; transition: transform 0.45s var(--ease), visibility 0s; }
.ai-panel-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 18px 20px 8px; }
.ai-panel-head h3 { margin: 0; font-size: 20px; }
.ai-panel-tools { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; padding: 6px 20px 12px; border-bottom: 1px solid rgba(20,16,8,0.08); }
.ai-panel-tools label { display: inline-flex; gap: 6px; align-items: center; font-weight: 700; font-size: 13px; cursor: pointer; }
.ai-panel-tools input { accent-color: var(--red); width: 16px; height: 16px; }
.ai-panel-tools .ai-run-btn { margin-left: auto; }
.ai-panel-list { flex: 1; overflow: auto; padding: 12px 20px 24px; display: flex; flex-direction: column; gap: 10px; }
.ai-item { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 10px; padding: 12px 14px; border-radius: 14px; background: rgba(255,255,255,0.64); border: 1px solid rgba(255,255,255,0.88); box-shadow: 0 6px 18px rgba(20,16,8,0.06); }
.ai-item > input { margin-top: 3px; accent-color: var(--red); width: 16px; height: 16px; }
.ai-item-head { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 12px; }
.ai-src { font-weight: 800; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.05em; padding: 2px 8px; border-radius: 999px; background: rgba(232,70,63,0.12); color: var(--red-ink); }
.ai-src.src-trends { background: rgba(47,111,176,0.12); color: #24578c; }
.ai-src.src-share { background: rgba(15,157,104,0.12); color: #0b7a51; }
.ai-src.src-summary { background: rgba(139,92,246,0.14); color: #5b21b6; }
.ai-src.src-sample { background: var(--gold-dim); color: var(--gold-ink); }
.ai-item-title { font-weight: 700; font-size: 13px; margin: 4px 0 2px; overflow-wrap: anywhere; }
.ai-item pre { white-space: pre-wrap; overflow-wrap: anywhere; font-family: inherit; font-size: 12px; line-height: 1.5; color: var(--text); margin: 6px 0 0; max-height: 7.5em; overflow: hidden; }
.ai-item.expanded pre { max-height: none; }
.ai-more { border: 0; background: transparent; color: var(--gold-ink); font-weight: 700; font-size: 12px; cursor: pointer; padding: 4px 0 0; }
.ai-empty { text-align: center; color: var(--muted); padding: 40px 10px; line-height: 1.6; }
body.no-scroll { overflow: hidden; }
.toast { position: fixed; left: 50%; top: 14px; z-index: 400; transform: translate(-50%, -16px); opacity: 0; pointer-events: none; padding: 10px 16px; border-radius: 12px; font-size: 13px; font-weight: 700; background: rgba(28,27,24,0.88); color: #fff; box-shadow: 0 12px 30px rgba(20,16,8,0.25); transition: opacity 0.25s ease, transform 0.25s var(--ease); max-width: calc(100vw - 24px); }
.toast.show { opacity: 1; transform: translate(-50%, 0); }
.toast.ok { background: rgba(15,120,80,0.94); }
.toast.err { background: rgba(190,40,40,0.94); }
@media (max-width: 900px) { .ai-panel { width: 88vw; } }
@media (max-width: 760px) {
  main { padding-bottom: 110px; }
  .import-status { display: none; }
  .edge-dock { right: 8px; bottom: 10px; gap: 8px; }
  .edge-btn { width: 42px; height: 42px; }
  .summary-mode-panel { height: 236px; }  /* v6: room for the Top 100/150/200 presets */
}
@media (max-width: 560px) {
  .import-bar { padding: 8px 12px 0; }
  .import-inner { padding: 4px 4px 4px 10px; gap: 6px; }
  .import-label { display: none; }
  .import-inner input[type="text"] { flex-basis: 120px; padding: 7px 10px; }
  .modal-backdrop { padding: 8px; align-items: flex-end; }
  .modal-card { padding: 16px 16px 0; border-radius: 18px; max-height: calc(100vh - 16px); }
  .modal-card h2 { font-size: 22px; }
  .f-chip { padding: 8px 12px; font-size: 12.5px; }
  .f-custom input { width: 120px; }
  .filters-actions { grid-template-columns: 1fr 1fr; gap: 10px; }
  .pager { justify-content: center; }
  .chart-tip { white-space: normal; }
  .ai-panel-head, .ai-panel-tools, .ai-panel-list { padding-left: 14px; padding-right: 14px; }
}
/* ---------- v4: Sentinel tab (scoped to #tab-sentinel + its tab button; other tabs untouched) ---------- */
#tab-btn-sentinel { position: relative; }
.sentinel-tab-badge { display: inline-flex; align-items: center; justify-content: center; min-width: 18px; height: 18px; padding: 0 5px; margin-left: 6px; border-radius: 999px; background: var(--red); color: #fff; font-size: 10.5px; font-weight: 800; line-height: 1; vertical-align: 1px; }
.sentinel-tab-badge[hidden] { display: none; }
nav.tabs button.active .sentinel-tab-badge { background: #fff8f6; color: var(--red-ink); }
@media (max-width: 560px) { nav.tabs { grid-template-columns: repeat(3, 1fr); } }
#tab-sentinel .sn-note { display: flex; gap: 10px; align-items: flex-start; margin: 0 0 14px; padding: 11px 14px; border-radius: 14px; font-size: 13px; line-height: 1.5; color: var(--text); background: linear-gradient(135deg, rgba(232,178,61,0.20), rgba(255,255,255,0.5)); border: 1px solid rgba(232,178,61,0.45); -webkit-backdrop-filter: blur(14px) saturate(1.6); backdrop-filter: blur(14px) saturate(1.6); box-shadow: inset 0 1px 0 rgba(255,255,255,0.8); }
#tab-sentinel .sn-note strong { color: var(--gold-ink); }
#tab-sentinel .sn-grid { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr); gap: 0 14px; align-items: start; }
#tab-sentinel .sn-scroll { overflow-x: auto; margin: 0 -16px -14px; }
#tab-sentinel .sn-scroll table { min-width: 860px; }
@media (max-width: 760px) { #tab-sentinel .sn-scroll { margin: 0; } #tab-sentinel .sn-scroll table { min-width: 0; } }
@media (max-width: 980px) { #tab-sentinel .sn-grid { grid-template-columns: 1fr; } }
#tab-sentinel .sn-card { padding: 14px 16px; margin-bottom: 14px; min-width: 0; }
#tab-sentinel .sn-card-head { display: flex; flex-wrap: wrap; gap: 8px 10px; align-items: center; justify-content: space-between; margin-bottom: 10px; }
#tab-sentinel .sn-card-head h3 { margin: 0; font-size: 13px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.05em; color: var(--text); }
#tab-sentinel .sn-add { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
#tab-sentinel .sn-add input[type="text"] { flex: 1 1 260px; width: auto; min-width: 0; padding: 8px 14px; border-radius: 999px; font-size: 13px; }
#tab-sentinel .sn-liked { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 4px 0 10px; font-size: 12px; }
#tab-sentinel .sn-liked .action-pill[disabled] { opacity: 0.5; cursor: default; }
#tab-sentinel .sn-controls { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; }
#tab-sentinel .sn-toggle { display: inline-flex; gap: 6px; align-items: center; font-weight: 700; font-size: 12.5px; cursor: pointer; }
#tab-sentinel .sn-toggle input { accent-color: var(--red); width: 16px; height: 16px; margin: 0; }
#tab-sentinel select.sn-select { background: rgba(255,255,255,0.5); -webkit-backdrop-filter: blur(12px) saturate(1.6); backdrop-filter: blur(12px) saturate(1.6); border: 1px solid rgba(255,255,255,0.6); color: var(--text); padding: 7px 12px; border-radius: 999px; font-size: 12.5px; font-weight: 600; }
/* design invariant: no blue focus/press outline - press = neutral inset shadow, keyboard focus = grey ring */
#tab-sentinel select:focus, #tab-sentinel input[type="checkbox"]:focus { outline: none; }
#tab-sentinel select:focus-visible, #tab-sentinel input[type="checkbox"]:focus-visible { outline: 2px solid rgba(107, 114, 128, 0.65); outline-offset: 2px; }
#tab-sentinel select:active { box-shadow: inset 0 2px 6px rgba(31, 41, 55, 0.18); }
#tab-sentinel .sn-table td { vertical-align: top; }
#tab-sentinel .sn-table .sn-val { font-weight: 700; font-variant-numeric: tabular-nums; }
#tab-sentinel .sn-src { display: block; margin-top: 2px; font-size: 10.5px; color: var(--muted); overflow-wrap: anywhere; }
#tab-sentinel .sn-src.sn-na { color: var(--gold-ink); }
#tab-sentinel .sn-row-actions { display: flex; flex-wrap: wrap; gap: 5px; }
#tab-sentinel .sn-err { color: var(--avoid); font-size: 11.5px; font-weight: 600; margin-top: 3px; }
#tab-sentinel .sn-alerts { display: flex; flex-direction: column; gap: 10px; max-height: 760px; overflow: auto; }
#tab-sentinel .sn-alert { padding: 11px 13px; border-radius: 14px; background: rgba(255,255,255,0.6); border: 1px solid rgba(255,255,255,0.85); box-shadow: inset 3px 0 0 var(--muted), 0 6px 18px rgba(20,16,8,0.06); font-size: 12.5px; line-height: 1.5; }
#tab-sentinel .sn-alert.sev-warning { box-shadow: inset 3px 0 0 var(--gold), 0 6px 18px rgba(20,16,8,0.06); }
#tab-sentinel .sn-alert.sev-critical { box-shadow: inset 3px 0 0 var(--red), 0 6px 18px rgba(20,16,8,0.06); background: linear-gradient(135deg, rgba(254,226,226,0.55), rgba(255,255,255,0.6)); }
#tab-sentinel .sn-alert.unread { border-color: rgba(232,70,63,0.45); }
#tab-sentinel .sn-alert-head { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 4px; }
#tab-sentinel .sn-sev { font-weight: 800; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.05em; padding: 2px 8px; border-radius: 999px; background: var(--panel-2); color: var(--muted); }
#tab-sentinel .sn-sev.sev-warning { background: var(--gold-dim); color: var(--gold-ink); }
#tab-sentinel .sn-sev.sev-critical { background: var(--avoid-dim); color: var(--avoid); }
#tab-sentinel .sn-text { white-space: pre-line; margin: 4px 0 6px; overflow-wrap: anywhere; }
#tab-sentinel .sn-evidence { margin: 4px 0 0; padding-left: 16px; font-size: 11.5px; }
#tab-sentinel .sn-evidence li { margin: 1px 0; overflow-wrap: anywhere; }
#tab-sentinel .sn-evidence .sn-ep { color: var(--muted); }
#tab-sentinel .sn-rules td, #tab-sentinel .sn-rules th { font-size: 12px; padding: 8px 10px; }
#tab-sentinel .sn-delivery { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 6px 0; }
#tab-sentinel .sn-delivery input[type="text"] { flex: 1 1 280px; width: auto; min-width: 0; padding: 8px 14px; border-radius: 999px; font-size: 12.5px; }
#tab-sentinel .sn-empty { color: var(--muted); text-align: center; padding: 22px 10px; font-size: 13px; line-height: 1.6; }
/* P1: Sentinel alert investigation section (glass card inside the alert card).
   Design invariant: no blue focus/press outline - press = neutral inset shadow, keyboard focus = grey ring. */
#tab-sentinel .sn-inv { margin-top: 8px; padding: 9px 11px; border-radius: 12px; background: rgba(255,255,255,0.5); border: 1px solid rgba(255,255,255,0.85); box-shadow: inset 0 1px 0 rgba(255,255,255,0.7); }
#tab-sentinel .sn-inv-head { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 12px; }
#tab-sentinel .sn-inv-head .sn-row-actions { margin-left: auto; }
#tab-sentinel .sn-inv-sec { margin: 7px 0 0; }
#tab-sentinel .sn-inv-sec h5 { margin: 0 0 2px; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }
#tab-sentinel .sn-inv-sec p { margin: 0; white-space: pre-line; overflow-wrap: anywhere; font-size: 12px; }
#tab-sentinel .sn-inv-note { margin-top: 6px; font-size: 11.5px; color: var(--muted); overflow-wrap: anywhere; }
#tab-sentinel .sn-inv-loading { display: flex; gap: 8px; align-items: center; margin-top: 6px; font-size: 12px; color: var(--muted); }
#tab-sentinel .sn-inv-pulse { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--gold); animation: snInvPulse 1.1s ease-in-out infinite; }
@keyframes snInvPulse { 0%, 100% { opacity: 0.3; transform: scale(0.8); } 50% { opacity: 1; transform: scale(1.1); } }
@media (prefers-reduced-motion: reduce) { #tab-sentinel .sn-inv-pulse { animation: none; } }
#tab-sentinel .sn-inv .action-pill:focus { outline: none; }
#tab-sentinel .sn-inv .action-pill:focus-visible { outline: 2px solid rgba(107, 114, 128, 0.65); outline-offset: 2px; }
#tab-sentinel .sn-inv .action-pill:active { outline: none; box-shadow: inset 0 2px 6px rgba(31, 41, 55, 0.18); }
/* P3: holder concentration methodology block in the Research Agent report */
.agent-holders { margin: 12px 0; padding: 10px 12px; border-radius: 12px; background: rgba(255,255,255,0.5); border: 1px solid rgba(255,255,255,0.85); font-size: 12.5px; }
.agent-holders-head { font-weight: 700; margin-bottom: 6px; }
.agent-holders .hm-row { display: flex; justify-content: space-between; gap: 12px; padding: 3px 0; border-bottom: 1px dashed rgba(31,27,16,0.1); }
.agent-holders .hm-val { font-weight: 600; text-align: right; overflow-wrap: anywhere; }
.agent-holders .hm-src { color: var(--muted); font-size: 11px; font-weight: 400; }
.agent-holders .hm-note { margin: 6px 0 0; color: var(--muted); font-size: 12px; line-height: 1.5; }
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
<path d="M25,72 C16,44 50,16 88,15 C128,14 158,27 163,54" fill="none" stroke="#e8463f" stroke-width="6" stroke-linecap="round" fill-opacity="0"/>
</svg>
<span class="word-pool">Tail</span><span class="word-scout">Lens</span>
</span>
<svg class="underline-stroke" viewBox="0 0 440 34" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<path d="M4,18 C70,30 150,6 220,16 C290,26 370,6 436,18" fill="none" stroke="#e8b23d" stroke-width="8" stroke-linecap="round" fill-opacity="0"/>
</svg>
</h1>
<p class="hero-tagline">Discover, Investigate, Monitor &mdash; one evidence-grounded research lifecycle for Solana tokens.</p>
</div>
<div class="hero-panel">
<div class="hero-stats" id="hero-stats">
<div class="hero-stat"><div class="hero-stat-num" id="hero-stat-pools">0</div><div class="hero-stat-label">Pools scouted</div></div>
<div class="hero-stat"><div class="hero-stat-num" id="hero-stat-worth">0</div><div class="hero-stat-label">Lower risk signals</div></div>
<div class="hero-stat"><div class="hero-stat-num" id="hero-stat-mode">—</div><div class="hero-stat-label">Data mode</div></div>
</div>
<div class="hero-source"><span class="live-dot" id="hero-mode-dot"></span><span>Data: CoinGecko (onchain, network: solana)</span><span id="hero-updated"></span></div>
</div>
</div>
</div>
<div id="sample-banner">SAMPLE DATA — add a CoinGecko API key for live data</div>
<div class="top-dock" id="top-dock">
<div class="import-bar" id="import-panel">
<div class="import-inner">
<span class="import-label">Import</span>
<input type="text" id="import-address" placeholder="Paste any Solana token address (contract address) to import it" aria-label="Solana token address to import" onkeydown="if (event.key === 'Enter') importCoin()">
<button class="ai-run-btn" type="button" id="import-btn" onclick="importCoin()">Import</button>
<span class="muted import-status" id="import-status" aria-live="polite">Imported coins are marked in violet and stay saved in this browser.</span>
</div>
</div>
<nav class="tabs">
<button id="tab-btn-scout" class="active" onclick="showTab('scout')">Scout</button>
<button id="tab-btn-diligence" onclick="showTab('diligence')">Diligence</button>
<button id="tab-btn-trends" onclick="showTab('trends')">Trends</button>
<button id="tab-btn-share" onclick="showTab('share')">Share</button>
<button id="tab-btn-summary" onclick="showTab('summary')">Summary</button>
<button id="tab-btn-sentinel" onclick="showTab('sentinel')">Sentinel<span class="sentinel-tab-badge" id="sentinel-tab-badge" hidden>0</span></button>
</nav>
</div>
<main>
<div class="page" style="padding:0;">
<section id="tab-scout" class="tab-content active">
<div class="toolbar">
<button class="primary" onclick="loadScout()">Refresh daily brief</button>
<span class="muted" id="scout-status">Loading…</span>
</div>
<div class="criteria-bar" id="criteria-bar">
<span class="criteria-title">Scoring criteria</span>
<label><input type="checkbox" data-crit="liquidity" checked onchange="toggleCriterion(this)"> Liquidity</label>
<label><input type="checkbox" data-crit="age" checked onchange="toggleCriterion(this)"> Age</label>
<label><input type="checkbox" data-crit="volume" checked onchange="toggleCriterion(this)"> Volume</label>
<label><input type="checkbox" data-crit="activity" checked onchange="toggleCriterion(this)"> Activity</label>
<label><input type="checkbox" data-crit="data" checked onchange="toggleCriterion(this)"> Data</label>
<span class="muted criteria-note">Untick a factor to exclude it from the score — default is all on, the current criteria. Scores summarise observed risk signals from public market data — not investment advice.</span>
</div>
<div class="filter-bar" data-page="scout">
<button class="filters-btn" type="button" onclick="openFilters()" aria-haspopup="dialog"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h18l-7 8.5V19l-4 2v-7.5z"/></svg>Filters<span class="filters-count"></span></button>
<div class="filter-group src-switch" data-page="scout" role="group" aria-label="Coin source"><button class="active" type="button" onclick="setSource('scout','all',this)">All</button><button type="button" onclick="setSource('scout','imported',this)">Imported</button><button type="button" onclick="setSource('scout','liked',this)">Liked</button></div>
<input type="text" id="scout-search" placeholder="Search by coin name or symbol..." aria-label="Search coins" oninput="onScoutSearch(this.value)">
<div class="active-filters"></div>
</div>
<div class="table-wrap reveal">
<table>
<thead>
<tr>
<th>Pool</th>
<th class="sortable" onclick="sortScout('score')">Score <span class="sort-icon" id="sort-icon-score"></span></th>
<th>Verdict</th>
<th class="sortable" onclick="sortScout('liquidity')">Liquidity <span class="sort-icon" id="sort-icon-liquidity"></span></th>
<th class="sortable" onclick="sortScout('mcap')">MC / FDV <span class="sort-icon" id="sort-icon-mcap"></span></th>
<th class="sortable" onclick="sortScout('age')">Age <span class="sort-icon" id="sort-icon-age"></span></th>
<th class="sortable" onclick="sortScout('volume')">24h Volume <span class="sort-icon" id="sort-icon-volume"></span></th>
<th class="sortable" onclick="sortScout('change')">24h % <span class="sort-icon" id="sort-icon-change"></span></th>
<th>24h Txns</th>
<th>Source</th>
</tr>
</thead>
<tbody id="scout-body"></tbody>
</table>
</div>
<div class="pager" id="scout-pager"></div>
</section>
<section id="tab-diligence" class="tab-content">
<div class="toolbar">
<input type="text" id="token-address" placeholder="Paste a Solana token address…">
<button class="primary" onclick="loadDiligence()">Run due diligence</button>
</div>
<p class="muted">No live key handy? Try a sample token — known samples are labelled SAMPLE in the memo below.</p>
<div id="diligence-error"></div>
<div id="diligence-body" class="reveal"></div>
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
<button class="ai-run-btn" id="trends-compare-btn" onclick="loadTrends()">Compare</button>
<button class="ai-run-btn" id="trends-ai-btn" type="button" onclick="runTrendsAI()">Run AI investigation</button>
<span class="muted" id="trends-status">Pick up to 8 pools, then Compare.</span>
</div>
<div class="table-wrap trends-pool-picker reveal" id="trends-pool-picker-wrap">
<div class="trends-pool-picker-header">
<span class="label">Select pools (max 8)</span>
<button class="copy-btn" type="button" onclick="toggleAllTrendsPools()">Select all</button>
</div>
<div class="filter-bar" data-page="trends">
<button class="filters-btn" type="button" onclick="openFilters()" aria-haspopup="dialog"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h18l-7 8.5V19l-4 2v-7.5z"/></svg>Filters<span class="filters-count"></span></button>
<div class="filter-group src-switch" data-page="trends" role="group" aria-label="Coin source"><button class="active" type="button" onclick="setSource('trends','all',this)">All</button><button type="button" onclick="setSource('trends','imported',this)">Imported</button><button type="button" onclick="setSource('trends','liked',this)">Liked</button></div>
<div class="active-filters"></div>
</div>
<div id="trends-pool-list" class="muted">Load the Scout tab first to populate pools.</div>
</div>
<div id="trends-liquidity-strip" class="reveal"></div>
<div class="table-wrap trends-chart-card reveal">
<div class="trends-chart-wrap" id="trends-chart-wrap">
<svg id="trends-chart" width="100%" height="320" viewBox="0 0 960 320" preserveAspectRatio="none"></svg>
<div class="trends-tooltip" id="trends-tooltip"></div>
</div>
</div>
<div id="trends-chart-legend"></div>
<div class="table-wrap trends-table-card reveal">
<table>
<thead>
<tr><th>Pool</th><th class="sortable-th" id="th-sort-start" onclick="onTrendsHeaderSort('start')">Start</th><th class="sortable-th" id="th-sort-end" onclick="onTrendsHeaderSort('end')">End</th><th class="sortable-th" id="th-sort-change" onclick="onTrendsHeaderSort('change')">% Change<span class="sort-arrow">∨</span></th><th class="sortable-th" id="th-sort-high" onclick="onTrendsHeaderSort('high')">High</th><th class="sortable-th" id="th-sort-low" onclick="onTrendsHeaderSort('low')">Low</th><th>Source</th></tr>
</thead>
<tbody id="trends-table-body"></tbody>
</table>
</div>
<div class="memo-card wide reveal" id="trends-insights">
<div class="label">What this suggests</div>
<ul id="trends-insights-list"><li>Pick one or more pools and hit Compare to see observations here.</li></ul>
</div>
<div class="memo-card wide reveal" id="trends-ai-card" style="display:none">
<div class="label">AI investigation <span class="muted" id="trends-ai-source"></span></div>
<div id="trends-ai-output"></div>
</div>
</section>
<section id="tab-share" class="tab-content">
<div class="toolbar">
<span class="label" style="font-size:15px;color:var(--text);text-transform:none;letter-spacing:0;">Market Share &amp; Compare</span>
<div class="glass-switch" role="group" aria-label="Share metric">
<span class="switch-thumb" id="share-switch-thumb"></span>
<button id="share-mode-share" class="active" type="button" onclick="setShareMetric('share')">Market share</button>
<button id="share-mode-price" type="button" onclick="setShareMetric('price')">Value (price)</button>
</div>
<button type="button" id="share-avg-btn" class="avg-on" onclick="toggleShareAverage()">Market average: On</button>
<button class="ai-run-btn" type="button" onclick="renderShare()">Compare</button>
<button class="ai-run-btn" type="button" id="share-ai-btn" onclick="runShareAI()">Run AI investigation</button>
<span class="muted glass-note" id="share-status">Pick coins below — the same selection as Trends.</span>
</div>
<div class="table-wrap trends-pool-picker reveal">
<div class="trends-pool-picker-header">
<span class="label glass-note">Select coins (max 8, shared with Trends)</span>
</div>
<div class="filter-bar" data-page="share">
<button class="filters-btn" type="button" onclick="openFilters()" aria-haspopup="dialog"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h18l-7 8.5V19l-4 2v-7.5z"/></svg>Filters<span class="filters-count"></span></button>
<div class="filter-group src-switch" data-page="share" role="group" aria-label="Coin source"><button class="active" type="button" onclick="setSource('share','all',this)">All</button><button type="button" onclick="setSource('share','imported',this)">Imported</button><button type="button" onclick="setSource('share','liked',this)">Liked</button></div>
<div class="active-filters"></div>
</div>
<div id="share-pool-list" class="muted">Load the Scout tab first to populate coins.</div>
</div>
<div class="chart-picker" id="share-chart-picker" role="group" aria-label="Charts to show"></div>
<div class="share-grid" id="share-grid"></div>
<div class="memo-card wide reveal" id="share-ai-card" style="display:none">
<div class="label">AI investigation <span class="muted" id="share-ai-source"></span></div>
<div id="share-ai-output"></div>
</div>
</section>
<section id="tab-summary" class="tab-content">
<div class="toolbar">
<span class="label" style="font-size:15px;color:var(--text);text-transform:none;letter-spacing:0;">AI Summary</span>
<div class="filter-group" id="summary-mode-group">
<button class="active" type="button" data-smode="auto" onclick="setSummaryMode('auto', this)">Top outstanding</button>
<button type="button" data-smode="custom" onclick="setSummaryMode('custom', this)">My picks</button>
</div>
<button class="ai-run-btn" id="summary-ai-btn" type="button" onclick="generateSummary()">Generate AI summary</button>
<span class="muted" id="summary-status">Stats for the most outstanding coins in the current feed.</span>
</div>
<div class="table-wrap summary-mode-panel" id="summary-mode-panel">
<div class="summary-pane" id="summary-pane-auto">
<div class="summary-topn"><span class="label" style="font-weight:800;">How many coins</span><div class="filter-group" id="summary-topn-group"></div></div>
<span class="muted">Ranked round-robin across the biggest 24h gainers and decliners, highest 24h volume, highest liquidity and highest Scout score in the current feed. OHLCV trends load for the first 10.</span>
</div>
<div class="summary-pane" id="summary-pane-custom" hidden>
<div class="trends-pool-picker-header" style="margin:0;"><span class="label">Select coins (max 50)</span><span class="muted" id="summary-pick-count"></span></div>
<div id="summary-pool-list" class="summary-pool-list muted">Load the Scout tab first to populate coins.</div>
</div>
</div>
<div class="filter-bar" data-page="summary">
<button class="filters-btn" type="button" onclick="openFilters()" aria-haspopup="dialog"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h18l-7 8.5V19l-4 2v-7.5z"/></svg>Filters<span class="filters-count"></span></button>
<div class="filter-group src-switch" data-page="summary" role="group" aria-label="Coin source"><button class="active" type="button" onclick="setSource('summary','all',this)">All</button><button type="button" onclick="setSource('summary','imported',this)">Imported</button><button type="button" onclick="setSource('summary','liked',this)">Liked</button></div>
<div class="active-filters"></div>
</div>
<div class="summary-basis" id="summary-basis" aria-live="polite"></div>
<div class="table-wrap summary-table-wrap" id="summary-stats">
<table class="summary-table">
<colgroup><col style="width:22%"><col style="width:9%"><col style="width:8%"><col style="width:10%"><col style="width:10%"><col style="width:7%"><col style="width:16%"><col style="width:9%"><col style="width:9%"></colgroup>
<thead><tr><th>Coin</th><th>Price</th><th>24h</th><th>24h Volume</th><th>Liquidity</th><th>Age</th><th>Score / Verdict</th><th>Trend 24H</th><th>Trend 7D</th></tr></thead>
<tbody id="summary-body"><tr class="empty-row"><td colspan="9" class="empty-state">Loading stats…</td></tr></tbody>
</table>
</div>
<div class="pager" id="summary-pager"></div>
<div class="memo-card wide reveal" id="summary-ai-card" style="display:none">
<div class="label">AI summary <span class="muted" id="summary-ai-source"></span></div>
<div id="summary-ai-output"></div>
</div>
<p class="muted" id="summary-notes" style="white-space:pre-line;"></p>
</section>
<section id="tab-sentinel" class="tab-content">
<div class="toolbar">
<span class="label" style="font-size:15px;color:var(--text);text-transform:none;letter-spacing:0;">Sentinel</span>
<button class="ai-run-btn" type="button" id="sentinel-checkall-btn" onclick="sentinelCheckAll(false)">Check all now</button>
<div class="sn-controls">
<label class="sn-toggle"><input type="checkbox" id="sentinel-auto" onchange="sentinelSetAuto(this.checked)"> Auto-check</label>
<select class="sn-select" id="sentinel-interval" aria-label="Auto-check interval" onchange="sentinelSetInterval(this.value)"><option value="5">every 5 min</option><option value="15" selected>every 15 min</option><option value="30">every 30 min</option></select>
</div>
<span class="muted" id="sentinel-status" aria-live="polite">Watch tokens and get evidence-based alerts.</span>
</div>
<div class="sn-note" role="note"><span aria-hidden="true">&#9201;</span><span><strong>Sentinel v1 monitors while this page is open.</strong> Checks run in this browser tab only &mdash; closing the tab or letting the device sleep stops them. There is no 24/7 background monitoring. Every figure is labelled with the CoinGecko endpoint (or Solana RPC read) it came from; SAMPLE data is always marked SAMPLE.</span></div>
<div class="table-wrap sn-card">
<div class="sn-card-head"><h3>Watchlist</h3><span class="muted" id="sentinel-watch-count"></span></div>
<div class="sn-add">
<input type="text" id="sentinel-address" placeholder="Solana token address to watch" aria-label="Solana token address to watch" onkeydown="if (event.key === 'Enter') sentinelAddAddress()">
<button class="ai-run-btn" type="button" id="sentinel-add-btn" onclick="sentinelAddAddress()">Watch</button>
</div>
<div class="sn-liked" id="sentinel-liked"></div>
<div class="sn-scroll">
<table class="sn-table">
<thead><tr><th>Token</th><th>Price</th><th>Main-pool liquidity</th><th>Top-10 share</th><th>Holders</th><th>Authorities</th><th>Recent trades</th><th>Last check</th><th></th></tr></thead>
<tbody id="sentinel-watch-body"><tr class="empty-row"><td colspan="9" class="sn-empty">No tokens watched yet. Paste a token address above or add one of your liked coins.</td></tr></tbody>
</table>
</div>
</div>
<div class="sn-grid">
<div class="table-wrap sn-card">
<div class="sn-card-head"><h3>Alerts</h3><span class="sn-row-actions"><button class="action-pill" type="button" onclick="sentinelClearAlerts()">Clear alerts</button></span></div>
<p class="muted" style="margin:0 0 8px;font-size:12px;">Warning and critical alerts are investigated automatically with the Research Agent tools (once per alert; the same token and rule at most every 30 minutes). Info alerts are investigated on request. Every alert can be re-investigated.</p>
<div class="sn-alerts" id="sentinel-alerts"><div class="sn-empty">No alerts yet. Alerts appear here when a check crosses a rule threshold.</div></div>
</div>
<div class="table-wrap sn-card">
<div class="sn-card-head"><h3>Delivery</h3></div>
<div class="sn-delivery"><button class="action-pill" type="button" id="sentinel-notify-btn" onclick="sentinelEnableNotifications()">Enable notifications</button><span class="muted" id="sentinel-notify-status"></span></div>
<p class="muted" style="margin:4px 0 10px;font-size:12px;">Browser notifications fire for warning and critical alerts while this page is open.</p>
<div class="sn-delivery">
<input type="text" id="sentinel-webhook" inputmode="url" autocomplete="off" spellcheck="false" placeholder="Optional Discord webhook URL (https://discord.com/api/webhooks/...)" aria-label="Discord webhook URL">
<button class="action-pill" type="button" onclick="sentinelSaveWebhook()">Save</button>
<button class="action-pill" type="button" onclick="sentinelTestWebhook()">Send test</button>
</div>
<p class="muted" id="sentinel-webhook-status" style="margin:4px 0 0;font-size:12px;">Leave empty to disable. Stored only in this browser; warning and critical alerts are posted only to this URL.</p>
</div>
</div>
<div class="table-wrap sn-card">
<div class="sn-card-head"><h3>Alert rules</h3><span class="muted">Thresholds are fixed in v1 and evaluated by the server.</span></div>
<div id="sentinel-rules"><p class="muted">Loading rules…</p></div>
</div>
</section>
<section id="tab-detail" class="tab-content">
<div class="detail-header reveal">
<button class="detail-back-btn" type="button" onclick="backFromDetail()">&larr; Back</button>
<div class="detail-header-main">
<div class="detail-title-row">
<h2 class="detail-token-name" id="detail-token-name">&mdash;</h2>
<span class="symbol-badge" id="detail-token-symbol">&mdash;</span>
<span class="mode-badge" id="detail-mode-badge">&mdash;</span>
<span class="pool-actions detail-header-actions"><button class="action-pill" type="button" onclick="openDiligenceForToken()">Diligence</button><button class="action-pill trends-pill" type="button" onclick="addDetailTokenToTrends()">+ Trends</button></span>
</div>
<div class="addr-row">
<span class="addr-text" id="detail-token-address">&mdash;</span>
<button class="copy-btn" type="button" id="detail-copy-btn" onclick="copyAddress(this)" title="Copy address">&#10697;</button>
</div>
</div>
</div>
<div id="detail-error"></div>
<div class="detail-stat-grid reveal" id="detail-stat-grid"></div>
<div class="detail-main-grid">
<div class="table-wrap detail-chart-card reveal">
<div class="detail-chart-toolbar">
<div class="filter-group" id="detail-range-group">
<button class="active" data-range="1H" onclick="setDetailRange('1H', this)">1H</button>
<button data-range="24H" onclick="setDetailRange('24H', this)">24H</button>
<button data-range="7D" onclick="setDetailRange('7D', this)">7D</button>
<button data-range="30D" onclick="setDetailRange('30D', this)">30D</button>
</div>
<span class="pct-badge" id="detail-pct-badge">&mdash;</span>
</div>
<div class="trends-chart-wrap" id="detail-chart-wrap">
<svg id="detail-chart" width="100%" height="280" viewBox="0 0 960 280" preserveAspectRatio="none"></svg>
<div class="trends-tooltip" id="detail-chart-tooltip"></div>
</div>
<div class="muted" id="detail-chart-status" style="margin-top:8px;"></div>
</div>
<div class="table-wrap detail-scout-risk-card reveal" id="detail-scout-risk-card" style="display:none;"></div>
</div>
<div class="table-wrap detail-agent-panel reveal" id="detail-agent-panel" style="display:none;">
<div class="agent-panel-head"><strong>AI Research Agent</strong><button class="ai-run-btn" type="button" id="agent-run-btn" onclick="runAgent()">Run AI investigation</button></div>
<div id="agent-output"><p class="muted" style="margin:8px 0 0;">The agent fetches live CoinGecko data for this token, scores its main pool, checks holder data and 24h price history, then writes a sourced research summary. Explanation by Google Gemini when configured; otherwise a clearly labelled rule-based summary.</p></div>
</div>
<div class="table-wrap detail-pools-card reveal">
<div class="detail-pools-header"><span class="label">Pools for this token</span></div>
<table>
<thead>
<tr><th>Pool</th><th class="sortable" id="dsort-th-liquidity" aria-sort="none" onclick="sortDetailPools('liquidity')">Liquidity <span class="sort-icon" id="dsort-icon-liquidity"></span></th><th class="sortable" id="dsort-th-volume" aria-sort="none" onclick="sortDetailPools('volume')">24h Volume <span class="sort-icon" id="dsort-icon-volume"></span></th><th class="sortable" id="dsort-th-price" aria-sort="none" onclick="sortDetailPools('price')">Price <span class="sort-icon" id="dsort-icon-price"></span></th><th class="sortable" id="dsort-th-change" aria-sort="none" onclick="sortDetailPools('change')">24h % <span class="sort-icon" id="dsort-icon-change"></span></th><th class="sortable" id="dsort-th-age" aria-sort="none" onclick="sortDetailPools('age')">Age <span class="sort-icon" id="dsort-icon-age"></span></th></tr>
</thead>
<tbody id="detail-pools-body"></tbody>
</table>
</div>
</section>
</div>
</main>
<footer>
TailLens — Discover, Investigate, Monitor. Built for the Superteam Earn "Long Tail: AI Agents with CoinGecko Data" hackathon.
Every figure above is sourced live from CoinGecko's onchain API, or clearly marked SAMPLE.
</footer>
<!-- v3 overlays: cursor light, chart tooltip, toast, Filters panel, confirm dialog, right-edge buttons, AI results panel -->
<div class="cursor-light" id="cursor-light" aria-hidden="true"></div>
<div class="cursor-spec" id="cursor-spec" aria-hidden="true"></div>
<div class="chart-tip" id="chart-tip" role="tooltip"></div>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
<div class="modal-backdrop" id="filters-modal" hidden onclick="if (event.target === this) closeFilters()">
<div class="modal-card filters-card" role="dialog" aria-modal="true" aria-labelledby="filters-title">
<button class="icon-btn modal-x" type="button" onclick="closeFilters()" aria-label="Close filters">&times;</button>
<h2 id="filters-title">Filters</h2>
<div id="filters-body"></div>
<div class="filters-actions"><button class="btn-ghost" type="button" onclick="resetFilters()">Reset</button><button class="btn-apply" type="button" id="filters-apply" onclick="applyFilters()">Apply Filter</button></div>
</div>
</div>
<div class="modal-backdrop" id="confirm-modal" hidden onclick="if (event.target === this) closeConfirm()">
<div class="modal-card confirm-card" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-body">
<h3 id="confirm-title">Clear all stored data?</h3>
<p id="confirm-body"></p>
<div class="modal-actions"><button class="btn-ghost" type="button" onclick="closeConfirm()">Cancel</button><button class="btn-danger" type="button" id="confirm-ok" onclick="confirmClearCache()">Clear data</button></div>
</div>
</div>
<div class="edge-dock" id="edge-dock">
<button class="edge-btn" type="button" data-label="Clear stored data" aria-label="Clear stored data" onclick="openConfirm()"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg></button>
<button class="edge-btn" type="button" data-label="AI results overview" aria-label="AI results overview" onclick="openAIPanel()"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg><span class="edge-badge" id="ai-count-badge" hidden>0</span></button>
</div>
<div class="ai-overlay" id="ai-overlay" onclick="closeAIPanel()"></div>
<aside class="ai-panel" id="ai-panel" role="dialog" aria-modal="true" aria-labelledby="ai-panel-title" aria-hidden="true">
<div class="ai-panel-head"><h3 id="ai-panel-title">AI results</h3><button class="icon-btn" type="button" onclick="closeAIPanel()" aria-label="Close AI results">&times;</button></div>
<div class="ai-panel-tools">
<label><input type="checkbox" id="ai-select-all" onchange="toggleAISelectAll(this.checked)"> Select all</label>
<span class="muted" id="ai-selected-count">0 selected</span>
<button class="ai-run-btn" type="button" id="ai-download-btn" onclick="downloadSelectedAI()" disabled>Download .md</button>
</div>
<div class="ai-panel-list" id="ai-panel-list"></div>
</aside>
<script>
let scoutData = [];
let scoutSort = { field: null, dir: 1 };
let scoutFilter = 'all';
let trendsSelectedRange = '1H';
let trendsSelectedPools = new Set();
const trendsExtraPools = new Map();
const TRENDS_MAX_POOLS = 8;
const TRENDS_COLORS = ['#d1382f', '#9a6b08', '#0f9d68', '#2f6fb0', '#8e4fc2', '#c2662c', '#1f8f8a', '#b23d79'];
let trendsHiddenSeries = new Set();
let trendsActiveSeries = null;
let lastTrendsSeries = [];
let lastTrendsChartState = null;

function showTab(name) {
document.querySelectorAll('.tab-content').forEach(el => el.classList.remove('active'));
document.querySelectorAll('nav.tabs button').forEach(el => el.classList.remove('active'));
document.getElementById('tab-' + name).classList.add('active');
document.getElementById('tab-btn-' + name).classList.add('active');
if (name === 'share' && typeof initShare === 'function') initShare();
if (name === 'summary' && typeof initSummary === 'function') initSummary();
if (name === 'sentinel' && typeof initSentinel === 'function') initSentinel();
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
if (verdict === 'Lower risk signals') return 'worth';
if (verdict === 'Mixed risk signals') return 'speculative';
return 'avoid';
}
function updateSortIndicators() {
['score', 'liquidity', 'mcap', 'age', 'volume', 'change'].forEach(f => {
const el = document.getElementById('sort-icon-' + f);
if (!el) return;
el.textContent = filterState.sort.field === f ? (filterState.sort.dir === 1 ? '▲' : '▼') : '';
});
}
function sortScout(field) {
if (filterState.sort.field === field) filterState.sort.dir *= -1;
else filterState.sort = { field: field, dir: -1 };
pageState.scout.page = 1;
refreshAllLists();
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
for (let c = 0; c < 10; c++) {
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
let scoringCriteria = { liquidity: true, age: true, volume: true, activity: true, data: true };
function rescore(pool) {
  const bd = pool.breakdown || {};
  let score = 100;
  BREAKDOWN_LABELS.forEach(([k]) => { if (scoringCriteria[k]) score += (bd[k] || 0); });
  score = Math.max(0, Math.min(100, score));
  const verdict = score >= 70 ? 'Lower risk signals' : (score >= 40 ? 'Mixed risk signals' : 'Higher risk signals');
  const cats = pool.reason_categories || [];
  let reasons = (pool.reasons || []).filter((r, i) => { const c = cats[i]; return !c || c === 'all' || scoringCriteria[c]; });
  if (reasons.length === 0) reasons = ['No risk signals triggered'];
  return { score, verdict, reasons };
}
function toggleCriterion(cb) {
  scoringCriteria[cb.dataset.crit] = cb.checked;
  renderScoutTable();
}
// ---------------------------------------------------------------------------
// Persistence (browser localStorage): imported coins and likes survive
// reloads on the same device/browser (keys unchanged since v2).
// v3: one unified Filters panel drives every coin list (Scout table, Trends
// and Share pickers, Summary table); the coin source (All / Imported /
// Liked) stays a simple per-page switch; Scout + Summary are paginated.
// ---------------------------------------------------------------------------
const LS_IMPORTS_KEY = 'poolscout_imports_v1';
const LS_LIKES_KEY = 'poolscout_likes_v1';
const LS_PAGESIZE_KEY = 'poolscout_pagesize_v1';
const NL = String.fromCharCode(10);
let importedPools = [];
let likedKeys = new Set();
let persistedLoaded = false;
let scoutSearchQuery = '';
const sourceFilter = { scout: 'all', trends: 'all', share: 'all', summary: 'all' };
const pageState = { scout: { page: 1, size: 25 }, summary: { page: 1, size: 10 } };
const PAGE_SIZE_PRESETS = [10, 25, 50, 100];
// v5: Scout feed growth. scoutData stays the base 50-pool feed (+ imports)
// that Trends / Share / Summary read; pools loaded beyond it on demand live
// only in scoutFeedPools and are shown on the Scout tab alone.
const SCOUT_FEED_BLOCK = 50;
const SCOUT_FEED_MAX = 200;
let scoutFeedPools = null;
const scoutFeed = { loaded: 0, target: SCOUT_FEED_BLOCK, exhausted: false, loading: false, error: '', mode: '', gen: 0 };
function scoutViewPools() {
if (!scoutFeedPools) return scoutData;
const list = scoutFeedPools.slice();
scoutData.forEach(p => { if (p.imported && !list.some(x => coinKey(x) === coinKey(p))) list.push(p); });
return list;
}
function scoutFeedFind(addr) { return scoutFeedPools ? (scoutFeedPools.find(p => p.address === addr) || null) : null; }
function scoutFeedGrowable() {
return scoutFeed.mode !== '' && !scoutFeed.exhausted && scoutFeed.loaded < SCOUT_FEED_MAX && scoutFeed.target < SCOUT_FEED_MAX;
}
function scoutFeedLine() {
if (!scoutFeed.loaded && !scoutFeed.loading && !scoutFeed.error) return '';
let h = '<span class="pg-feed"><span class="muted">' + scoutFeed.loaded + ' pool' + (scoutFeed.loaded === 1 ? '' : 's') + ' loaded</span>';
if (scoutFeed.loading) h += '<span class="muted pg-feed-loading">Loading more pools…</span>';
else if (scoutFeed.exhausted) h += '<span class="pg-feed-end">End of available pools</span>';
else if (!scoutFeedGrowable()) h += '<span class="pg-feed-end">Feed limit: ' + SCOUT_FEED_MAX + ' pools</span>';
if (scoutFeed.error && !scoutFeed.loading) h += '<span class="pg-feed-note" role="status">' + escHtml(scoutFeed.error) + '</span>';
return h + '</span>';
}
function scoutNextPage() {
const st = pageState.scout;
const pages = Math.max(1, Math.ceil(scoutRows().length / st.size));
if (st.page < pages) { setPage('scout', st.page + 1); return; }
if (scoutFeed.loading || !scoutFeedGrowable()) return;
growScoutFeed(st.page + 1);
}
async function growScoutFeed(wantPage) {
const gen = scoutFeed.gen;
const limit = Math.min(SCOUT_FEED_MAX, Math.max(scoutFeed.loaded, scoutFeed.target) + SCOUT_FEED_BLOCK);
scoutFeed.loading = true;
scoutFeed.error = '';
renderPager('scout', scoutRows().length);
let data = null;
try {
const res = await fetch('/api/scout?limit=' + limit);
data = await res.json();
// Never mix a SAMPLE fallback into a LIVE list (or shrink the list): treat it as a failed load.
if (!res.ok || !data || !Array.isArray(data.pools) || data.mode !== scoutFeed.mode || data.pools.length < scoutFeed.loaded) data = null;
} catch (err) {
data = null;
}
if (gen !== scoutFeed.gen) return; // a Refresh replaced the feed meanwhile
scoutFeed.loading = false;
if (!data) {
scoutFeed.error = 'Could not load more pools — try again.';
renderPager('scout', scoutRows().length);
return;
}
scoutFeedPools = data.pools;
scoutFeed.loaded = data.pools.length;
scoutFeed.target = Number(data.feed_target) || limit;
scoutFeed.exhausted = !!data.exhausted;
const pages = Math.max(1, Math.ceil(scoutRows().length / pageState.scout.size));
pageState.scout.page = Math.min(wantPage, pages);
renderScoutTable();
updateHeroStats({ mode: data.mode, pools: data.pools });
const status = document.getElementById('scout-status');
if (status) status.textContent = (data.mode === 'live' ? 'Live from CoinGecko' : 'SAMPLE data') + ' · ' + data.pools.length + ' pools · updated ' + fmtStamp();
}

function coinKey(p) { return (p && (p.token_address || p.address)) || ''; }
function loadPersisted() {
if (persistedLoaded) return;
persistedLoaded = true;
try { importedPools = JSON.parse(localStorage.getItem(LS_IMPORTS_KEY) || '[]'); } catch (e) { importedPools = []; }
try { likedKeys = new Set(JSON.parse(localStorage.getItem(LS_LIKES_KEY) || '[]')); } catch (e) { likedKeys = new Set(); }
if (!Array.isArray(importedPools)) importedPools = [];
}
function saveImports() { try { localStorage.setItem(LS_IMPORTS_KEY, JSON.stringify(importedPools)); } catch (e) {} }
function saveLikes() { try { localStorage.setItem(LS_LIKES_KEY, JSON.stringify(Array.from(likedKeys))); } catch (e) {} }
function poolIsImported(p) { return !!p.imported || importedPools.some(x => coinKey(x) === coinKey(p)); }
function isLiked(p) { return likedKeys.has(coinKey(p)); }
function findPoolByAddress(addr) {
const fromPack = (typeof lastSummaryPack !== 'undefined' && lastSummaryPack) ? (lastSummaryPack.coins || []).find(c => c.address === addr) : null;
return scoutData.find(p => p.address === addr) || (trendsExtraPools.get(addr) || null) || importedPools.find(p => p.address === addr) || fromPack || scoutFeedFind(addr) || null;
}
function refreshAllLists() {
renderScoutTable();
renderTrendsPoolPicker();
if (typeof renderSharePicker === 'function') renderSharePicker();
if (typeof renderSummaryPicker === 'function') renderSummaryPicker();
if (typeof renderSummaryRows === 'function') renderSummaryRows();
renderFilterBars();
}
function toggleLike(addr, ev) {
if (ev) ev.stopPropagation();
const pool = findPoolByAddress(addr);
if (!pool) return;
const key = coinKey(pool);
if (likedKeys.has(key)) likedKeys.delete(key); else likedKeys.add(key);
saveLikes();
refreshAllLists();
}
function removeImport(addr) {
const pool = findPoolByAddress(addr);
importedPools = importedPools.filter(p => p.address !== addr);
saveImports();
scoutData = scoutData.filter(p => p.address !== addr || !p.imported);
if (pool) trendsSelectedPools.delete(addr);
refreshAllLists();
}
function onScoutSearch(value) { scoutSearchQuery = (value || '').trim().toLowerCase(); pageState.scout.page = 1; renderScoutTable(); }
function setSource(page, mode, btn) {
sourceFilter[page] = mode;
document.querySelectorAll('.src-switch[data-page="' + page + '"] button').forEach(b => b.classList.toggle('active', b === btn));
if (pageState[page]) pageState[page].page = 1;
if (page === 'scout') renderScoutTable();
if (page === 'trends') renderTrendsPoolPicker();
if (page === 'share' && typeof renderSharePicker === 'function') renderSharePicker();
if (page === 'summary') { if (typeof renderSummaryPicker === 'function') renderSummaryPicker(); if (typeof renderSummaryRows === 'function') renderSummaryRows(); }
}
function activeTabName() {
const el = document.querySelector('.tab-content.active');
return el ? el.id.replace('tab-', '') : 'scout';
}
function pageStatus(msg) {
const el = document.getElementById(activeTabName() + '-status');
if (el) el.textContent = msg;
}
async function importCoin() {
const input = document.getElementById('import-address');
const status = document.getElementById('import-status');
const btn = document.getElementById('import-btn');
const addr = (input.value || '').trim();
if (!addr) { status.textContent = 'Paste a token address first.'; showToast('Paste a Solana token address first.', 'err'); input.focus(); return; }
status.textContent = 'Importing...';
if (btn) btn.disabled = true;
try {
const res = await fetch('/api/token/' + encodeURIComponent(addr));
const data = await res.json();
if (!res.ok || data.error || !data.pool) throw new Error((data && data.error) || 'Import failed');
const pool = data.pool;
pool.imported = true;
importedPools = importedPools.filter(p => coinKey(p) !== coinKey(pool));
importedPools.push(pool);
saveImports();
if (!scoutData.some(p => coinKey(p) === coinKey(pool))) scoutData.push(pool);
const msg = 'Imported ' + pool.name + (data.mode === 'sample' ? ' (SAMPLE data)' : '') + ' — saved in this browser.';
status.textContent = msg;
pageStatus(msg);
showToast(msg, 'ok');
input.value = '';
refreshAllLists();
flashScoutRow(pool.address);
} catch (err) {
status.textContent = 'Could not import that address: ' + err.message;
showToast('Could not import that address: ' + err.message, 'err');
} finally {
if (btn) btn.disabled = false;
}
}
function flashScoutRow(addr) {
const row = document.querySelector('#scout-body tr[data-addr="' + addrParam(addr) + '"]');
if (row) { row.classList.remove('flash'); void row.offsetWidth; row.classList.add('flash'); }
}
function mergeImportedIntoScout() {
loadPersisted();
importedPools.forEach(p => {
p.imported = true;
if (!scoutData.some(x => coinKey(x) === coinKey(p))) scoutData.push(p);
});
}
function pickerPools() {
const list = (scoutData || []).slice();
trendsExtraPools.forEach(p => { if (!list.some(x => x.address === p.address)) list.push(p); });
return list;
}

// ---------- filter engine (pure: no DOM) ----------
// Chip = [id, label, min, max]; a value matches when min <= v < max.
const FILTER_SECTIONS = [
{ key: 'mcap', label: 'Market Cap', custom: true, chips: [['all', 'All'], ['large', 'Large: >$1B', 1e9, null], ['mid', 'Mid: $100M to $1B', 1e8, 1e9], ['small', 'Small: $10M to $100M', 1e7, 1e8], ['micro', 'Micro: <$10M', null, 1e7]], note: 'CoinGecko reports no market cap for unverified tokens; those are banded by FDV instead.' },
{ key: 'vol', label: '24h Volume', custom: true, chips: [['all', 'All'], ['100k', '> $100K', 1e5, null], ['1m', '> $1M', 1e6, null], ['10m', '> $10M', 1e7, null], ['50m', '> $50M', 5e7, null], ['100m', '> $100M', 1e8, null]] },
{ key: 'chg', label: 'Price Changes', custom: true, pct: true, chips: [['all', 'All'], ['g10', '>10%', 10, null], ['g20', '>20%', 20, null], ['g50', '>50%', 50, null], ['l10', '<-10%', null, -10], ['l20', '<-20%', null, -20], ['l50', '<-50%', null, -50]] },
{ key: 'liq', label: 'Liquidity', custom: true, chips: [['all', 'All'], ['50k', '> $50K', 5e4, null], ['100k', '> $100K', 1e5, null], ['500k', '> $500K', 5e5, null], ['1m', '> $1M', 1e6, null]] },
{ key: 'fdv', label: 'Fully Diluted Valuation', custom: true, chips: [['all', 'All'], ['10m', '> $10M', 1e7, null], ['100m', '> $100M', 1e8, null], ['1b', '> $1B', 1e9, null]] },
{ key: 'ratio', label: 'Market Cap / FDV', custom: true, plain: true, chips: [['all', 'All'], ['25', '>0.25', 0.25, null], ['50', '>0.5', 0.5, null], ['75', '>0.75', 0.75, null], ['100', '1.0', 0.999, null]] },
{ key: 'verdict', label: 'Risk verdict', chips: [['all', 'All'], ['worth', 'Lower risk signals'], ['speculative', 'Mixed risk signals'], ['avoid', 'Higher risk signals']] },
];
const CHANGE_PERIODS = [['1h', '1h'], ['6h', '6h'], ['24h', '24h']];
const QUICK_FILTERS = [
['move', '🔥', 'On the Move', '24h change of +20% or more with at least $100K of 24h volume', p => gteN(numOrNull(p.price_change_24h_pct), 20) && gteN(numOrNull(p.volume_24h_usd), 1e5)],
['blue', '💎', 'Blue Chips', 'Market cap (FDV when unreported) of $100M+ and liquidity of $500K+', p => gteN(mcapOrFdv(p), 1e8) && gteN(numOrNull(p.liquidity_usd), 5e5)],
['growing', '📈', 'Growing Projects', 'Pool older than 3 days and up over both 6h and 24h', p => gteN(numOrNull(p.age_hours), 72) && gtN(numOrNull(p.price_change_6h_pct), 0) && gtN(numOrNull(p.price_change_24h_pct), 0)],
['small', '🌱', 'Active Small Caps', 'Market cap (FDV when unreported) $1M to $100M with 500+ trades in 24h', p => { const m = mcapOrFdv(p); const t = p.txns_24h || {}; return m !== null && m >= 1e6 && m < 1e8 && ((Number(t.buys) || 0) + (Number(t.sells) || 0)) >= 500; }],
['breakout', '🚀', 'Recent Breakouts', 'Pool younger than 48h and up 10% or more in the last hour', p => { const a = numOrNull(p.age_hours); return a !== null && a < 48 && gteN(numOrNull(p.price_change_1h_pct), 10); }],
];
const SORT_OPTIONS = [['', 'Default'], ['score', 'Score'], ['liquidity', 'Liquidity'], ['volume', '24h Volume'], ['change', '24h change'], ['mcap', 'Market cap'], ['fdv', 'FDV'], ['age', 'Age'], ['price', 'Price']];
function defaultFilterState() { return { quick: '', mcap: 'all', vol: 'all', chgPeriod: '24h', chg: 'all', liq: 'all', fdv: 'all', ratio: 'all', verdict: 'all', custom: {}, sort: { field: '', dir: -1 } }; }
let filterState = defaultFilterState();
function numOrNull(v) { if (v === null || v === undefined || v === '' || v === 'n/a') return null; const n = Number(v); return Number.isFinite(n) ? n : null; }
function gteN(v, t) { return v !== null && v >= t; }
function gtN(v, t) { return v !== null && v > t; }
function mcapOrFdv(p) { const m = numOrNull(p.market_cap_usd); return m !== null ? m : numOrNull(p.fdv_usd); }
function poolVerdict(p) { return p.breakdown ? rescore(p).verdict : (p.verdict || ''); }
function filterValue(p, key, f) {
if (key === 'mcap') return mcapOrFdv(p);
if (key === 'vol') return numOrNull(p.volume_24h_usd);
if (key === 'chg') return numOrNull(p['price_change_' + (f.chgPeriod || '24h') + '_pct']);
if (key === 'liq') return numOrNull(p.liquidity_usd);
if (key === 'fdv') return numOrNull(p.fdv_usd);
if (key === 'ratio') { const m = numOrNull(p.market_cap_usd), d = numOrNull(p.fdv_usd); return (m !== null && d) ? m / d : null; }
return null;
}
function parseAmount(raw) {
// "1.5M", "250k", "2b", "-10" -> number; '' -> null
const s = String(raw == null ? '' : raw).trim().replace(/[$,%_ ]/g, '').toLowerCase();
if (!s) return null;
const mult = { k: 1e3, m: 1e6, b: 1e9 }[s.slice(-1)] || 1;
const n = parseFloat(mult === 1 ? s : s.slice(0, -1));
return Number.isFinite(n) ? n * mult : null;
}
function inBand(v, min, max) {
if (min === null && max === null) return true;
if (v === null) return false;
if (min !== null && min !== undefined && v < min) return false;
if (max !== null && max !== undefined && v >= max) return false;
return true;
}
function poolMatchesFilters(p, f) {
if (f.quick) { const q = QUICK_FILTERS.find(x => x[0] === f.quick); if (q && !q[4](p)) return false; }
for (const sec of FILTER_SECTIONS) {
const sel = f[sec.key];
if (!sel || sel === 'all') continue;
if (sec.key === 'verdict') {
const v = poolVerdict(p);
if (sel === 'worth' && v !== 'Lower risk signals') return false;
if (sel === 'speculative' && v !== 'Mixed risk signals') return false;
if (sel === 'avoid' && (v === 'Lower risk signals' || v === 'Mixed risk signals')) return false;
continue;
}
let min = null, max = null;
if (sel === 'custom') { const c = f.custom[sec.key] || {}; min = c.min ?? null; max = c.max ?? null; }
else { const chip = sec.chips.find(c => c[0] === sel); if (!chip) continue; min = chip[2] ?? null; max = chip[3] ?? null; }
if (!inBand(filterValue(p, sec.key, f), min, max)) return false;
}
return true;
}
function getSortValue(pool, field) {
if (field === 'score') return pool.breakdown ? rescore(pool).score : numOrNull(pool.score);
if (field === 'liquidity') return numOrNull(pool.liquidity_usd);
if (field === 'age') return numOrNull(pool.age_hours);
if (field === 'volume') return numOrNull(pool.volume_24h_usd);
if (field === 'price') return numOrNull(pool.price_usd);
if (field === 'change') return numOrNull(pool.price_change_24h_pct);
if (field === 'mcap') return mcapOrFdv(pool);
if (field === 'fdv') return numOrNull(pool.fdv_usd);
return null;
}
function sortPools(list, sort) {
if (!sort || !sort.field) return list;
return list.slice().sort((a, b) => {
const va = getSortValue(a, sort.field), vb = getSortValue(b, sort.field);
if (va === null && vb === null) return 0;
if (va === null) return 1;
if (vb === null) return -1;
return (va - vb) * (sort.dir || -1);
});
}
function sourceMatches(p, src) {
if (src === 'imported') return poolIsImported(p);
if (src === 'liked') return isLiked(p);
return true;
}
function applyCoinView(list, src) {
return sortPools((list || []).filter(p => sourceMatches(p, src) && poolMatchesFilters(p, filterState)), filterState.sort);
}
function applyPickerView(list, src) { return applyCoinView(list, src); }
function activeFilterCount(f) {
let n = f.quick ? 1 : 0;
FILTER_SECTIONS.forEach(sec => { if (f[sec.key] && f[sec.key] !== 'all') n++; });
return n + (f.sort && f.sort.field ? 1 : 0);
}

// ---------- pagination ----------
function pageSlice(key, rows) {
const st = pageState[key];
const pages = Math.max(1, Math.ceil(rows.length / st.size));
st.page = Math.min(Math.max(1, st.page), pages);
return rows.slice((st.page - 1) * st.size, st.page * st.size);
}
function loadPageSizes() {
try {
const o = JSON.parse(localStorage.getItem(LS_PAGESIZE_KEY) || '{}');
Object.keys(pageState).forEach(k => { const n = parseInt(o[k], 10); if (n > 0 && n <= 500) pageState[k].size = n; });
} catch (e) {}
}
function savePageSizes() { try { localStorage.setItem(LS_PAGESIZE_KEY, JSON.stringify({ scout: pageState.scout.size, summary: pageState.summary.size })); } catch (e) {} }
function rerenderPaged(key) { if (key === 'scout') renderScoutTable(); else if (typeof renderSummaryRows === 'function') renderSummaryRows(); }
function setPage(key, n) { pageState[key].page = n; rerenderPaged(key); }
function setPageSize(key, raw) {
const n = parseInt(raw, 10);
if (!(n > 0)) return;
pageState[key].size = Math.min(n, 500);
pageState[key].page = 1;
savePageSizes();
rerenderPaged(key);
}
function renderPager(key, total) {
const el = document.getElementById(key + '-pager');
if (!el) return;
const isScout = key === 'scout';
if (isScout) el.setAttribute('aria-busy', scoutFeed.loading ? 'true' : 'false');
if (!total) { el.innerHTML = isScout ? scoutFeedLine() : ''; return; }
const st = pageState[key];
const pages = Math.max(1, Math.ceil(total / st.size));
const nums = [];
for (let i = 1; i <= pages; i++) { if (i === 1 || i === pages || Math.abs(i - st.page) <= 1) nums.push(i); else if (nums[nums.length - 1] !== '…') nums.push('…'); }
const btn = (label, page, on, dis) => '<button type="button" class="pg-btn' + (on ? ' on' : '') + '"' + (dis ? ' disabled' : '') + ' onclick="setPage(' + "'" + key + "'" + ',' + page + ')"' + (on ? ' aria-current="page"' : '') + '>' + label + '</button>';
// v5: on Scout, Next past the last loaded page grows the feed (disabled while loading).
const scoutNextDis = isScout && (scoutFeed.loading || (st.page >= pages && !scoutFeedGrowable()));
const nextBtn = isScout ? '<button type="button" class="pg-btn"' + (scoutNextDis ? ' disabled' : '') + ' onclick="scoutNextPage()" aria-label="Next page">›</button>' : btn('›', st.page + 1, false, st.page >= pages);
const pageBtns = btn('‹', st.page - 1, false, st.page <= 1) + nums.map(n => n === '…' ? '<span class="muted">…</span>' : btn(String(n), n, n === st.page, false)).join('') + nextBtn;
const isPreset = PAGE_SIZE_PRESETS.indexOf(st.size) >= 0;
const sizeBtns = PAGE_SIZE_PRESETS.map(n => '<button type="button" class="pg-btn' + (n === st.size ? ' on' : '') + '" onclick="setPageSize(' + "'" + key + "'" + ',' + n + ')">' + n + '</button>').join('');
const from = (st.page - 1) * st.size + 1, to = Math.min(total, st.page * st.size);
el.innerHTML = '<div class="pg-pages" role="navigation" aria-label="Pages">' + pageBtns + '</div>' +
'<span class="muted">Showing ' + from + '–' + to + ' of ' + total + '</span>' +
(isScout ? scoutFeedLine() : '') +
'<div class="pg-size"><span class="muted">Per page</span>' + sizeBtns + '<input type="number" min="1" max="500" inputmode="numeric" placeholder="Custom" aria-label="Custom coins per page" value="' + (isPreset ? '' : st.size) + '" onchange="setPageSize(' + "'" + key + "'" + ', this.value)"></div>';
}

// ---------- Scout table ----------
function fmtUsdShort(v) {
const n = numOrNull(v);
if (n === null) return 'n/a';
const a = Math.abs(n);
if (a >= 1e9) return '$' + (n / 1e9).toFixed(2) + 'B';
if (a >= 1e6) return '$' + (n / 1e6).toFixed(2) + 'M';
if (a >= 1e3) return '$' + (n / 1e3).toFixed(1) + 'K';
return fmtUsd(n);
}
function fmtPctCell(v) {
const n = numOrNull(v);
if (n === null) return '<span class="muted">n/a</span>';
return '<span class="' + (n > 0 ? 'chg-up' : (n < 0 ? 'chg-down' : 'muted')) + '">' + (n > 0 ? '+' : '') + n.toFixed(2) + '%</span>';
}
function scoutRows() {
let rows = applyCoinView(scoutViewPools(), sourceFilter.scout);
if (scoutSearchQuery) {
rows = rows.filter(p => (p.name || '').toLowerCase().includes(scoutSearchQuery) || (p.token_symbol || '').toLowerCase().includes(scoutSearchQuery) || (p.token_name || '').toLowerCase().includes(scoutSearchQuery));
}
return rows;
}
const LIKE_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z"/></svg>';
function renderScoutTable() {
const body = document.getElementById('scout-body');
if (!body) return;
body.innerHTML = '';
if (scoutViewPools().length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="10" class="empty-state"><span class="big-icon">🔍</span>No pools returned right now — try refreshing in a moment.</td></tr>';
renderPager('scout', 0);
return;
}
const rows = scoutRows();
if (rows.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="10" class="empty-state"><span class="big-icon">🗂️</span>No pools match these filters. <button class="action-pill" type="button" onclick="resetFilters(true)">Reset filters</button></td></tr>';
renderPager('scout', 0);
return;
}
pageSlice('scout', rows).forEach(pool => {
const tr = document.createElement('tr');
tr.setAttribute('data-addr', addrParam(pool.address));
if (poolIsImported(pool)) tr.classList.add('imported-row');
const rs = rescore(pool);
const txns = pool.txns_24h || {};
tr.innerHTML = `
<td data-label="Pool"><strong class="pool-name-link" onclick="openTokenDetailFromScout('${addrParam(pool.address)}')">${escHtml(pool.name)}</strong>${poolIsImported(pool) ? '<span class="imported-badge">Imported</span>' : ''}<div class="addr-row"><span class="addr-text">${escHtml(pool.address)}</span><button class="copy-btn" type="button" data-copy="${escHtml(pool.address)}" onclick="copyAddress(this); event.stopPropagation();" title="Copy address">⧉</button></div><div class="pool-actions"><button class="action-pill" type="button" onclick="openTokenDetailFromScout('${addrParam(pool.address)}')">Diligence</button><button class="action-pill trends-pill" type="button" onclick="addToTrends('${addrParam(pool.address)}'); event.stopPropagation();">+ Trends</button><button class="like-btn${isLiked(pool) ? ' liked' : ''}" type="button" onclick="toggleLike('${addrParam(pool.address)}', event)" title="Like this coin" aria-label="Like this coin" aria-pressed="${isLiked(pool)}">${LIKE_SVG}</button>${poolIsImported(pool) ? '<button class="action-pill" type="button" data-remove="' + escHtml(pool.address) + '">Remove</button>' : ''}</div></td>
<td data-label="Score"><span class="score">${fmtScore(rs.score)}</span>${breakdownChips(pool)}</td>
<td data-label="Verdict"><span class="verdict ${verdictClass(rs.verdict)}">${rs.verdict}</span>
<ul class="reasons">${rs.reasons.map(r => '<li>' + escHtml(r) + '</li>').join('')}</ul>
</td>
<td data-label="Liquidity">${fmtUsd(pool.liquidity_usd)}</td>
<td data-label="MC / FDV">${fmtUsdShort(pool.market_cap_usd)}<div class="muted sub">FDV ${fmtUsdShort(pool.fdv_usd)}</div></td>
<td data-label="Age">${fmtHours(pool.age_hours)}</td>
<td data-label="24h Volume">${fmtUsd(pool.volume_24h_usd)}</td>
<td data-label="24h change">${fmtPctCell(pool.price_change_24h_pct)}</td>
<td data-label="24h Txns">${escHtml(txns.buys ?? 'n/a')} buys / ${escHtml(txns.sells ?? 'n/a')} sells</td>
<td data-label="Source" class="muted">${escHtml(pool.source)}</td>
`;
const removeBtn = tr.querySelector('[data-remove]');
if (removeBtn) removeBtn.addEventListener('click', (e) => { e.stopPropagation(); removeImport(pool.address); });
tr.addEventListener('click', () => openTokenDetailFromScout(pool.address));
body.appendChild(tr);
});
renderPager('scout', rows.length);
updateSortIndicators();
}
async function loadScout() {
const status = document.getElementById('scout-status');
const body = document.getElementById('scout-body');
status.textContent = 'Loading…';
body.innerHTML = renderSkeletonRows(5);
scoutFeed.gen += 1; // drop any in-flight feed growth
scoutFeed.loading = false;
try {
const res = await fetch('/api/scout');
const data = await res.json();
setSampleBanner(data.mode === 'sample');
status.textContent = (data.mode === 'live' ? 'Live from CoinGecko' : 'SAMPLE data') + ' · ' + data.pools.length + ' pools · updated ' + fmtStamp();
scoutData = data.pools;
scoutFeedPools = null;
Object.assign(scoutFeed, { loaded: data.pools.length, target: Number(data.feed_target) || SCOUT_FEED_BLOCK, exhausted: !!data.exhausted, error: '', mode: data.mode || '' });
mergeImportedIntoScout();
updateHeroStats(data);
pageState.scout.page = 1;
refreshAllLists();
} catch (err) {
status.textContent = 'Failed to load scout data.';
body.innerHTML = '<tr class="empty-row"><td colspan="10" class="empty-state"><span class="big-icon">⚠️</span>Could not reach the TailLens backend. ' + escHtml(err) + '</td></tr>';
}
}
function updateHeroStats(data) {
const pools = data.pools || [];
const worthCount = pools.filter(p => p.verdict === 'Lower risk signals').length;
animateCount(document.getElementById('hero-stat-pools'), pools.length);
animateCount(document.getElementById('hero-stat-worth'), worthCount);
const modeEl = document.getElementById('hero-stat-mode');
if (modeEl) modeEl.textContent = data.mode === 'live' ? 'LIVE' : 'SAMPLE';
const dotEl = document.getElementById('hero-mode-dot');
if (dotEl) dotEl.classList.toggle('live', data.mode === 'live');
const updEl = document.getElementById('hero-updated');
if (updEl) { const n = new Date(); updEl.textContent = '· Updated ' + String(n.getHours()).padStart(2, '0') + ':' + String(n.getMinutes()).padStart(2, '0'); }
}

function animateCount(el, target) {
if (!el) return;
const duration = 800;
const start = performance.now();
function tick(now) {
const t = Math.min(1, (now - start) / duration);
const eased = 1 - Math.pow(1 - t, 3);
el.textContent = Math.round(target * eased).toLocaleString();
if (t < 1) requestAnimationFrame(tick);
else el.textContent = target.toLocaleString();
}
requestAnimationFrame(tick);
}

function goToDiligence(address) {
const pool = scoutData.find(p => p.address === address) || scoutFeedFind(address);
const target = (pool && pool.token_address) || address;
document.getElementById('token-address').value = target;
showTab('diligence');
loadDiligence();
}

function addToTrends(address) {
let pool = scoutData.find(p => p.address === address);
if (!pool) {
// v5: a pool from a grown Scout feed joins Trends as an extra pool
pool = scoutFeedFind(address);
if (pool && !trendsExtraPools.has(address)) trendsExtraPools.set(address, { address: pool.address, name: pool.name, liquidity_usd: pool.liquidity_usd });
}
const label = pool ? pool.name : address;
if (trendsSelectedPools.has(address)) {
showTab('trends');
document.getElementById('trends-status').textContent = label + ' is already selected for Trends.';
return;
}
if (trendsSelectedPools.size >= TRENDS_MAX_POOLS) {
showTab('trends');
document.getElementById('trends-status').textContent = 'You can compare up to ' + TRENDS_MAX_POOLS + ' pools at a time.';
return;
}
trendsSelectedPools.add(address);
renderTrendsPoolPicker();
showTab('trends');
document.getElementById('trends-status').textContent = label + ' added — hit Compare to chart it.';
}

function openDiligenceForToken() {
if (!detailCurrentTokenAddress) return;
document.getElementById('token-address').value = detailCurrentTokenAddress;
showTab('diligence');
loadDiligence();
}

function addDetailTokenToTrends() {
if (!detailMainPoolAddress) return;
addToTrends(detailMainPoolAddress);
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
if (data.error) {
setSampleBanner(false);
body.innerHTML = '';
errorEl.textContent = data.error;
return;
}
body.innerHTML = '';
setSampleBanner(data.mode === 'sample');
const header = document.createElement('div');
header.className = 'diligence-address-row';
header.innerHTML = `
<span class="label">Token</span>
<span class="addr-text">${escHtml(data.token_address)}</span>
<button class="copy-btn" type="button" data-copy="${escHtml(data.token_address)}" onclick="copyAddress(this)" title="Copy address">⧉</button>
<button class="action-pill" type="button" onclick="openTokenDetail('${addrParam(data.token_address)}', 'diligence')">Open token detail &rarr;</button>
`;
body.appendChild(header);
const grid = document.createElement('div');
grid.className = 'memo-grid';
// "pools" is an additive list field (used by the token detail view) rather
// than a scalar {value, source} memo field, so the classic memo grid here
// excludes it to keep this tab's display exactly as before.
const memoFields = Object.fromEntries(Object.entries(data.memo).filter(([key]) => key !== 'pools'));
const memoLabels = { liquidity_usd: 'Total Token Liquidity (All Pools)' };
Object.entries(memoFields).forEach(([key, field]) => {
const card = document.createElement('div');
card.className = 'memo-card';
const label = liquidityLabel(key, field, memoLabels[key] || key.replace(/_/g, ' '));
const value = fmtMemoValue(key, field.value);
const isDesc = key === 'description';
const isAddr = /address$/i.test(key) && typeof field.value === 'string';
if (isDesc) card.classList.add('wide');
card.innerHTML = `
<div class="label">${escHtml(label)}</div>
<div class="value${isDesc ? ' small' : ''}">${escHtml(value)}${isAddr ? ' <button class="copy-btn inline" type="button" data-copy="' + escHtml(field.value) + '" onclick="copyAddress(this)" title="Copy">⧉</button>' : ''}</div>
<div class="source">source: ${escHtml(field.source)}</div>
`;
grid.appendChild(card);
});
body.appendChild(grid);
animateMemoCounters(grid, memoFields);
} catch (err) {
body.innerHTML = '';
errorEl.textContent = 'Failed to load diligence memo: ' + err;
}
}
function animateMemoCounters(grid, memo) {
const cards = grid.querySelectorAll('.memo-card');
Object.keys(memo).forEach((key, i) => {
const field = memo[key];
const card = cards[i];
if (!card || !field) return;
const num = Number(field.value);
if (field.value === null || field.value === undefined || typeof field.value === 'boolean' || Number.isNaN(num)) return;
if (/address$/i.test(key) && typeof field.value === 'string') return;
const valueEl = card.querySelector('.value');
if (!valueEl) return;
const duration = 700;
const start = performance.now();
function tick(now) {
const t = Math.min(1, (now - start) / duration);
const eased = 1 - Math.pow(1 - t, 3);
valueEl.textContent = fmtMemoValue(key, num * eased);
if (t < 1) requestAnimationFrame(tick);
else valueEl.textContent = fmtMemoValue(key, field.value);
}
requestAnimationFrame(tick);
});
}

// ---------------------------------------------------------------------------
// Trends tab — pool picker, range/metric controls, SVG chart, comparison
// table, and rule-based "What this suggests" observations.
// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// Share tab — Market Share & Compare. Selection is shared with Trends
// (trendsSelectedPools). v3: a chart picker chooses which comparison charts
// are shown (default: Share pie + Multiples); every chart has a tooltip that
// follows the mouse (name, colour swatch, value); cards show only the chart
// name and its statistics.
// ---------------------------------------------------------------------------
let shareMetric = 'share';
let showShareAverage = true;
const LS_SHARE_CHARTS_KEY = 'poolscout_share_charts_v1';
const SHARE_CHARTS = [
['pie', 'Share pie'], ['multiples', 'Multiples'], ['volume', '24h volume'], ['change', 'Price change (24h)'],
['mcap', 'Market cap'], ['fdv', 'FDV'], ['liquidity', 'Liquidity'], ['score', 'Scout score']
];
let shareCharts = new Set(['pie', 'multiples']);
function loadShareCharts() {
try {
const a = JSON.parse(localStorage.getItem(LS_SHARE_CHARTS_KEY) || 'null');
if (Array.isArray(a) && a.length) shareCharts = new Set(a.filter(k => SHARE_CHARTS.some(c => c[0] === k)));
} catch (e) {}
}
function toggleShareChart(key, on) {
if (on) shareCharts.add(key); else shareCharts.delete(key);
try { localStorage.setItem(LS_SHARE_CHARTS_KEY, JSON.stringify(Array.from(shareCharts))); } catch (e) {}
renderShareChartPicker();
renderShare();
}
function renderShareChartPicker() {
const el = document.getElementById('share-chart-picker');
if (!el) return;
el.innerHTML = '<span class="cp-label">Charts</span>' + SHARE_CHARTS.map(([k, label]) =>
'<label class="cp-chip' + (shareCharts.has(k) ? ' on' : '') + '"><input type="checkbox" ' + (shareCharts.has(k) ? 'checked' : '') + ' onchange="toggleShareChart(' + "'" + k + "'" + ', this.checked)">' + escHtml(label) + '</label>').join('');
}
function initShare() {
loadPersisted(); renderShareChartPicker(); renderSharePicker(); renderShare();
requestAnimationFrame(moveShareThumb);
setTimeout(moveShareThumb, 300);
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => moveShareThumb());
}
window.addEventListener('resize', () => moveShareThumb());
function moveShareThumb() {
const active = document.querySelector('#tab-share .glass-switch button.active');
const thumb = document.getElementById('share-switch-thumb');
if (!active || !thumb || !thumb.parentElement) return;
const swRect = thumb.parentElement.getBoundingClientRect();
const bRect = active.getBoundingClientRect();
if (!bRect.width) return;
const borderL = parseFloat(getComputedStyle(thumb.parentElement).borderLeftWidth) || 0;
thumb.style.width = bRect.width + 'px';
thumb.style.transform = 'translateX(' + (bRect.left - swRect.left - borderL) + 'px)';
}
function setShareMetric(mode) {
shareMetric = mode;
document.getElementById('share-mode-share').classList.toggle('active', mode === 'share');
document.getElementById('share-mode-price').classList.toggle('active', mode === 'price');
moveShareThumb();
renderShare();
}
function toggleShareAverage() {
showShareAverage = !showShareAverage;
const avgBtn = document.getElementById('share-avg-btn');
avgBtn.textContent = 'Market average: ' + (showShareAverage ? 'On' : 'Off');
avgBtn.classList.toggle('avg-on', showShareAverage);
renderShare();
}
function renderSharePicker() {
const container = document.getElementById('share-pool-list');
if (!container) return;
const all = pickerPools();
if (all.length === 0) { container.innerHTML = '<span class="muted">Load the Scout tab first to populate coins.</span>'; return; }
const view = applyPickerView(all, sourceFilter.share);
const hidden = Array.from(trendsSelectedPools).filter(a => !view.some(p => p.address === a)).length;
if (view.length === 0) { container.innerHTML = '<span class="muted">No coins match these filters.</span>'; return; }
container.innerHTML = view.map(pool => {
const checked = trendsSelectedPools.has(pool.address) ? 'checked' : '';
const tag = poolIsImported(pool) ? ' <span class="imported-badge">Imported</span>' : '';
return '<label class="trends-pool-label"><input type="checkbox" value="' + escHtml(pool.address) + '" ' + checked + ' onchange="onTrendsPoolToggle(this)">' + escHtml(pool.name) + tag + '</label>';
}).join('') + (hidden ? '<span class="muted picker-hidden">' + hidden + ' selected coin(s) hidden by filters</span>' : '');
}
function shareValueOf(pool) { return shareMetric === 'share' ? (Number(pool.liquidity_usd) || 0) : (Number(pool.price_usd) || 0); }
function selectedSharePools() { return Array.from(trendsSelectedPools).map(a => findPoolByAddress(a)).filter(Boolean); }
function fmtPrice(value) {
if (value === null || value === undefined) return 'n/a';
const v = Number(value);
if (!isFinite(v)) return 'n/a';
if (v === 0) return '$0';
if (Math.abs(v) >= 0.01) return fmtUsd(v);
return '$' + v.toPrecision(3);
}
function pieWedgePath(cx, cy, r, startAngle, endAngle) {
if (endAngle - startAngle >= 359.99) return null;
const rad = a => (a - 90) * Math.PI / 180;
const x1 = cx + r * Math.cos(rad(startAngle)), y1 = cy + r * Math.sin(rad(startAngle));
const x2 = cx + r * Math.cos(rad(endAngle)), y2 = cy + r * Math.sin(rad(endAngle));
const large = (endAngle - startAngle) > 180 ? 1 : 0;
return 'M ' + cx + ' ' + cy + ' L ' + x1.toFixed(2) + ' ' + y1.toFixed(2) + ' A ' + r + ' ' + r + ' 0 ' + large + ' 1 ' + x2.toFixed(2) + ' ' + y2.toFixed(2) + ' Z';
}
function tipAttrs(name, color, value) {
return ' data-tip-name="' + escHtml(name) + '" data-tip-color="' + escHtml(color) + '" data-tip-value="' + escHtml(value) + '"';
}
function chartCard(title, stat, inner) {
return '<div class="table-wrap share-chart-card"><div class="chart-title"><span>' + escHtml(title) + '</span>' + (stat ? '<span class="chart-stat">' + escHtml(stat) + '</span>' : '') + '</div>' + inner + '</div>';
}
function sharePieCard(entries) {
let slices;
if (entries.length === 1) {
const marketTotal = pickerPools().reduce((a, p) => a + shareValueOf(p), 0);
slices = [
{ label: entries[0].pool.name, value: entries[0].value, color: entries[0].color },
{ label: 'Rest of market', value: Math.max(marketTotal - entries[0].value, 0), color: 'rgba(120, 120, 140, 0.35)' }
];
} else {
slices = entries.map(x => ({ label: x.pool.name, value: x.value, color: x.color }));
}
const sliceTotal = slices.reduce((a, x) => a + x.value, 0) || 1;
const cx = 140, cy = 140;
let svg = '';
let angle = 0;
slices.forEach(sl => {
const sweep = sl.value / sliceTotal * 360;
const pctTxt = (sl.value / sliceTotal * 100).toFixed(2) + '%';
const valTxt = pctTxt + ' · ' + (shareMetric === 'share' ? fmtUsd(sl.value) + ' liquidity' : 'price ' + fmtPrice(sl.value));
const d = pieWedgePath(cx, cy, 102, angle, angle + sweep);
svg += d ? '<path' + tipAttrs(sl.label, sl.color, valTxt) + ' d="' + d + '" fill="' + sl.color + '" fill-opacity="0.85" stroke="rgba(255, 255, 255, 0.8)" stroke-width="1.5"></path>'
: '<circle' + tipAttrs(sl.label, sl.color, valTxt) + ' cx="' + cx + '" cy="' + cy + '" r="102" fill="' + sl.color + '" fill-opacity="0.85"></circle>';
angle += sweep;
});
if (showShareAverage && slices.length > 1) {
const n = slices.length;
for (let i = 0; i < n; i++) {
const a = (i * 360 / n - 90) * Math.PI / 180;
svg += '<line x1="' + cx + '" y1="' + cy + '" x2="' + (cx + 102 * Math.cos(a)).toFixed(2) + '" y2="' + (cy + 102 * Math.sin(a)).toFixed(2) + '" stroke="#14141c" stroke-width="2.6" stroke-dasharray="7 5" pointer-events="none"></line>';
}
}
svg += '<defs><radialGradient id="pieGlass" cx="35%" cy="28%" r="80%"><stop offset="0%" stop-color="rgba(255, 255, 255, 0.5)"></stop><stop offset="45%" stop-color="rgba(255, 255, 255, 0.12)"></stop><stop offset="100%" stop-color="rgba(255, 255, 255, 0)"></stop></radialGradient></defs><circle cx="' + cx + '" cy="' + cy + '" r="102" fill="url(#pieGlass)" pointer-events="none"></circle>';
const legend = slices.map(sl => '<div class="pie-legend-row"' + tipAttrs(sl.label, sl.color, (sl.value / sliceTotal * 100).toFixed(2) + '%') + '><span class="dot" style="background:' + sl.color + '"></span>' + escHtml(sl.label) + ' — <strong>' + (sl.value / sliceTotal * 100).toFixed(2) + '%</strong></div>').join('');
return chartCard('Share pie', shareMetric === 'share' ? 'by liquidity' : 'by price', '<svg id="share-pie" width="100%" height="260" viewBox="0 0 280 280">' + svg + '</svg><div id="share-pie-legend">' + legend + '</div>');
}
function shareMultiplesCard(entries) {
const total = entries.reduce((a, x) => a + x.value, 0);
const positives = entries.map(x => x.value).filter(v => v > 0);
const base = positives.length ? Math.min.apply(null, positives) : 0;
const max = positives.length ? Math.max.apply(null, positives) : 0;
const avg = entries.length ? total / entries.length : 0;
const avgPct = max > 0 ? (avg / max * 100) : 0;
const rows = entries.map((x, i) => {
const widthPct = max > 0 ? (x.value / max * 100) : 0;
const mult = base > 0 ? (x.value / base) : 0;
const val = mult.toFixed(2) + 'x the smallest · ' + (shareMetric === 'share' ? fmtUsd(x.pool.liquidity_usd) + ' liquidity' : 'price ' + fmtPrice(x.pool.price_usd));
const avgLine = showShareAverage ? '<span class="share-avg-line" style="left:' + avgPct + '%;"></span>' + (i === entries.length - 1 ? '<span class="share-avg-tag" style="left:' + avgPct + '%;">avg ' + (base > 0 ? (avg / base).toFixed(2) : '0') + 'x</span>' : '') : '';
return '<div class="share-bar-row"><span>' + escHtml(x.pool.name) + '</span><div class="share-bar-track"' + tipAttrs(x.pool.name, x.color, val) + '><div class="share-bar-fill" style="width:' + widthPct + '%;background-color:' + x.color + ';"></div>' + avgLine + '</div><span>' + mult.toFixed(2) + 'x</span></div>';
}).join('');
return chartCard('Multiples', 'smallest = 1.00x', '<div id="share-bars">' + rows + '</div>');
}
const SHARE_METRIC_CHARTS = {
volume: { title: '24h volume', get: p => numOrNull(p.volume_24h_usd), fmt: fmtUsdShort },
change: { title: 'Price change (24h)', get: p => numOrNull(p.price_change_24h_pct), fmt: v => (v > 0 ? '+' : '') + v.toFixed(2) + '%', signed: true },
mcap: { title: 'Market cap', get: p => numOrNull(p.market_cap_usd), fmt: fmtUsdShort },
fdv: { title: 'FDV', get: p => numOrNull(p.fdv_usd), fmt: fmtUsdShort },
liquidity: { title: 'Liquidity', get: p => numOrNull(p.liquidity_usd), fmt: fmtUsdShort },
score: { title: 'Scout score', get: p => p.breakdown ? rescore(p).score : numOrNull(p.score), fmt: v => fmtScore(v) },
};
function shareMetricCard(key, entries) {
const cfg = SHARE_METRIC_CHARTS[key];
const vals = entries.map(x => ({ x: x, v: cfg.get(x.pool) }));
const present = vals.filter(o => o.v !== null);
const maxAbs = present.reduce((a, o) => Math.max(a, Math.abs(o.v)), 0);
const rows = vals.map(o => {
const name = o.x.pool.name;
if (o.v === null) return '<div class="share-bar-row"><span>' + escHtml(name) + '</span><div class="share-bar-track"' + tipAttrs(name, o.x.color, 'n/a (not reported)') + '></div><span class="muted">n/a</span></div>';
const pct = maxAbs > 0 ? Math.abs(o.v) / maxAbs * (cfg.signed ? 50 : 100) : 0;
const fill = cfg.signed
? '<span class="share-zero"></span><div class="share-bar-fill" style="width:' + pct + '%;left:' + (o.v >= 0 ? 50 : 50 - pct) + '%;background-color:' + o.x.color + ';"></div>'
: '<div class="share-bar-fill" style="width:' + pct + '%;background-color:' + o.x.color + ';"></div>';
return '<div class="share-bar-row"><span>' + escHtml(name) + '</span><div class="share-bar-track' + (cfg.signed ? ' signed' : '') + '"' + tipAttrs(name, o.x.color, cfg.fmt(o.v)) + '>' + fill + '</div><span>' + escHtml(cfg.fmt(o.v)) + '</span></div>';
}).join('');
let stat = '';
if (present.length) {
const sum = present.reduce((a, o) => a + o.v, 0);
stat = (key === 'change' || key === 'score') ? 'avg ' + cfg.fmt(sum / present.length) : 'total ' + cfg.fmt(sum);
}
return chartCard(cfg.title, stat, '<div class="metric-bars">' + rows + '</div>');
}
function renderShare() {
const grid = document.getElementById('share-grid');
if (!grid) return;
const status = document.getElementById('share-status');
const pools = selectedSharePools();
if (pools.length === 0) {
grid.innerHTML = '<div class="memo-card wide"><span class="muted">Select at least one coin above.</span></div>';
status.textContent = 'Pick coins below — the same selection as Trends.';
return;
}
if (shareCharts.size === 0) {
grid.innerHTML = '<div class="memo-card wide"><span class="muted">Tick at least one chart above.</span></div>';
return;
}
const entries = pools.map((pool, i) => ({ pool: pool, value: shareValueOf(pool), color: TRENDS_COLORS[i % TRENDS_COLORS.length] }));
const cards = [];
SHARE_CHARTS.forEach(([k]) => {
if (!shareCharts.has(k)) return;
if (k === 'pie') cards.push(sharePieCard(entries));
else if (k === 'multiples') cards.push(shareMultiplesCard(entries));
else cards.push(shareMetricCard(k, entries));
});
grid.innerHTML = cards.join('');
status.textContent = entries.length + ' coin(s) · ' + shareCharts.size + ' chart(s) · metric: ' + (shareMetric === 'share' ? 'liquidity share' : 'unit price');
}
// One tooltip for every Share chart: follows the pointer, flips at the edges.
function initChartTips() {
const tip = document.getElementById('chart-tip');
if (!tip) return;
let current = null;
const move = (e) => {
const el = e.target && e.target.closest ? e.target.closest('[data-tip-name]') : null;
if (!el) { if (current) { tip.classList.remove('show'); current = null; } return; }
if (el !== current) {
current = el;
tip.innerHTML = '<span class="tip-dot" style="background:' + escHtml(el.getAttribute('data-tip-color')) + '"></span><strong>' + escHtml(el.getAttribute('data-tip-name')) + '</strong><span class="tip-val">' + escHtml(el.getAttribute('data-tip-value')) + '</span>';
tip.classList.add('show');
}
const w = tip.offsetWidth, h = tip.offsetHeight;
let x = e.clientX + 14, y = e.clientY + 16;
if (x + w > window.innerWidth - 8) x = Math.max(8, e.clientX - w - 14);
if (y + h > window.innerHeight - 8) y = Math.max(8, e.clientY - h - 12);
tip.style.transform = 'translate3d(' + Math.round(x) + 'px,' + Math.round(y) + 'px,0)';
};
document.addEventListener('pointermove', move, { passive: true });
document.addEventListener('pointerdown', move, { passive: true });
document.addEventListener('scroll', () => { tip.classList.remove('show'); current = null; }, { passive: true, capture: true });
}
async function runShareAI() {
const btn = document.getElementById('share-ai-btn');
const card = document.getElementById('share-ai-card');
const out = document.getElementById('share-ai-output');
const src = document.getElementById('share-ai-source');
card.style.display = '';
const pools = selectedSharePools();
if (pools.length === 0) {
src.textContent = '';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">Select at least one coin first, then run the investigation.</p>';
return;
}
const entries = pools.map(pool => ({ pool: pool, value: shareValueOf(pool) }));
const positives = entries.map(x => x.value).filter(v => v > 0);
const base = positives.length ? Math.min.apply(null, positives) : 0;
const liqTotal = pools.reduce((a, p) => a + (Number(p.liquidity_usd) || 0), 0);
const coins = entries.map(x => ({
name: x.pool.name,
liquidity_usd: x.pool.liquidity_usd ?? null,
price_usd: x.pool.price_usd ?? null,
share_pct: liqTotal > 0 ? +(((Number(x.pool.liquidity_usd) || 0) / liqTotal) * 100).toFixed(2) : null,
multiple: base > 0 ? +(x.value / base).toFixed(4) : null
}));
btn.disabled = true;
const original = btn.textContent;
btn.textContent = 'Investigating...';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">The agent is comparing the selected coins...</p>';
try {
const res = await fetch('/api/share/explain', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ metric: shareMetric, coins: coins }) });
const data = await res.json();
if (data.error) throw new Error(data.error);
src.textContent = data.source === 'gemini' ? '- written by Gemini from the share data' : '- rule-based summary' + (data.note ? ' (' + data.note + ')' : ' (Gemini unavailable)');
const paras = data.text.split(NL).filter(l => l.trim());
out.innerHTML = '<div class="ai-stamp-row">' + stampHtml(data.generated_at) + '</div>' + paras.map(par => '<p style="margin:8px 0 0;">' + escHtml(par).replace(/^(Comparison:|Watch-outs:)/, '<strong>$1</strong>') + '</p>').join('');
saveAIResult({
page: 'Share', title: (shareMetric === 'share' ? 'Liquidity share' : 'Price comparison') + ' · ' + coins.length + ' coin(s)',
coins: coins.map(c => c.name), generated_at: data.generated_at, source_label: data.source === 'gemini' ? 'Google Gemini (' + (data.model || 'model') + ')' : 'Rule-based',
markdown: '**Metric:** ' + (shareMetric === 'share' ? 'liquidity share among the selected pools' : 'unit price') + NL + '**Coins:** ' + coins.map(c => c.name + (c.share_pct != null ? ' (' + c.share_pct + '% of selected liquidity)' : '')).join(', ') + NL + NL + paras.join(NL + NL)
});
} catch (err) {
src.textContent = '';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">The investigation failed: ' + escHtml(err.message) + '</p>';
} finally {
btn.disabled = false;
btn.textContent = original;
}
}
function renderTrendsPoolPicker() {
const container = document.getElementById('trends-pool-list');
const scoutPools = scoutData || [];
if (scoutPools.length === 0 && trendsExtraPools.size === 0) {
container.innerHTML = '<span class="muted">No pools available — refresh the Scout tab first.</span>';
return;
}
const validAddresses = new Set(scoutPools.map(p => p.address));
trendsExtraPools.forEach((pool, addr) => validAddresses.add(addr));
Array.from(trendsSelectedPools).forEach(addr => { if (!validAddresses.has(addr)) trendsSelectedPools.delete(addr); });
const viewPools = applyPickerView(pickerPools(), sourceFilter.trends);
const hidden = Array.from(trendsSelectedPools).filter(a => !viewPools.some(p => p.address === a)).length;
if (viewPools.length === 0) {
container.innerHTML = '<span class="muted">No pools match these filters.</span>';
renderTrendsLiquidityStrip();
return;
}
container.innerHTML = viewPools.map(pool => {
const checked = trendsSelectedPools.has(pool.address) ? 'checked' : '';
const tag = poolIsImported(pool) ? ' <span class="imported-badge">Imported</span>' : (!scoutPools.some(p => p.address === pool.address) ? ' <span class="muted">(from token page)</span>' : '');
return '<label class="trends-pool-label"><input type="checkbox" value="' + escHtml(pool.address) + '" ' + checked + ' onchange="onTrendsPoolToggle(this)">' + escHtml(pool.name) + tag + '</label>';
}).join('') + (hidden ? '<span class="muted picker-hidden">' + hidden + ' selected pool(s) hidden by filters</span>' : '');
renderTrendsLiquidityStrip();
}

function onTrendsPoolToggle(checkbox) {
const address = checkbox.value;
if (checkbox.checked) {
if (trendsSelectedPools.size >= TRENDS_MAX_POOLS) {
checkbox.checked = false;
const msg = 'You can compare up to ' + TRENDS_MAX_POOLS + ' pools at a time.';
document.getElementById('trends-status').textContent = msg;
const ss = document.getElementById('share-status'); if (ss) ss.textContent = msg;
return;
}
trendsSelectedPools.add(address);
} else {
trendsSelectedPools.delete(address);
}
renderTrendsPoolPicker();
if (typeof renderSharePicker === 'function') { renderSharePicker(); renderShare(); }
}

function toggleAllTrendsPools() {
const view = applyPickerView(pickerPools(), sourceFilter.trends);
const allSelected = view.length > 0 && view.slice(0, TRENDS_MAX_POOLS).every(p => trendsSelectedPools.has(p.address));
trendsSelectedPools.clear();
if (!allSelected) {
view.slice(0, TRENDS_MAX_POOLS).forEach(p => trendsSelectedPools.add(p.address));
if (view.length > TRENDS_MAX_POOLS) {
document.getElementById('trends-status').textContent = 'Only the first ' + TRENDS_MAX_POOLS + ' pools shown were selected.';
}
}
renderTrendsPoolPicker();
if (typeof renderSharePicker === 'function') { renderSharePicker(); renderShare(); }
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
Array.from(trendsSelectedPools).forEach(addr => {
if (!selected.some(p => p.address === addr) && trendsExtraPools.has(addr)) selected.push(trendsExtraPools.get(addr));
});
if (selected.length === 0) {
strip.innerHTML = '';
return;
}
strip.innerHTML = selected.map(p => (
'<div class="trends-liquidity-card">' +
'<div class="label">' + escHtml(p.name) + '</div>' +
'<div class="value">' + fmtUsd(p.liquidity_usd) + '</div>' +
'<div class="note">Current liquidity — not a trend. No historical reserve data.</div>' +
'</div>'
)).join('');
}

function colorForAddress(address, series) {
const idx = series.findIndex(s => s.address === address);
return TRENDS_COLORS[(idx >= 0 ? idx : 0) % TRENDS_COLORS.length];
}

function renderTrendsLegend(series) {
const wrap = document.getElementById('trends-chart-legend');
wrap.innerHTML = '';
if (!series || series.length === 0) return;
series.forEach(s => {
const color = colorForAddress(s.address, series);
const item = document.createElement('span');
item.dataset.addr = s.address;
item.className = 'trends-legend-item' + (trendsHiddenSeries.has(s.address) ? ' is-hidden' : '') + (trendsActiveSeries === s.address ? ' is-active' : '');
if (!(s.points && s.points.length >= 2)) item.style.opacity = '0.5';
item.addEventListener('click', () => toggleSeriesVisibility(s.address));
item.addEventListener('mouseenter', () => highlightSeries(s.address));
item.addEventListener('mouseleave', () => clearHighlight());
const dot = document.createElement('span');
dot.className = 'trends-legend-dot';
dot.style.background = color;
item.appendChild(dot);
item.appendChild(document.createTextNode((s.name || s.address) + ' (' + (s.mode === 'sample' ? 'SAMPLE' : (s.mode === 'unavailable' ? 'unavailable' : 'live')) + ')'));
wrap.appendChild(item);
});
}

function toggleSeriesVisibility(address) {
if (trendsHiddenSeries.has(address)) trendsHiddenSeries.delete(address);
else trendsHiddenSeries.add(address);
renderTrendsChart(lastTrendsSeries);
}

function highlightSeries(address) {
trendsActiveSeries = address;
document.querySelectorAll('.trends-legend-item').forEach(el => {
el.classList.toggle('is-active', el.dataset.addr === address);
});
if (!lastTrendsChartState) return;
lastTrendsChartState.normalized.forEach(s => {
const path = document.getElementById(sanitizeId(s.address));
if (!path) return;
const isActive = s.address === address;
path.setAttribute('opacity', isActive ? '1' : '0.22');
path.setAttribute('stroke-width', isActive ? '3.5' : '2.5');
});
}

function clearHighlight() {
trendsActiveSeries = null;
document.querySelectorAll('.trends-legend-item').forEach(el => el.classList.remove('is-active'));
if (!lastTrendsChartState) return;
lastTrendsChartState.normalized.forEach(s => {
const path = document.getElementById(sanitizeId(s.address));
if (!path) return;
path.setAttribute('opacity', '1');
path.setAttribute('stroke-width', '2.5');
});
}

function sanitizeId(address) { return 'tp-' + address.replace(/[^a-zA-Z0-9]/g, ''); }

function renderTrendsChart(series) {
lastTrendsSeries = series;
const svg = document.getElementById('trends-chart');
const width = 960, height = 320;
const padding = { top: 20, right: 74, bottom: 26, left: 54 };
const plottable = series.filter(s => s.points && s.points.length >= 2 && !trendsHiddenSeries.has(s.address));
if (plottable.length === 0) {
svg.innerHTML = '<text x="' + (width / 2) + '" y="' + (height / 2) + '" fill="#726f63" font-size="13" text-anchor="middle">Not enough history to chart (need at least 2 points per pool).</text>';
renderTrendsLegend(series);
lastTrendsChartState = null;
return;
}
const normalized = plottable.map(s => {
const base = s.points[0].value;
const times = s.points.map(p => new Date(p.t).getTime());
const pct = s.points.map(p => (base ? ((p.value - base) / base) * 100 : 0));
return { address: s.address, name: s.name, times: times, pct: pct, values: s.points.map(p => p.value) };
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
parts.push('<line x1="' + padding.left + '" y1="' + y.toFixed(1) + '" x2="' + (width - padding.right) + '" y2="' + y.toFixed(1) + '" stroke="' + (isZero ? '#c9c4b2' : '#e7e3d6') + '" stroke-width="' + (isZero ? '2' : '1') + '" ' + (isZero ? 'stroke-dasharray="3 3"' : '') + ' />');
parts.push('<text x="' + (padding.left - 8) + '" y="' + (y + 4).toFixed(1) + '" fill="#726f63" font-size="11" text-anchor="end">' + (v > 0 ? '+' : '') + v + '%</text>');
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
parts.push('<line x1="' + x.toFixed(1) + '" y1="' + padding.top + '" x2="' + x.toFixed(1) + '" y2="' + (height - padding.bottom) + '" stroke="#e7e3d6" stroke-width="1" stroke-dasharray="3 4" />');
const anchor = i === 0 ? 'start' : (i === vDivs ? 'end' : 'middle');
parts.push('<text x="' + x.toFixed(1) + '" y="' + (height - 8) + '" fill="#726f63" font-size="11" text-anchor="' + anchor + '">' + fmtAxisTime(t) + '</text>');
}
normalized.forEach(s => {
const color = colorForAddress(s.address, series);
const isActive = !trendsActiveSeries || trendsActiveSeries === s.address;
const opacity = isActive ? 1 : 0.22;
const strokeWidth = trendsActiveSeries === s.address ? 3.5 : 2.5;
const d = s.times.map((t, i) => (i === 0 ? 'M' : 'L') + xFor(t).toFixed(1) + ',' + yFor(s.pct[i]).toFixed(1)).join(' ');
parts.push('<path id="' + sanitizeId(s.address) + '" data-address="' + escHtml(s.address) + '" d="' + d + '" fill="none" stroke="' + color + '" stroke-width="' + strokeWidth + '" opacity="' + opacity + '" style="transition: opacity 0.15s ease;" />');
const lastIdx = s.times.length - 1;
const lastX = xFor(s.times[lastIdx]);
const lastY = yFor(s.pct[lastIdx]);
parts.push('<circle cx="' + lastX.toFixed(1) + '" cy="' + lastY.toFixed(1) + '" r="3.5" fill="' + color + '" opacity="' + opacity + '" />');
// End-of-line value label: this pool's total % change over the range.
const lastPct = s.pct[lastIdx];
parts.push('<text x="' + (lastX + 8).toFixed(1) + '" y="' + (lastY + 4).toFixed(1) + '" fill="' + color + '" font-size="12" font-weight="700" opacity="' + opacity + '">' + (lastPct >= 0 ? '+' : '') + lastPct.toFixed(1) + '%</text>');
});
parts.push('<g id="chart-crosshair"></g>');
svg.innerHTML = parts.join('');
renderTrendsLegend(series);
lastTrendsChartState = { normalized: normalized, minT: minT, maxT: maxT, xFor: xFor, yFor: yFor, padding: padding, plotW: plotW, plotH: plotH, series: series };
attachChartHover();
}

function attachChartHover() {
const svg = document.getElementById('trends-chart');
const wrap = document.getElementById('trends-chart-wrap');
const tooltip = document.getElementById('trends-tooltip');
if (!svg || !lastTrendsChartState) return;
svg.onmousemove = function(evt) {
const state = lastTrendsChartState;
if (!state) return;
const rect = svg.getBoundingClientRect();
const scaleX = 960 / rect.width;
const scaleY = 320 / rect.height;
const mouseXpx = evt.clientX - rect.left;
const mouseYpx = evt.clientY - rect.top;
let t = state.minT + ((mouseXpx * scaleX - state.padding.left) / state.plotW) * (state.maxT - state.minT);
t = Math.max(state.minT, Math.min(state.maxT, t));
// Nearest index per series (by time), then find series nearest to cursor vertically for live-highlight.
let nearestAddr = null, nearestDist = Infinity;
const rows = state.normalized.map(s => {
let bestI = 0, bestDiff = Infinity;
s.times.forEach((st, i) => { const diff = Math.abs(st - t); if (diff < bestDiff) { bestDiff = diff; bestI = i; } });
const y = state.yFor(s.pct[bestI]);
const dist = Math.abs(mouseYpx * scaleY - y);
if (dist < nearestDist) { nearestDist = dist; nearestAddr = s.address; }
return { address: s.address, name: s.name, value: s.values[bestI], pct: s.pct[bestI], t: s.times[bestI] };
});
// crosshair line + dots
const x = state.xFor(rows[0] ? rows[0].t : t);
const crossParts = ['<line x1="' + x.toFixed(1) + '" y1="' + state.padding.top + '" x2="' + x.toFixed(1) + '" y2="' + (320 - state.padding.bottom) + '" stroke="#b7b19f" stroke-width="1" stroke-dasharray="4 3" />'];
rows.forEach(r => {
const color = colorForAddress(r.address, state.series);
const y = state.yFor(r.pct);
crossParts.push('<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="4" fill="' + color + '" stroke="#ffffff" stroke-width="1.5" />');
});
const crosshairEl = document.getElementById('chart-crosshair');
if (crosshairEl) crosshairEl.innerHTML = crossParts.join('');
// live line highlight based on cursor proximity (only when no legend-driven hover active)
if (!trendsActiveSeries) {
state.normalized.forEach(s => {
const path = document.getElementById(sanitizeId(s.address));
if (!path) return;
const isNear = s.address === nearestAddr;
path.setAttribute('opacity', isNear ? '1' : '0.3');
path.setAttribute('stroke-width', isNear ? '3.5' : '2.5');
});
}
// tooltip content
const d = new Date(rows[0] ? rows[0].t : t);
const timeLabel = d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
let ttHtml = '<div class="tt-time">' + timeLabel + '</div>';
rows.forEach(r => {
const color = colorForAddress(r.address, state.series);
const pctText = (r.pct >= 0 ? '+' : '') + r.pct.toFixed(1) + '%';
ttHtml += '<div class="tt-row"><span class="tt-dot" style="background:' + color + '"></span><strong>' + escHtml(r.name || r.address) + '</strong>&nbsp;' + fmtUsd(r.value) + ' (' + pctText + ')</div>';
});
tooltip.innerHTML = ttHtml;
tooltip.classList.add('visible');
const wrapRect = wrap.getBoundingClientRect();
let left = mouseXpx + 16;
if (left + 220 > wrapRect.width) left = mouseXpx - 236;
tooltip.style.left = Math.max(4, left) + 'px';
tooltip.style.top = '14px';
};
svg.onmouseleave = function() {
const crosshairEl = document.getElementById('chart-crosshair');
if (crosshairEl) crosshairEl.innerHTML = '';
tooltip.classList.remove('visible');
if (!trendsActiveSeries && lastTrendsChartState) {
lastTrendsChartState.normalized.forEach(s => {
const path = document.getElementById(sanitizeId(s.address));
if (!path) return;
path.setAttribute('opacity', '1');
path.setAttribute('stroke-width', '2.5');
});
}
};
}

function renderTrendsTable(series, metric) {
const body = document.getElementById('trends-table-body');
if (!series || series.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="7" class="empty-state">No data.</td></tr>';
return;
}
body.innerHTML = series.map(s => {
const pctText = (s.pct_change === null || s.pct_change === undefined)
? (s.mode === 'unavailable' ? 'unavailable' : (s.insufficient_history ? 'n/a — insufficient history' : 'n/a'))
: (s.pct_change >= 0 ? '+' : '') + s.pct_change.toFixed(2) + '%';
const sourceBadge = s.mode === 'sample' ? 'SAMPLE' : (s.mode === 'unavailable' ? 'unavailable' : 'live');
return '<tr>' +
'<td data-label="Pool"><strong>' + escHtml(s.name || s.address) + '</strong></td>' +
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
const noHistory = series.filter(s => s.insufficient_history && s.mode !== 'unavailable');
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
const unavailCount = series.filter(s => s.mode === 'unavailable').length;
if (sampleCount === series.length) {
observations.push('Every series shown here is SAMPLE data — add a live CoinGecko key to see real market history.');
} else if (sampleCount > 0) {
observations.push(sampleCount + ' of ' + series.length + ' series used built-in SAMPLE data.');
}
if (unavailCount > 0) {
observations.push(unavailCount + ' of ' + series.length + ' series could not be loaded (live OHLCV unavailable upstream).');
}
if (observations.length === 0) {
observations.push('No strong signals in ' + metricLabel + ' across the selected pools over ' + trendsSelectedRange + '.');
}
if (observations.length === 1) {
observations.push('Remember: liquidity above is a current snapshot only, not a trend — CoinGecko’s OHLCV endpoint has no historical reserve data.');
}
list.innerHTML = observations.slice(0, 4).map(o => '<li>' + escHtml(o) + '</li>').join('');
}

async function runTrendsAI() {
const btn = document.getElementById('trends-ai-btn');
const card = document.getElementById('trends-ai-card');
const out = document.getElementById('trends-ai-output');
const src = document.getElementById('trends-ai-source');
const addresses = Array.from(trendsSelectedPools);
card.style.display = '';
if (addresses.length === 0) {
src.textContent = '';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">Select at least one pool first, then run the investigation.</p>';
return;
}
const metric = document.getElementById('trends-metric-select').value;
const range = trendsSelectedRange;
btn.disabled = true;
const original = btn.textContent;
btn.textContent = 'Investigating...';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">The agent is reading the chart data...</p>';
try {
const res = await fetch('/api/trends/explain', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ addresses: addresses, metric: metric, range: range }) });
const data = await res.json();
if (data.error) throw new Error(data.error);
src.textContent = data.source === 'gemini' ? '- written by Gemini from the chart data' : '- rule-based summary' + (data.note ? ' (' + data.note + ')' : ' (Gemini unavailable)');
const paras = data.text.split(NL).filter(l => l.trim());
out.innerHTML = '<div class="ai-stamp-row">' + stampHtml(data.generated_at) + '</div>' + paras.map(par => '<p style="margin:8px 0 0;">' + escHtml(par).replace(/^(Comparison:|Watch-outs:)/, '<strong>$1</strong>') + '</p>').join('');
const names = ((data.facts || {}).pools || []).map(p => p.pool);
saveAIResult({
page: 'Trends', title: metric + ' · ' + range + ' · ' + names.length + ' pool(s)', coins: names,
generated_at: data.generated_at, mode: (data.facts || {}).mode,
source_label: data.source === 'gemini' ? 'Google Gemini (' + (data.model || 'model') + ')' : 'Rule-based',
markdown: '**Metric:** ' + metric + ' · **Range:** ' + range + NL + '**Pools:** ' + names.join(', ') + NL + NL + paras.join(NL + NL)
});
} catch (err) {
src.textContent = '';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">The investigation failed: ' + escHtml(err.message) + '</p>';
} finally {
btn.disabled = false;
btn.textContent = original;
}
}
let trendsSortKey = 'change';
let trendsSortDir = -1;
let lastTrendsMetric = 'price';
function trendsSortValue(s) {
if (trendsSortKey === 'change') return (s.pct_change === null || s.pct_change === undefined) ? null : s.pct_change;
if (trendsSortKey === 'end') return (s.end === null || s.end === undefined) ? null : s.end;
if (trendsSortKey === 'start') return (s.start === null || s.start === undefined) ? null : s.start;
if (trendsSortKey === 'high') return (s.high === null || s.high === undefined) ? null : s.high;
if (trendsSortKey === 'low') return (s.low === null || s.low === undefined) ? null : s.low;
if (trendsSortKey === 'range') {
if (s.high === null || s.high === undefined || s.low === null || s.low === undefined || !s.start) return null;
return (s.high - s.low) / Math.abs(s.start) * 100;
}
return null;
}
function sortedTrendsSeries(series) {
const arr = (series || []).slice();
arr.sort((a, b) => {
const va = trendsSortValue(a), vb = trendsSortValue(b);
if (va === null && vb === null) return 0;
if (va === null) return 1;
if (vb === null) return -1;
return (va - vb) * trendsSortDir;
});
return arr;
}
const TRENDS_TH_LABELS = { start: 'Start', end: 'End', change: '% Change', high: 'High', low: 'Low' };
function updateTrendsHeaderIndicators() {
Object.keys(TRENDS_TH_LABELS).forEach(k => {
const th = document.getElementById('th-sort-' + k);
if (!th) return;
th.innerHTML = TRENDS_TH_LABELS[k] + (trendsSortKey === k ? '<span class="sort-arrow">' + (trendsSortDir === -1 ? '∨' : '∧') + '</span>' : '');
});
}
function onTrendsHeaderSort(key) {
if (trendsSortKey === key) { trendsSortDir = trendsSortDir * -1; }
else { trendsSortKey = key; trendsSortDir = -1; }
updateTrendsHeaderIndicators();
if (!lastTrendsSeries || !lastTrendsSeries.length) return;
const sorted = sortedTrendsSeries(lastTrendsSeries);
renderTrendsChart(sorted);
renderTrendsTable(sorted, lastTrendsMetric);
renderTrendsInsights(sorted, lastTrendsMetric);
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
lastTrendsMetric = metric;
const sorted = sortedTrendsSeries(series);
renderTrendsChart(sorted);
renderTrendsTable(sorted, metric);
renderTrendsInsights(sorted, metric);
} catch (err) {
status.textContent = 'Failed to load trends: ' + err;
}
}
// ---------------------------------------------------------------------------
// Page-load flourishes: scribble circle + underline draw themselves on,
// scroll-reveal for sections, and the animated hero stat counters above.
// ---------------------------------------------------------------------------
function initDrawOnLoad() {
document.querySelectorAll('svg.scribble-circle path, svg.underline-stroke path').forEach(path => {
const len = path.getTotalLength();
path.style.strokeDasharray = len;
path.style.strokeDashoffset = len;
// Force a reflow so the browser registers the starting offset before animating.
path.getBoundingClientRect();
requestAnimationFrame(() => { path.style.strokeDashoffset = 0; });
});
}

function initScrollReveal() {
const targets = document.querySelectorAll('.reveal');
if (!('IntersectionObserver' in window)) {
targets.forEach(el => el.classList.add('is-visible'));
return;
}
const observer = new IntersectionObserver((entries) => {
entries.forEach(entry => {
if (entry.isIntersecting) {
entry.target.classList.add('is-visible');
observer.unobserve(entry.target);
}
});
}, { threshold: 0, rootMargin: '0px 0px -40px 0px' });
targets.forEach(el => observer.observe(el));
setTimeout(() => {
targets.forEach(el => {
const r = el.getBoundingClientRect();
if (r.top < window.innerHeight && r.bottom > 0) el.classList.add('is-visible');
});
}, 1200);
}

function initPageFlourishes() {
initDrawOnLoad();
initScrollReveal();
}

if (document.readyState === 'loading') {
document.addEventListener('DOMContentLoaded', initPageFlourishes);
} else {
initPageFlourishes();
}
loadScout();

// ---------------------------------------------------------------------------
// Token detail view — opened from a Scout pool name/Diligence pill, or from
// the "Open token detail" button after running Diligence. Reuses the
// existing /api/diligence, /api/trends and /api/scout data only; no new
// endpoints. Shown by swapping .tab-content visibility directly (it is not
// one of the three nav tabs), remembering which tab to return to on Back.
// ---------------------------------------------------------------------------
let detailPreviousTab = 'scout';
let detailCurrentTokenAddress = null;
let detailMainPoolAddress = null;
let detailCurrentRange = '1H';
let detailPoolAddress = null;
let lastDetailChartState = null;
const DETAIL_STAT_FIELDS = [
  ['price_usd', 'Price'],
  ['market_cap_usd', 'Market cap'],
  ['fdv_usd', 'FDV'],
  ['liquidity_usd', 'Total Token Liquidity (All Pools)'],
  ['volume_24h_usd', '24h Volume'],
  ['gt_score', 'GT Score'],
  ['pool_age_hours', 'Oldest pool age'],
];


const BREAKDOWN_LABELS = [['liquidity', 'Liquidity'], ['age', 'Age'], ['volume', 'Volume'], ['activity', 'Activity'], ['data', 'Data']];
function breakdownChips(pool) {
  const bd = pool.breakdown || {};
  const chips = BREAKDOWN_LABELS.filter(([k]) => scoringCriteria[k] && (bd[k] || 0) < 0).map(([k, label]) => '<span class="bd-chip">' + label + ' ' + bd[k] + '</span>').join('');
  const offWithDed = BREAKDOWN_LABELS.some(([k]) => !scoringCriteria[k] && (bd[k] || 0) < 0);
  const fallback = offWithDed ? '<span class="bd-chip bd-off">Some criteria off</span>' : '<span class="bd-chip bd-ok">All factors clear</span>';
  return '<div class="breakdown-chips">' + (chips || fallback) + '</div>';
}
function breakdownBars(pool) {
  const bd = pool.breakdown || {};
  const rows = BREAKDOWN_LABELS.map(([k, label]) => {
    const v = bd[k] || 0;
    const pct = Math.min(100, Math.abs(v) / 40 * 100);
    return '<div class="bd-row' + (v === 0 ? ' bd-zero' : '') + (scoringCriteria[k] ? '' : ' bd-off') + '"><span class="bd-label">' + label + '</span><span class="bd-track"><span class="bd-fill" style="display:block;width:' + pct + '%"></span></span><span class="bd-val">' + v + '</span></div>';
  }).join('');
  return '<div class="bd-list">' + rows + '</div>';
}

function openTokenDetailFromScout(poolAddress) {
  const pool = scoutData.find(p => p.address === poolAddress) || scoutFeedFind(poolAddress);
  const target = (pool && pool.token_address) || poolAddress;
  openTokenDetail(target, 'scout');
}

// Note: Scout's pool-name link and Diligence pill now open the token detail
// view directly (openTokenDetailFromScout, above) instead of jumping to the
// Diligence tab. The Diligence tab itself is unchanged and still works via
// its own address input + "Run due diligence" button.

function openTokenDetail(tokenAddress, previousTab) {
  if (!tokenAddress) return;
  detailPreviousTab = previousTab || detailPreviousTab || 'scout';
  document.querySelectorAll('.tab-content').forEach(el => el.classList.remove('active'));
  document.getElementById('tab-detail').classList.add('active');
  loadTokenDetail(tokenAddress);
}

function backFromDetail() {
  document.querySelectorAll('.tab-content').forEach(el => el.classList.remove('active'));
  const target = document.getElementById('tab-' + detailPreviousTab) || document.getElementById('tab-scout');
  target.classList.add('active');
}

async function loadTokenDetail(tokenAddress) {
  detailCurrentTokenAddress = tokenAddress;
  detailPoolAddress = null;
  document.getElementById('detail-error').textContent = '';
  document.getElementById('detail-token-name').textContent = '…';
  document.getElementById('detail-token-symbol').textContent = '—';
  const modeBadge = document.getElementById('detail-mode-badge');
  modeBadge.textContent = '—';
  modeBadge.className = 'mode-badge';
  document.getElementById('detail-token-address').textContent = tokenAddress;
  document.getElementById('detail-copy-btn').setAttribute('data-copy', tokenAddress);
  document.getElementById('detail-scout-risk-card').style.display = 'none';
  document.getElementById('detail-scout-risk-card').innerHTML = '';
  resetDetailPools(tokenAddress);
  document.getElementById('detail-pools-body').innerHTML = '<tr class="skeleton-row"><td colspan="6"><div class="skeleton-bar"></div></td></tr>';
  document.getElementById('detail-chart-status').textContent = 'Loading…';
  renderDetailChartEmpty();
  renderDetailStatSkeleton();
  try {
    const res = await fetch('/api/diligence/' + encodeURIComponent(tokenAddress));
    const data = await res.json();
    if (data.error) {
      document.getElementById('detail-error').textContent = data.error;
      document.getElementById('detail-stat-grid').innerHTML = '';
      document.getElementById('detail-pools-body').innerHTML = '<tr class="empty-row"><td colspan="6" class="empty-state">No pools found for this token.</td></tr>';
      document.getElementById('detail-chart-status').textContent = '';
      return;
    }
    renderDetailHeader(data);
    renderDetailStatCards(data.memo);
    const pools = data.memo.pools || [];
    renderDetailPoolsTable(pools);
    renderDetailScoutRisk(data.token_address);
    const __ap = document.getElementById('detail-agent-panel');
    if (__ap) { __ap.style.display = ''; document.getElementById('agent-output').innerHTML = '<p class="muted" style="margin:8px 0 0;">Press the Run AI investigation button to have the agent research this token.</p>'; }
    if (pools.length > 0) {
      const best = pools.slice().sort((a, b) => (Number(b.liquidity_usd) || 0) - (Number(a.liquidity_usd) || 0))[0];
      detailPoolAddress = best.address;
      loadDetailChart();
    } else {
      detailPoolAddress = null;
      document.getElementById('detail-chart-status').textContent = 'No pool data available for a price chart.';
      renderDetailChartEmpty();
    }
  } catch (err) {
    document.getElementById('detail-error').textContent = 'Failed to load token detail: ' + err;
  }
}

function renderDetailHeader(data) {
  const memo = data.memo;
  document.getElementById('detail-token-name').textContent = (memo.name && memo.name.value) || data.token_address;
  document.getElementById('detail-token-symbol').textContent = (memo.symbol && memo.symbol.value) || '—';
  const modeBadge = document.getElementById('detail-mode-badge');
  const isLive = data.mode === 'live';
  modeBadge.textContent = isLive ? 'LIVE' : 'SAMPLE';
  modeBadge.className = 'mode-badge ' + (isLive ? 'mode-live' : 'mode-sample');
  document.getElementById('detail-token-address').textContent = data.token_address;
  document.getElementById('detail-copy-btn').setAttribute('data-copy', data.token_address);
}

function renderDetailStatSkeleton() {
  const grid = document.getElementById('detail-stat-grid');
  let html = '';
  for (let i = 0; i < DETAIL_STAT_FIELDS.length; i++) {
    html += '<div class="memo-card stat-card skeleton-card"><div class="skeleton-bar w60"></div><div class="skeleton-bar w90"></div><div class="skeleton-bar w40"></div></div>';
  }
  grid.innerHTML = html;
}

function renderDetailStatCards(memo) {
  const grid = document.getElementById('detail-stat-grid');
  grid.innerHTML = '';
  DETAIL_STAT_FIELDS.forEach(([key, label]) => {
    const field = memo[key];
    const card = document.createElement('div');
    card.className = 'memo-card stat-card';
    const value = field ? fmtMemoValue(key, field.value) : 'n/a';
    const source = field ? field.source : 'n/a';
    const shownLabel = liquidityLabel(key, field, label);  // FIX-11
    // FIX-13: label / value / source are escaped like every other card
    card.innerHTML = `
<div class="label">${escHtml(shownLabel)}</div>
<div class="value" data-stat-key="${escHtml(key)}">${escHtml(value)}</div>
<div class="source">source: ${escHtml(source)}</div>
`;
    grid.appendChild(card);
  });
  animateDetailStatCards(memo);
}

function animateDetailStatCards(memo) {
  DETAIL_STAT_FIELDS.forEach(([key]) => {
    const field = memo[key];
    if (!field) return;
    const num = Number(field.value);
    if (field.value === null || field.value === undefined || typeof field.value === 'boolean' || Number.isNaN(num)) return;
    const valueEl = document.querySelector('.value[data-stat-key="' + key + '"]');
    if (!valueEl) return;
    const duration = 700;
    const start = performance.now();
    function tick(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      valueEl.textContent = fmtMemoValue(key, num * eased);
      if (t < 1) requestAnimationFrame(tick);
      else valueEl.textContent = fmtMemoValue(key, field.value);
    }
    requestAnimationFrame(tick);
  });
}

// ---------- v3.1: token detail "Pools for this token" - client-side sorting ----------
// Same interaction as the Scout table (sortScout / updateSortIndicators): the first
// click on a header sorts descending, the next click flips direction, and the
// active column shows a gold triangle. Sorting runs over the pools already loaded
// for this token (no refetch) and reuses sortPools/getSortValue, so missing values
// always go last. No field = the API's default ranking. State is in memory only
// (no new localStorage key). The chart range buttons never re-render this table,
// so the chosen order survives them; it resets when a different token is opened.
const DETAIL_POOL_SORT_FIELDS = ['liquidity', 'volume', 'price', 'change', 'age'];
let detailPoolsData = null;
let detailPoolsSort = { field: '', dir: -1 };
let detailPoolsToken = null;
function resetDetailPools(tokenAddress) {
  if (tokenAddress !== detailPoolsToken) detailPoolsSort = { field: '', dir: -1 };
  detailPoolsToken = tokenAddress;
  detailPoolsData = null;
  updateDetailPoolSortIndicators();
}
function updateDetailPoolSortIndicators() {
  DETAIL_POOL_SORT_FIELDS.forEach(f => {
    const on = detailPoolsSort.field === f;
    const icon = document.getElementById('dsort-icon-' + f);
    if (icon) icon.textContent = on ? (detailPoolsSort.dir === 1 ? '▲' : '▼') : '';
    const th = document.getElementById('dsort-th-' + f);
    if (th) th.setAttribute('aria-sort', on ? (detailPoolsSort.dir === 1 ? 'ascending' : 'descending') : 'none');
  });
}
function sortDetailPools(field) {
  if (DETAIL_POOL_SORT_FIELDS.indexOf(field) === -1) return;
  if (detailPoolsSort.field === field) detailPoolsSort.dir *= -1;
  else detailPoolsSort = { field: field, dir: -1 };
  renderDetailPoolsRows();
}
function renderDetailPoolsRows() {
  updateDetailPoolSortIndicators();
  const body = document.getElementById('detail-pools-body');
  if (!body || detailPoolsData === null) return; // still loading: keep the skeleton row
  if (detailPoolsData.length === 0) {
    body.innerHTML = '<tr class="empty-row"><td colspan="6" class="empty-state">No pools found for this token.</td></tr>';
    return;
  }
  body.innerHTML = sortPools(detailPoolsData, detailPoolsSort).map(p => `
<tr>
<td data-label="Pool"><strong>${escHtml(p.name)}</strong><div class="addr-row"><span class="addr-text">${escHtml(p.address)}</span><button class="copy-btn" type="button" data-copy="${escHtml(p.address)}" onclick="copyAddress(this)" title="Copy address">⧉</button></div></td>
<td data-label="Liquidity">${fmtUsd(p.liquidity_usd)}</td>
<td data-label="24h Volume">${fmtUsd(p.volume_24h_usd)}</td>
<td data-label="Price">${fmtMemoValue('price_usd', p.price_usd)}</td>
<td data-label="24h %">${fmtPctCell(p.price_change_24h_pct)}</td>
<td data-label="Age">${fmtHours(p.age_hours)}</td>
</tr>
`).join('');
}
function renderDetailPoolsTable(pools) {
  (pools || []).forEach(p => { if (p && p.address) trendsExtraPools.set(p.address, { address: p.address, name: p.name, liquidity_usd: p.liquidity_usd }); });
  const mainPool = (pools || []).reduce((best, p) => (p && (best === null || (p.liquidity_usd || 0) > (best.liquidity_usd || 0)) ? p : best), null);
  detailMainPoolAddress = mainPool ? mainPool.address : null;
  detailPoolsData = (pools || []).filter(p => p); // API order = default ranking
  renderDetailPoolsRows();
}


const AGENT_INTERPRETATIONS = {
  liquidity: 'Thin liquidity means prices can move sharply on small trades, and exiting a position may be costly.',
  age: 'Very new pools have little track record; early trading is often dominated by launch speculation.',
  volume: 'Unusual volume relative to liquidity can reflect genuine interest or artificial activity - the ratio alone cannot distinguish the two.',
  activity: 'One-sided buy/sell flow can reflect one-directional demand; it is not, on its own, evidence of manipulation.',
  data: 'Missing market data limits what can be checked; unknown is not the same as safe.'
};
function agentNotes(pool, rs) {
  const bd = pool.breakdown || {};
  let topKey = null, topVal = 0;
  BREAKDOWN_LABELS.forEach(([k]) => { if (scoringCriteria[k] && (bd[k] || 0) < topVal) { topVal = bd[k]; topKey = k; } });
  let obs, interp;
  if (topKey) {
    const label = BREAKDOWN_LABELS.find(([k]) => k === topKey)[1];
    obs = 'Score ' + rs.score + ' (' + rs.verdict + '). Strongest signal: ' + label + ' ' + topVal + '.';
    interp = AGENT_INTERPRETATIONS[topKey];
  } else {
    obs = 'Score ' + rs.score + ' (' + rs.verdict + '). No deductions under the currently selected criteria.';
    interp = 'No strong risk signals appear in the available market data for this pool.';
  }
  const limits = 'This Scout score is a single-point-in-time snapshot of public market data (liquidity, pool age, volume and buy/sell activity). Run the Research Agent below for holder concentration and mint/freeze authority checks; TailLens does not audit contract code.';
  return '<div class="agent-notes"><div class="agent-notes-title">Agent notes</div>' +
    '<div><strong>Observation:</strong> ' + obs + '</div>' +
    '<div><strong>Interpretation:</strong> ' + interp + '</div>' +
    '<div><strong>Limits:</strong> ' + limits + '</div></div>';
}


function escHtml(t) {
  return String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function liquidityLabel(key, field, fallback) {
  // FIX-11: when CoinGecko reports no total_reserve_in_usd the backend falls
  // back to the largest single pool (its source ends in /pools) - say so.
  if (key === 'liquidity_usd' && field && String(field.source || '').endsWith('/pools')) return 'Largest Pool Liquidity';
  return fallback;
}
function addrParam(a) {
  // For addresses interpolated into inline handler arguments: keep only
  // the base58 alphabet a real Solana address can contain.
  return String(a == null ? '' : a).replace(/[^1-9A-HJ-NP-Za-km-z]/g, '');
}
async function runAgent() {
  const btn = document.getElementById('agent-run-btn');
  const out = document.getElementById('agent-output');
  btn.disabled = true;
  btn.textContent = 'Investigating...';
  out.innerHTML = '<p class="muted">Agent is fetching data, scoring and analysing...</p>';
  try {
    const res = await fetch('/api/agent', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token_address: detailCurrentTokenAddress }) });
    const data = await res.json();
    if (!res.ok || data.error) {
      out.innerHTML = '<p class="agent-error">' + escHtml(data.error || 'Agent request failed.') + '</p>';
      return;
    }
    out.innerHTML = renderAgentReport(data);
    const tokenName = (document.getElementById('detail-token-name').textContent || '').trim() || data.token_address;
    saveAIResult({
      page: 'Research Agent', title: tokenName, coins: [tokenName], token: data.token_address,
      generated_at: data.generated_at, mode: data.mode,
      source_label: (data.explanation || {}).source === 'gemini' ? 'Google Gemini' + (data.agent_mode === 'function-calling' ? ' (function calling)' : '') : 'Rule-based',
      markdown: agentMarkdown(data, tokenName)
    });
  } catch (e) {
    out.innerHTML = '<p class="agent-error">Agent request failed: ' + escHtml(e) + '</p>';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run AI investigation';
  }
}
// P3: holder concentration with its methodology - raw figure, identified LP /
// pool share, known staked share and the unclassified remainder, each as a
// separate labelled figure. No adjusted figure is shown unless the backend
// identified LP / staking wallets deterministically.
function holderMethodRows(hc) {
  const pct = v => Number(v).toFixed(2) + '%';
  const methods = arr => (arr || []).map(w => w.method).filter((m, i, a) => a.indexOf(m) === i).join(' + ');
  return [
    ['Raw top-10 holder concentration', pct(hc.raw_top10_pct), hc.raw_source || ''],
    ['Identified LP / pool wallets within the top 10', hc.lp_share_pct != null ? pct(hc.lp_share_pct) : 'none identified', hc.lp_share_pct != null ? (hc.lp_wallets || []).length + ' wallet(s) · ' + methods(hc.lp_wallets) : ''],
    ['Known staked share', hc.staked_share_pct != null ? pct(hc.staked_share_pct) : 'not identified in the data', hc.staked_share_pct != null ? 'CoinGecko-labelled' : ''],
    ['Unclassified remainder', hc.unclassified_pct != null ? pct(hc.unclassified_pct) : 'not established', hc.unclassified_pct != null ? 'raw minus identified LP / staked' : 'no LP / staking wallet could be identified']
  ];
}
function holderMethodHtml(hc) {
  if (!hc || hc.raw_top10_pct == null) return '';
  return '<div class="agent-holders"><div class="agent-holders-head">Holder concentration — methodology</div>' +
    holderMethodRows(hc).map(r => '<div class="hm-row"><span>' + escHtml(r[0]) + '</span><span class="hm-val">' + escHtml(r[1]) + (r[2] ? ' <span class="hm-src">' + escHtml(r[2]) + '</span>' : '') + '</span></div>').join('') +
    '<p class="hm-note">' + escHtml(hc.methodology || '') + '</p></div>';
}
function agentMarkdown(d, tokenName) {
  const conf = d.data_confidence || {};
  const sig = d.signals || {};
  const list = (title, items) => '### ' + title + NL + ((items && items.length) ? items.map(i => '- ' + i).join(NL) : '- None observed.') + NL;
  return '**Token:** ' + tokenName + ' (`' + d.token_address + '`)' + NL +
    '**Score:** ' + (d.score ?? 'n/a') + ' (' + (d.verdict || 'n/a') + ') · **Data confidence:** ' + (conf.level || 'n/a') + ' (' + (conf.present ?? 0) + '/' + (conf.total ?? 5) + ')' +
    (d.price_change_24h_pct != null ? ' · **Main pool 24h change:** ' + d.price_change_24h_pct + '%' : '') + NL + NL +
    '### Research summary' + NL + String((d.explanation || {}).text || '').split(NL).filter(l => l.trim()).join(NL + NL) + NL + NL +
    list('Risk signals', sig.risk) + NL + list('Positive signals', sig.positive) + NL + list('Unknowns', sig.unknowns) + NL +
    (d.holder_concentration && d.holder_concentration.raw_top10_pct != null ? '### Holder concentration — methodology' + NL + holderMethodRows(d.holder_concentration).map(r => '- ' + r[0] + ': ' + r[1] + (r[2] ? ' (' + r[2] + ')' : '')).join(NL) + NL + '- Methodology: ' + d.holder_concentration.methodology + NL + NL : '') +
    '_Tools: ' + (d.steps || []).map(st => st.tool + ' [' + st.status + ']').join(', ') + '_';
}
function renderAgentReport(d) {
  const stepChips = (d.steps || []).map(st => {
    const mark = st.status === 'ok' ? '✓' : ((st.status === 'sample' || st.status === 'fallback' || st.status === 'partial') ? '◐' : '✗');
    return '<span class="agent-step agent-step-' + escHtml(st.status) + '" title="' + escHtml(st.detail || '') + '">' + mark + ' ' + escHtml(st.tool) + '</span>';
  }).join('');
  const sigCol = (title, items, cls) => '<div class="sig-col"><h5 class="' + cls + '">' + title + '</h5>' + (items && items.length ? '<ul>' + items.map(i => '<li>' + escHtml(i) + '</li>').join('') + '</ul>' : '<p class="muted">None observed.</p>') + '</div>';
  const conf = d.data_confidence || {};
  const expl = String((d.explanation || {}).text || '').split(NL).filter(l => l.trim()).map(l => {
    const m = l.match(/^(Observation|Interpretation|Risks|Limits):(.*)$/);
    return m ? '<p><strong>' + m[1] + ':</strong> ' + escHtml(m[2].trim()) + '</p>' : '<p>' + escHtml(l) + '</p>';
  }).join('');
  const explSrc = (d.explanation || {}).source;
  let explLabel;
  if (explSrc === 'gemini') {
    explLabel = 'AI-generated by Google Gemini from the data above';
  } else if (d.agent_mode === 'pipeline-partial') {
    explLabel = 'Rule-based summary (partial report — time budget reached)';
  } else {
    const explStep = (d.steps || []).find(st => String(st.tool || '').indexOf('generate_explanation') === 0);
    const explDetail = String((explStep && explStep.detail) || '');
    explLabel = (!explDetail || explDetail.indexOf('GEMINI_API_KEY not set') !== -1)
      ? 'Rule-based summary (Gemini not configured)'
      : 'Rule-based summary (Gemini failed)';
  }
  return '<div class="agent-steps">' + stepChips + '</div>' +
    '<div class="agent-meta muted">' + stampHtml(d.generated_at) + ' · Mode: ' + escHtml(d.mode) + ' · Data confidence: <strong>' + escHtml(conf.level || 'n/a') + '</strong> (' + (conf.present ?? 0) + '/' + (conf.total ?? 5) + ' core fields present)' + (d.price_change_24h_pct != null ? ' · Main pool 24h price change: ' + escHtml(d.price_change_24h_pct) + '%' : '') + (d.agent_mode === 'function-calling' ? ' · Planning: Gemini function calling (model-chosen tools)' : '') + '</div>' +
    '<div class="signals-grid">' + sigCol('Risk signals', (d.signals || {}).risk, 'sig-risk') + sigCol('Positive signals', (d.signals || {}).positive, 'sig-pos') + sigCol('Unknowns', (d.signals || {}).unknowns, 'sig-unk') + '</div>' +
    holderMethodHtml(d.holder_concentration) +
    '<div class="agent-expl"><div class="agent-expl-head">Research summary · ' + explLabel + '</div>' + expl + '</div>';
}
function renderDetailScoutRisk(tokenAddress) {
  const card = document.getElementById('detail-scout-risk-card');
  let matches = (scoutData || []).filter(p => p.token_address === tokenAddress);
  if (matches.length === 0 && scoutFeedPools) matches = scoutFeedPools.filter(p => p.token_address === tokenAddress);
  if (matches.length === 0) {
    card.style.display = 'none';
    card.innerHTML = '';
    return;
  }
  const pool = matches.slice().sort((a, b) => (Number(b.liquidity_usd) || 0) - (Number(a.liquidity_usd) || 0))[0];
  const rs = rescore(pool);
  card.style.display = '';
  card.innerHTML = `
<div class="label">Scout risk</div>
<div class="score-row"><span class="score">${fmtScore(rs.score)}</span><span class="verdict ${verdictClass(rs.verdict)}">${rs.verdict}</span></div>
<ul class="reasons">${rs.reasons.map(r => '<li>' + escHtml(r) + '</li>').join('')}</ul>
${breakdownBars(pool)}
${agentNotes(pool, rs)}
<div class="muted" style="margin-top:6px;">From Scout pool: ${escHtml(pool.name)}</div>
`;
}

function setDetailRange(range, btnEl) {
  detailCurrentRange = range;
  document.querySelectorAll('#detail-range-group button').forEach(b => b.classList.remove('active'));
  if (btnEl) btnEl.classList.add('active');
  loadDetailChart();
}

async function loadDetailChart() {
  const status = document.getElementById('detail-chart-status');
  if (!detailPoolAddress) {
    renderDetailChartEmpty();
    return;
  }
  status.textContent = 'Loading…';
  try {
    const url = '/api/trends?addresses=' + encodeURIComponent(detailPoolAddress) + '&metric=price&range=' + encodeURIComponent(detailCurrentRange);
    const res = await fetch(url);
    const data = await res.json();
    if (data.error || !data.series || data.series.length === 0) {
      status.textContent = data.error ? ('Failed: ' + data.error) : 'No chart data available.';
      renderDetailChartEmpty();
      return;
    }
    const series = data.series[0];
    status.textContent = series.mode === 'live' ? 'Live from CoinGecko' : 'SAMPLE data';
    renderDetailChart(series);
    renderDetailPctBadge(series);
  } catch (err) {
    status.textContent = 'Failed to load chart: ' + err;
  }
}

function renderDetailPctBadge(series) {
  const badge = document.getElementById('detail-pct-badge');
  if (!series || series.pct_change === null || series.pct_change === undefined) {
    badge.textContent = series && series.insufficient_history ? 'n/a — insufficient history' : 'n/a';
    badge.className = 'pct-badge';
    return;
  }
  const up = series.pct_change >= 0;
  badge.textContent = (up ? '+' : '') + series.pct_change.toFixed(2) + '% (' + detailCurrentRange + ')';
  badge.className = 'pct-badge ' + (up ? 'pct-up' : 'pct-down');
}

function renderDetailChart(series) {
  const svg = document.getElementById('detail-chart');
  const width = 960, height = 280;
  const padding = { top: 20, right: 20, bottom: 26, left: 64 };
  const points = (series.points || []).filter(p => p.value !== null && p.value !== undefined);
  if (points.length < 2) {
    renderDetailChartEmpty();
    return;
  }
  const times = points.map(p => new Date(p.t).getTime());
  const values = points.map(p => p.value);
  let minV = Math.min(...values), maxV = Math.max(...values);
  let minT = Math.min(...times), maxT = Math.max(...times);
  if (minV === maxV) { const bump = Math.abs(minV) * 0.01 || 1; minV -= bump; maxV += bump; }
  const padAmt = (maxV - minV) * 0.08;
  minV -= padAmt; maxV += padAmt;
  if (minT === maxT) { minT -= 1; maxT += 1; }
  const plotW = width - padding.left - padding.right;
  const plotH = height - padding.top - padding.bottom;
  const xFor = t => padding.left + ((t - minT) / (maxT - minT)) * plotW;
  const yFor = v => padding.top + plotH - ((v - minV) / (maxV - minV)) * plotH;
  const parts = [];
  const gridDivs = 4;
  for (let i = 0; i <= gridDivs; i++) {
    const v = minV + ((maxV - minV) * i) / gridDivs;
    const y = yFor(v);
    parts.push('<line x1="' + padding.left + '" y1="' + y.toFixed(1) + '" x2="' + (width - padding.right) + '" y2="' + y.toFixed(1) + '" stroke="#e7e3d6" stroke-width="1" />');
    parts.push('<text x="' + (padding.left - 8) + '" y="' + (y + 4).toFixed(1) + '" fill="#726f63" font-size="11" text-anchor="end">' + fmtUsd(v) + '</text>');
  }
  const spanMs = maxT - minT;
  const fmtAxisTime = t => {
    const d = new Date(t);
    if (spanMs <= 2 * 24 * 3600 * 1000) return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    return (d.getMonth() + 1) + '/' + d.getDate();
  };
  const vDivs = 4;
  for (let i = 0; i <= vDivs; i++) {
    const t = minT + (spanMs * i) / vDivs;
    const x = xFor(t);
    parts.push('<line x1="' + x.toFixed(1) + '" y1="' + padding.top + '" x2="' + x.toFixed(1) + '" y2="' + (height - padding.bottom) + '" stroke="#e7e3d6" stroke-width="1" />');
    const anchor = i === 0 ? 'start' : (i === vDivs ? 'end' : 'middle');
    parts.push('<text x="' + x.toFixed(1) + '" y="' + (height - 8) + '" fill="#726f63" font-size="11" text-anchor="' + anchor + '">' + fmtAxisTime(t) + '</text>');
  }
  const d = times.map((t, i) => (i === 0 ? 'M' : 'L') + xFor(t).toFixed(1) + ',' + yFor(values[i]).toFixed(1)).join(' ');
  parts.push('<path d="' + d + '" fill="none" stroke="#d1382f" stroke-width="2.5" />');
  const lastX = xFor(times[times.length - 1]);
  const lastY = yFor(values[values.length - 1]);
  parts.push('<circle cx="' + lastX.toFixed(1) + '" cy="' + lastY.toFixed(1) + '" r="3.5" fill="#d1382f" />');
  parts.push('<g id="detail-crosshair"></g>');
  svg.innerHTML = parts.join('');
  lastDetailChartState = { times: times, values: values, minT: minT, maxT: maxT, xFor: xFor, yFor: yFor, padding: padding, plotW: plotW, plotH: plotH, firstValue: values[0] };
  attachDetailChartHover();
}

function renderDetailChartEmpty() {
  const svg = document.getElementById('detail-chart');
  if (svg) svg.innerHTML = '<text x="480" y="140" fill="#726f63" font-size="13" text-anchor="middle">No chart data available.</text>';
  lastDetailChartState = null;
  const badge = document.getElementById('detail-pct-badge');
  if (badge) { badge.textContent = '—'; badge.className = 'pct-badge'; }
}

function attachDetailChartHover() {
  const svg = document.getElementById('detail-chart');
  const wrap = document.getElementById('detail-chart-wrap');
  const tooltip = document.getElementById('detail-chart-tooltip');
  if (!svg || !lastDetailChartState) return;
  svg.onmousemove = function(evt) {
    const state = lastDetailChartState;
    if (!state) return;
    const rect = svg.getBoundingClientRect();
    const scaleX = 960 / rect.width;
    const mouseXpx = evt.clientX - rect.left;
    let t = state.minT + ((mouseXpx * scaleX - state.padding.left) / state.plotW) * (state.maxT - state.minT);
    t = Math.max(state.minT, Math.min(state.maxT, t));
    let bestI = 0, bestDiff = Infinity;
    state.times.forEach((st, i) => { const diff = Math.abs(st - t); if (diff < bestDiff) { bestDiff = diff; bestI = i; } });
    const x = state.xFor(state.times[bestI]);
    const y = state.yFor(state.values[bestI]);
    const crosshairEl = document.getElementById('detail-crosshair');
    if (crosshairEl) {
      crosshairEl.innerHTML = '<line x1="' + x.toFixed(1) + '" y1="' + state.padding.top + '" x2="' + x.toFixed(1) + '" y2="' + (280 - state.padding.bottom) + '" stroke="#b7b19f" stroke-width="1" stroke-dasharray="4 3" />' +
        '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="4" fill="#d1382f" stroke="#ffffff" stroke-width="1.5" />';
    }
    const value = state.values[bestI];
    const pct = state.firstValue ? ((value - state.firstValue) / state.firstValue) * 100 : 0;
    const timeLabel = new Date(state.times[bestI]).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
    tooltip.innerHTML = '<div class="tt-time">' + timeLabel + '</div><div class="tt-row"><span class="tt-dot" style="background:#d1382f"></span><strong>' + fmtUsd(value) + '</strong><span>' + (pct >= 0 ? '+' : '') + pct.toFixed(2) + '%</span></div>';
    tooltip.classList.add('visible');
    const wrapRect = wrap.getBoundingClientRect();
    let left = mouseXpx + 16;
    if (left + 220 > wrapRect.width) left = mouseXpx - 236;
    tooltip.style.left = Math.max(4, left) + 'px';
    tooltip.style.top = '14px';
  };
  svg.onmouseleave = function() {
    const crosshairEl = document.getElementById('detail-crosshair');
    if (crosshairEl) crosshairEl.innerHTML = '';
    tooltip.classList.remove('visible');
  };
}

/* ---------- AI Summary tab ---------- */
// v3: the table stays mounted (thead in the HTML, only tbody re-renders),
// the mode panel has a fixed height for both modes, stale responses are
// ignored, so toggling Top outstanding / My picks never reflows the page.
let summaryMode = 'auto';
let summarySelected = new Set();
let summaryStatsLoaded = false;
let summaryTopN = 10;
let summaryReq = 0;
let lastSummaryPack = null;
const SUMMARY_MAX_PICKS = 50;
// v6: Top outstanding grows past 50 in the Scout feed's blocks of 50, up to 200
const SUMMARY_DEPTH_BLOCK = 50;
const SUMMARY_MAX_DEPTH = 200;
const SUMMARY_TOP_PRESETS = [10, 20, 50, 100, 150, 200];
const summaryDepthState = { loading: false, error: '' };

function initSummary() {
renderSummaryTopN();
renderSummaryPicker();
if (!summaryStatsLoaded) loadSummaryStats();
}
function setSummaryMode(mode, btn) {
if (mode === summaryMode) return;
summaryMode = mode;
document.querySelectorAll('#summary-mode-group button').forEach(b => b.classList.toggle('active', b === btn));
document.getElementById('summary-pane-auto').hidden = mode !== 'auto';
document.getElementById('summary-pane-custom').hidden = mode !== 'custom';
markSummaryStale();
if (mode === 'custom') renderSummaryPicker();
pageState.summary.page = 1;
loadSummaryStats();
}
function renderSummaryTopN() {
const el = document.getElementById('summary-topn-group');
if (!el) return;
const custom = SUMMARY_TOP_PRESETS.indexOf(summaryTopN) < 0;
el.innerHTML = SUMMARY_TOP_PRESETS.map(n => '<button type="button" class="' + (n === summaryTopN ? 'active' : '') + '" onclick="setSummaryTopN(' + n + ')">Top ' + n + '</button>').join('') +
'<input type="number" min="1" max="' + SUMMARY_MAX_DEPTH + '" inputmode="numeric" placeholder="Custom" aria-label="Custom number of coins (up to ' + SUMMARY_MAX_DEPTH + ')" class="' + (custom ? 'on' : '') + '" value="' + (custom ? summaryTopN : '') + '" onchange="setSummaryTopN(this.value)">';
}
function summaryDepth(raw) {
// v6: same rule as the server - 1..50 as typed; above 50 rounds UP to the next block of 50, clamped at 200
const n = parseInt(raw, 10);
if (!(n > 0)) return 0;
if (n <= SUMMARY_DEPTH_BLOCK) return n;
return Math.min(SUMMARY_MAX_DEPTH, Math.ceil(n / SUMMARY_DEPTH_BLOCK) * SUMMARY_DEPTH_BLOCK);
}
function summaryLoadedDepth() {
const p = lastSummaryPack;
return p && p.selection !== 'custom' ? (Number(p.top_n) || 0) : 0;
}
function setSummaryTopN(raw) {
const n = summaryDepth(raw);
// v6: re-selecting the same depth after a failed fetch retries it
if (!n || (n === summaryTopN && !summaryDepthState.error)) { renderSummaryTopN(); return; }
summaryTopN = n;
summaryDepthState.error = '';
renderSummaryTopN();
markSummaryStale();
pageState.summary.page = 1;
loadSummaryStats();
}
function markSummaryStale() {
const card = document.getElementById('summary-ai-card');
if (card && card.style.display !== 'none') card.classList.add('is-stale');
}
function renderSummaryPicker() {
const container = document.getElementById('summary-pool-list');
if (!container) return;
const all = pickerPools();
const count = document.getElementById('summary-pick-count');
if (count) count.textContent = summarySelected.size + ' / ' + SUMMARY_MAX_PICKS + ' selected';
if (all.length === 0) { container.innerHTML = '<span class="muted">Load the Scout tab first to populate coins.</span>'; return; }
const view = applyPickerView(all, sourceFilter.summary);
if (view.length === 0) { container.innerHTML = '<span class="muted">No coins match these filters.</span>'; return; }
container.innerHTML = view.map(pool => {
const checked = summarySelected.has(pool.address) ? 'checked' : '';
const tag = poolIsImported(pool) ? ' <span class="imported-badge">Imported</span>' : '';
return '<label class="trends-pool-label"><input type="checkbox" value="' + escHtml(pool.address) + '" ' + checked + ' onchange="onSummaryPoolToggle(this)">' + escHtml(pool.name) + tag + '</label>';
}).join('');
}
function onSummaryPoolToggle(checkbox) {
const address = checkbox.value;
if (checkbox.checked) {
if (summarySelected.size >= SUMMARY_MAX_PICKS) {
checkbox.checked = false;
document.getElementById('summary-status').textContent = 'Summary covers at most ' + SUMMARY_MAX_PICKS + ' coins — untick one first.';
return;
}
summarySelected.add(address);
} else {
summarySelected.delete(address);
}
const count = document.getElementById('summary-pick-count');
if (count) count.textContent = summarySelected.size + ' / ' + SUMMARY_MAX_PICKS + ' selected';
markSummaryStale();
loadSummaryStats();
}
function summaryPayload() {
if (summaryMode !== 'custom') return { selection: 'auto', top_n: summaryTopN };
const addresses = Array.from(summarySelected);
const pools = addresses.map(a => pickerPools().find(p => p.address === a)).filter(Boolean);
return { selection: 'custom', addresses: addresses, pools: pools };
}
function trendCell(t) {
if (t && t.direction === 'not_loaded') return '<span class="muted" title="OHLCV is loaded for the first 10 coins only">not loaded</span>';
if (!t || !t.direction || t.direction === 'unknown') return '<span class="muted">no history</span>';
const cls = t.direction === 'up' ? 'trend-up' : (t.direction === 'down' ? 'trend-down' : 'trend-flat');
const arrow = t.direction === 'up' ? '↑' : (t.direction === 'down' ? '↓' : '→');
return '<span class="' + cls + '">' + arrow + ' ' + escHtml(t.display || '') + '</span>';
}
function renderSummaryStats(pack) {
lastSummaryPack = pack;
summaryDepthState.error = '';
document.getElementById('summary-notes').textContent = (pack && pack.notes || []).join(NL);
renderSummaryRows();
renderSummaryBasis();
}
function renderSummaryBasis() {
// v6: what the summary on screen is based on, plus end-of-feed / loading / retry notes
const el = document.getElementById('summary-basis');
if (!el) return;
const pack = lastSummaryPack;
let h = '';
if (pack && pack.selection === 'custom') {
const k = (pack.coins || []).length;
h += '<span class="muted">Based on your ' + k + ' pick' + (k === 1 ? '' : 's') + (pack.mode === 'sample' ? ' (SAMPLE data)' : '') + '</span>';
} else if (pack) {
const n = Number(pack.feed_size) || 0;
h += '<span class="muted">Based on ' + n + ' pool' + (n === 1 ? '' : 's') + (pack.mode === 'sample' ? ' (SAMPLE data)' : '') + '</span>';
if (pack.exhausted) h += '<span class="sb-end">End of available pools</span>';
}
if (summaryDepthState.loading) h += '<span class="sb-loading">Loading Top ' + summaryTopN + '…</span>';
else if (summaryDepthState.error) h += '<span class="sb-note" role="status">' + escHtml(summaryDepthState.error) + '</span>';
el.innerHTML = h;
}
function summaryDepthFailed(want) {
// v6: the current summary stays on screen; the selector goes back to what is shown
const shown = summaryLoadedDepth();
if (want && shown && want !== shown) { summaryTopN = shown; renderSummaryTopN(); }
summaryDepthState.error = want ? 'Could not load the Top ' + want + ' summary — select it again to retry.' : 'Could not refresh the summary — try again.';
}
function renderSummaryRows() {
const body = document.getElementById('summary-body');
if (!body) return;
const pack = lastSummaryPack;
const status = document.getElementById('summary-status');
if (!pack || !pack.coins || pack.coins.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="9" class="empty-state">' + (pack ? 'No coins to summarise right now.' : 'Loading stats…') + '</td></tr>';
renderPager('summary', 0);
return;
}
const rows = applyCoinView(pack.coins, sourceFilter.summary);
const label = pack.selection === 'custom' ? ' (your picks)' : ' (top ' + (pack.top_n || pack.coins.length) + ' outstanding)';
status.textContent = (pack.mode === 'live' ? 'Live from CoinGecko' : 'SAMPLE data') + ' · ' + pack.coins.length + ' coins' + label + (rows.length !== pack.coins.length ? ' · ' + rows.length + ' match the filters' : '') + (pack.cached ? ' · cached' : '');
if (rows.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="9" class="empty-state">No coins in this summary match the current filters. <button class="action-pill" type="button" onclick="resetFilters(true)">Reset filters</button></td></tr>';
renderPager('summary', 0);
return;
}
body.innerHTML = pageSlice('summary', rows).map(c => {
const chips = (c.picked_for || []).map(p => '<span class="pick-chip">' + escHtml(p.label) + '</span>').join('');
const liked = isLiked(c);
const imp = poolIsImported(c) ? '<span class="imported-badge">Imported</span>' : '';
return '<tr' + (poolIsImported(c) ? ' class="imported-row"' : '') + '>' +
'<td data-label="Coin"><span class="coin-cell"><button class="like-btn like-mini' + (liked ? ' liked' : '') + '" type="button" onclick="toggleLike(' + "'" + addrParam(c.address) + "'" + ', event)" title="Like this coin" aria-label="Like ' + escHtml(c.name) + '" aria-pressed="' + liked + '">' + LIKE_SVG + '</button><strong>' + escHtml(c.name) + '</strong>' + imp + '</span><div>' + chips + '</div></td>' +
'<td data-label="Price">' + escHtml(c.display.price) + '</td>' +
'<td data-label="24h">' + escHtml(c.display.change_24h) + '</td>' +
'<td data-label="24h Volume">' + escHtml(c.display.volume_24h) + '</td>' +
'<td data-label="Liquidity">' + escHtml(c.display.liquidity) + '</td>' +
'<td data-label="Age">' + escHtml(c.display.age) + '</td>' +
'<td data-label="Score / Verdict"><span class="score">' + escHtml(c.score ?? 'n/a') + '</span> <span class="verdict ' + verdictClass(c.verdict || '') + '">' + escHtml(c.verdict || '') + '</span></td>' +
'<td data-label="Trend 24H">' + trendCell((c.trends || {})['24H']) + '</td>' +
'<td data-label="Trend 7D">' + trendCell((c.trends || {})['7D']) + '</td>' +
'</tr>';
}).join('');
renderPager('summary', rows.length);
}
async function summaryFetch(ai) {
const status = document.getElementById('summary-status');
if (summaryMode === 'custom' && summarySelected.size === 0) {
status.textContent = 'Tick at least one coin above, or switch to Top outstanding.';
return null;
}
const payload = summaryPayload();
payload.ai = ai;
const res = await fetch('/api/summary', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
const data = await res.json();
if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
return data;
}
async function loadSummaryStats() {
const status = document.getElementById('summary-status');
const wrap = document.getElementById('summary-stats');
const req = ++summaryReq;
// v6: a deeper Top N grows the feed first - say so; the current rows stay until the new pack lands
const want = summaryMode === 'custom' ? 0 : summaryTopN;
const deeper = want > SUMMARY_DEPTH_BLOCK && want > summaryLoadedDepth();
try {
status.textContent = deeper ? 'Loading Top ' + want + ' — ranking over ' + want + ' pools…' : 'Computing stats…';
wrap.classList.add('is-loading');
wrap.setAttribute('aria-busy', 'true');
summaryDepthState.loading = deeper;
renderSummaryBasis();
const data = await summaryFetch(false);
if (req !== summaryReq || !data) return;
summaryStatsLoaded = true;
renderSummaryStats(data.stats);
} catch (err) {
if (req === summaryReq) {
status.textContent = 'Summary stats failed: ' + err.message;
summaryDepthFailed(want);
}
} finally {
if (req === summaryReq) {
wrap.classList.remove('is-loading');
wrap.removeAttribute('aria-busy');
summaryDepthState.loading = false;
renderSummaryBasis();
}
}
}
function evidenceLines(it) {
// [text, unavailable?] pairs; callers escape for HTML or use as Markdown
const out = [];
const cm = it.category_moves || {};
if (cm.available && cm.categories) cm.categories.forEach(c => out.push(['Category ' + c.name + ': 24h volume ' + c.volume_change_24h + ', 6h ' + c.volume_change_6h + ' (' + c.volume_24h + ' traded)', false]));
else if (cm.reason) out.push(['Categories: ' + cm.reason, true]);
const pa = it.new_pool_activity || {};
if (pa.pools_found !== undefined) out.push(['Pools: ' + pa.pools_found + ' · new in last 24h: ' + pa.pools_created_last_24h + (pa.newest_pool_age ? ' (newest ' + pa.newest_pool_age + ', ' + pa.new_pool_liquidity + ' liquidity)' : ''), false]);
else if (pa.pools_note) out.push(['Pools: ' + pa.pools_note, true]);
if (pa.volume_1h_vs_24h_hourly_avg) out.push(['Last-hour volume ' + pa.volume_1h_vs_24h_hourly_avg + ' the 24h hourly average', false]);
if (pa.change_1h) out.push(['Price change 1h ' + pa.change_1h + (pa.change_6h ? ' · 6h ' + pa.change_6h : ''), false]);
if (pa.buys_24h !== undefined) out.push(['24h buys / sells: ' + pa.buys_24h + ' / ' + pa.sells_24h, false]);
const ci = it.coin_insights || {};
if (ci.available) ci.insights.forEach(i => out.push(['CoinGecko insight (' + i.posted + '): ' + i.title, false]));
else if (ci.reason) out.push(['Insights: ' + ci.reason, true]);
return out;
}
function evidenceHtml(it) { return evidenceLines(it).map(([t, na]) => '<li' + (na ? ' class="ev-na"' : '') + '>' + escHtml(t) + '</li>').join(''); }
function summaryMarkdown(pack, s) {
const d = s.drivers || {};
const items = (d.items || []).map(it => '- **' + it.coin + '** (' + it.change_24h + '): ' + evidenceLines(it).map(l => l[0]).join('; ')).join(NL);
return '**Selection:** ' + (pack.selection === 'custom' ? 'your picks' : 'top ' + pack.top_n + ' outstanding') + ' · ' + pack.coins.length + ' coins · data ' + (pack.mode === 'live' ? 'LIVE' : 'SAMPLE') + NL + NL +
'### Standouts' + NL + s.sections.standouts + NL + NL + '### Trends' + NL + s.sections.trends + NL + NL + '### Watch-outs' + NL + s.sections.watch_outs + NL + NL +
'### Why prices moved (evidence-based inference, ' + (d.source === 'gemini' ? 'Gemini' : 'rule-based') + ')' + NL + (d.text || '') + (items ? NL + NL + '**Evidence**' + NL + items : '');
}
async function generateSummary() {
const btn = document.getElementById('summary-ai-btn');
const status = document.getElementById('summary-status');
btn.disabled = true;
const req = ++summaryReq;
try {
status.textContent = 'Computing stats, investigating price moves, then writing the summary…';
const data = await summaryFetch(true);
if (!data || req !== summaryReq) return;
summaryStatsLoaded = true;
renderSummaryStats(data.stats);
const s = data.summary;
const card = document.getElementById('summary-ai-card');
card.style.display = '';
card.classList.remove('is-stale');
document.getElementById('summary-ai-source').textContent = s.summary_mode === 'gemini'
? '· written by Google Gemini' + (s.model ? ' (' + s.model + ')' : '') + (s.agent_mode === 'function-calling' ? ' · the agent chose which moves to investigate' : '') + (s.note ? ' — ' + s.note : '')
: '· rule-based summary from the stats above' + (s.note ? ' — ' + s.note : '');
const d = s.drivers || {};
const cards = (d.items || []).map(it => '<div class="driver-card"><h5>' + escHtml(it.coin) + ' <span class="muted">' + escHtml(it.change_24h) + '</span></h5><ul>' + evidenceHtml(it) + '</ul></div>').join('');
const steps = (s.steps || []).map(st => '<span class="agent-step agent-step-' + escHtml(st.status) + '" title="' + escHtml(st.detail || '') + '">' + (st.status === 'ok' ? '✓' : (st.status === 'sample' ? '◐' : '✗')) + ' ' + escHtml(st.tool) + '</span>').join('');
document.getElementById('summary-ai-output').innerHTML =
'<div class="ai-stamp-row">' + stampHtml(s.generated_at, s.cached) + '</div>' +
'<div class="summary-sections">' +
'<h4>Standouts</h4><p>' + escHtml(s.sections.standouts) + '</p>' +
'<h4>Trends</h4><p>' + escHtml(s.sections.trends) + '</p>' +
'<h4>Watch-outs</h4><p>' + escHtml(s.sections.watch_outs) + '</p>' +
'<h4>Why prices moved <span class="infer-tag">evidence-based inference · ' + (d.source === 'gemini' ? 'Gemini' : 'rule-based') + '</span></h4><p>' + escHtml(d.text || '') + '</p>' +
(cards ? '<div class="driver-grid">' + cards + '</div>' : '') +
(steps ? '<div class="agent-steps">' + steps + '</div>' : '') +
'<p class="muted" style="font-size:11.5px;">Evidence: CoinGecko onchain API (token info, token pools, GeckoTerminal categories) and CoinGecko Coin Insights where the plan provides them. Inferences, not confirmed causes; not investment advice.</p>' +
'</div>';
status.textContent = 'Summary ready — every figure comes from the stats table and the evidence above.';
const pack = data.stats;
saveAIResult({
page: 'Summary', title: (pack.selection === 'custom' ? 'My picks' : 'Top ' + pack.top_n + ' outstanding') + ' · ' + pack.coins.length + ' coins',
coins: pack.coins.map(c => c.name), generated_at: s.generated_at, mode: pack.mode,
source_label: s.summary_mode === 'gemini' ? 'Google Gemini' + (s.model ? ' (' + s.model + ')' : '') : 'Rule-based',
markdown: summaryMarkdown(pack, s)
});
} catch (err) {
if (req === summaryReq) status.textContent = 'Summary failed: ' + err.message;
} finally {
btn.disabled = false;
if (req === summaryReq) {
// v6: this request superseded any in-flight stats load - clear its loading state
const wrap = document.getElementById('summary-stats');
if (wrap) { wrap.classList.remove('is-loading'); wrap.removeAttribute('aria-busy'); }
summaryDepthState.loading = false;
renderSummaryBasis();
}
}
}

// ===========================================================================
// v3 core: Filters panel UI, timestamps, AI results store + overview panel,
// clear-cache flow, toast and the cursor light.
// ===========================================================================
let filterDraft = null;
let lastFocus = null;
function cloneFilters(f) { return JSON.parse(JSON.stringify(f)); }
function openFilters() {
lastFocus = document.activeElement;
filterDraft = cloneFilters(filterState);
renderFiltersPanel();
const m = document.getElementById('filters-modal');
m.hidden = false;
document.body.classList.add('no-scroll');
const x = m.querySelector('.modal-x'); if (x) x.focus();
}
function closeFilters() {
document.getElementById('filters-modal').hidden = true;
document.body.classList.remove('no-scroll');
if (lastFocus && lastFocus.focus) lastFocus.focus();
}
function setDraft(key, val) {
if (key === 'quick') filterDraft.quick = filterDraft.quick === val ? '' : val;
else if (key === 'sort') filterDraft.sort = { field: val, dir: -1 };
else filterDraft[key] = val;
renderFiltersPanel();
}
function setDraftCustom(key, bound, raw) {
const c = filterDraft.custom[key] || (filterDraft.custom[key] = {});
c[bound] = parseAmount(raw);
updateApplyCount();
}
function fChip(key, id, label, on, extra) { return '<button type="button" class="f-chip' + (on ? ' on' : '') + (extra || '') + '" aria-pressed="' + on + '" onclick="setDraft(' + "'" + key + "','" + id + "'" + ')">' + label + '</button>'; }
function renderFiltersPanel() {
const f = filterDraft;
let h = '<p class="f-note">Applies to every coin list on the site: Scout, Trends, Share and Summary. TailLens is Solana-only, so there are no chain or exchange selectors.</p>';
h += '<div class="f-sec"><div class="f-label">Quick Filters</div><div class="f-row">' + QUICK_FILTERS.map(q => '<button type="button" class="f-chip quick' + (f.quick === q[0] ? ' on' : '') + '" title="' + escHtml(q[3]) + '" aria-pressed="' + (f.quick === q[0]) + '" onclick="setDraft(' + "'quick','" + q[0] + "'" + ')">' + q[1] + ' ' + escHtml(q[2]) + '</button>').join('') + '</div></div>';
FILTER_SECTIONS.forEach(sec => {
const sel = f[sec.key] || 'all';
h += '<div class="f-sec">';
if (sec.key === 'chg') {
h += '<div class="f-period"><span class="f-label" style="margin:0 6px 0 0;">' + sec.label + '</span>' + CHANGE_PERIODS.map(p => fChip('chgPeriod', p[0], p[1], f.chgPeriod === p[0])).join('') + '</div>';
} else {
h += '<div class="f-label">' + escHtml(sec.label) + '</div>';
}
h += '<div class="f-row">' + sec.chips.map(c => fChip(sec.key, c[0], escHtml(c[1]), sel === c[0])).join('') + (sec.custom ? fChip(sec.key, 'custom', 'Custom', sel === 'custom') : '') + '</div>';
if (sec.custom && sel === 'custom') {
const c = f.custom[sec.key] || {};
const unit = sec.pct ? '%' : (sec.plain ? '' : 'USD, e.g. 250K or 1.5M');
h += '<div class="f-custom"><label>Min <input type="text" inputmode="decimal" value="' + (c.min ?? '') + '" placeholder="' + (unit || 'e.g. 0.3') + '" oninput="setDraftCustom(' + "'" + sec.key + "','min'" + ', this.value)"></label><label>Max <input type="text" inputmode="decimal" value="' + (c.max ?? '') + '" placeholder="optional" oninput="setDraftCustom(' + "'" + sec.key + "','max'" + ', this.value)"></label>' + (sec.pct ? '<span class="muted">% change over ' + f.chgPeriod + '</span>' : '') + '</div>';
}
if (sec.note) h += '<div class="f-note">' + escHtml(sec.note) + '</div>';
h += '</div>';
});
h += '<div class="f-sec"><div class="f-label">Sort by</div><div class="f-row">' + SORT_OPTIONS.map(o => fChip('sort', o[0], escHtml(o[1]), (f.sort.field || '') === o[0])).join('') + '</div></div>';
document.getElementById('filters-body').innerHTML = h;
updateApplyCount();
}
function updateApplyCount() {
const pool = pickerPools();
// v5: on the Scout tab, count pools loaded by feed growth too
if (scoutFeedPools && activeTabName() === 'scout') scoutFeedPools.forEach(p => { if (!pool.some(x => x.address === p.address)) pool.push(p); });
const n = pool.filter(p => poolMatchesFilters(p, filterDraft)).length;
const b = document.getElementById('filters-apply');
if (b) b.textContent = 'Apply Filter · ' + n + ' coin' + (n === 1 ? '' : 's');
}
function applyFilters() {
filterState = cloneFilters(filterDraft);
Object.keys(pageState).forEach(k => { pageState[k].page = 1; });
closeFilters();
refreshAllLists();
if (typeof renderShare === 'function') renderShare();
}
function resetFilters(applyNow) {
filterDraft = defaultFilterState();
if (applyNow === true || document.getElementById('filters-modal').hidden) { filterState = defaultFilterState(); refreshAllLists(); if (!document.getElementById('filters-modal').hidden) renderFiltersPanel(); return; }
renderFiltersPanel();
}
function clearOneFilter(key) {
if (key === 'quick') filterState.quick = '';
else if (key === 'sort') filterState.sort = { field: '', dir: -1 };
else filterState[key] = 'all';
refreshAllLists();
}
function filterChipLabel(key) {
if (key === 'quick') { const q = QUICK_FILTERS.find(x => x[0] === filterState.quick); return q ? q[2] : ''; }
if (key === 'sort') { const o = SORT_OPTIONS.find(x => x[0] === filterState.sort.field); return 'Sort: ' + (o ? o[1] : filterState.sort.field) + (filterState.sort.dir === 1 ? ' ↑' : ' ↓'); }
const sec = FILTER_SECTIONS.find(s => s.key === key);
const sel = filterState[key];
if (sel === 'custom') { const c = filterState.custom[key] || {}; return sec.label + ': ' + (c.min ?? '…') + ' to ' + (c.max ?? '…'); }
const chip = sec.chips.find(c => c[0] === sel);
return sec.label + (key === 'chg' ? ' ' + filterState.chgPeriod : '') + ': ' + (chip ? chip[1] : sel);
}
function renderFilterBars() {
const n = activeFilterCount(filterState);
const keys = [];
if (filterState.quick) keys.push('quick');
FILTER_SECTIONS.forEach(s => { if (filterState[s.key] && filterState[s.key] !== 'all') keys.push(s.key); });
if (filterState.sort.field) keys.push('sort');
const chips = keys.map(k => '<span class="af-chip">' + escHtml(filterChipLabel(k)) + '<button type="button" aria-label="Remove filter" onclick="clearOneFilter(' + "'" + k + "'" + ')">×</button></span>').join('');
document.querySelectorAll('.filter-bar').forEach(bar => {
const c = bar.querySelector('.filters-count'); if (c) c.textContent = n ? String(n) : '';
const a = bar.querySelector('.active-filters'); if (a) a.innerHTML = chips;
});
}

// ---------- timestamps (viewer's local time, to the second) ----------
function pad2(n) { return String(n).padStart(2, '0'); }
function stampDate(iso) { const d = iso ? new Date(iso) : new Date(); return isNaN(d.getTime()) ? new Date() : d; }
function fmtStamp(iso) { const d = stampDate(iso); return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds()); }
function fmtStampFull(iso) { const d = stampDate(iso); return d.toLocaleDateString(undefined, { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric' }) + ' · ' + fmtStamp(iso); }
function stampHtml(iso, cached) { return '<span class="ai-stamp" title="' + escHtml(fmtStampFull(iso)) + '">Generated ' + fmtStamp(iso) + (cached ? ' · cached' : '') + '</span>'; }

// ---------- AI results store ----------
const LS_AI_KEY = 'poolscout_ai_results_v1';
const AI_STORE_MAX = 100;
let aiPanelOpen = false;
let aiSelected = new Set();
function loadAIStore() { try { const a = JSON.parse(localStorage.getItem(LS_AI_KEY) || '[]'); return Array.isArray(a) ? a : []; } catch (e) { return []; } }
function saveAIResult(entry) {
const list = loadAIStore();
entry.id = 'ai-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
entry.saved_at = new Date().toISOString();
if (!entry.generated_at) entry.generated_at = entry.saved_at;
list.unshift(entry);
while (list.length > AI_STORE_MAX) list.pop();
for (;;) { try { localStorage.setItem(LS_AI_KEY, JSON.stringify(list)); break; } catch (e) { if (list.length <= 1) break; list.pop(); } }
updateEdgeBadges();
if (aiPanelOpen) renderAIPanel();
}
function updateEdgeBadges() {
const b = document.getElementById('ai-count-badge');
if (!b) return;
const n = loadAIStore().length;
b.textContent = n > 99 ? '99+' : String(n);
b.hidden = n === 0;
}
function openAIPanel() {
lastFocus = document.activeElement;
aiPanelOpen = true;
aiSelected = new Set();
renderAIPanel();
document.getElementById('ai-overlay').classList.add('open');
const p = document.getElementById('ai-panel');
p.classList.add('open');
p.setAttribute('aria-hidden', 'false');
document.body.classList.add('no-scroll');
setTimeout(() => { const x = p.querySelector('.icon-btn'); if (x) x.focus(); }, 60);
}
function closeAIPanel() {
aiPanelOpen = false;
document.getElementById('ai-overlay').classList.remove('open');
const p = document.getElementById('ai-panel');
p.classList.remove('open');
p.setAttribute('aria-hidden', 'true');
document.body.classList.remove('no-scroll');
if (lastFocus && lastFocus.focus) lastFocus.focus();
}
function aiSrcClass(page) { return 'src-' + String(page || '').toLowerCase().split(' ')[0]; }
function renderAIPanel() {
const list = loadAIStore();
const el = document.getElementById('ai-panel-list');
aiSelected = new Set(Array.from(aiSelected).filter(id => list.some(x => x.id === id)));
if (!list.length) {
el.innerHTML = '<div class="ai-empty">No AI results yet.<br>Run the Research Agent, a Trends or Share investigation, or a Summary brief — every result is saved here with its timestamp.</div>';
} else {
el.innerHTML = list.map(r => '<div class="ai-item" id="' + escHtml(r.id) + '">' +
'<input type="checkbox" aria-label="Select this result" ' + (aiSelected.has(r.id) ? 'checked' : '') + ' onchange="toggleAISelect(' + "'" + escHtml(r.id) + "'" + ', this.checked)">' +
'<div><div class="ai-item-head"><span class="ai-src ' + aiSrcClass(r.page) + '">' + escHtml(r.page) + '</span><span class="ai-stamp">' + escHtml(fmtStampFull(r.generated_at)) + '</span>' + (r.mode === 'sample' ? '<span class="ai-src src-sample">SAMPLE</span>' : '') + '<span class="muted">' + escHtml(r.source_label || '') + '</span></div>' +
'<div class="ai-item-title">' + escHtml(r.title || '') + '</div>' +
(r.coins && r.coins.length ? '<div class="muted" style="font-size:11.5px;">' + escHtml(r.coins.slice(0, 12).join(', ') + (r.coins.length > 12 ? ' and ' + (r.coins.length - 12) + ' more' : '')) + '</div>' : '') +
'<pre>' + escHtml(r.markdown || '') + '</pre><button type="button" class="ai-more" onclick="toggleAIExpand(this)">Show full result</button></div></div>').join('');
}
updateAISelectionUI(list.length);
}
function toggleAIExpand(btn) {
const item = btn.closest('.ai-item');
item.classList.toggle('expanded');
btn.textContent = item.classList.contains('expanded') ? 'Show less' : 'Show full result';
}
function toggleAISelect(id, on) { if (on) aiSelected.add(id); else aiSelected.delete(id); updateAISelectionUI(loadAIStore().length); }
function toggleAISelectAll(on) { aiSelected = on ? new Set(loadAIStore().map(r => r.id)) : new Set(); renderAIPanel(); }
function updateAISelectionUI(total) {
const n = aiSelected.size;
document.getElementById('ai-selected-count').textContent = n + ' of ' + total + ' selected';
document.getElementById('ai-download-btn').disabled = n === 0;
const all = document.getElementById('ai-select-all');
all.checked = total > 0 && n === total;
all.indeterminate = n > 0 && n < total;
}
function downloadSelectedAI() {
const chosen = loadAIStore().filter(r => aiSelected.has(r.id));
if (!chosen.length) return;
const now = new Date();
let md = '# TailLens — saved AI results' + NL + NL +
'- Exported: ' + fmtStampFull(now.toISOString()) + NL +
'- Results: ' + chosen.length + NL +
'- Data: CoinGecko onchain API (network: solana); AI text by Google Gemini where labelled, otherwise rule-based. Every figure comes from fetched or computed data.' + NL +
'- Research information only, not investment advice.' + NL;
chosen.forEach(r => {
md += NL + '---' + NL + NL + '## ' + r.page + ' — ' + (r.title || '') + NL + NL +
'- Generated: ' + fmtStampFull(r.generated_at) + ' (' + r.generated_at + ')' + NL +
'- Source: ' + (r.source_label || 'n/a') + NL +
(r.mode ? '- Data mode: ' + (r.mode === 'sample' ? 'SAMPLE (built-in sample data)' : 'LIVE (CoinGecko)') + NL : '') +
(r.coins && r.coins.length ? '- Coins: ' + r.coins.join(', ') + NL : '') + NL + (r.markdown || '') + NL;
});
const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
const a = document.createElement('a');
a.href = URL.createObjectURL(blob);
a.download = 'taillens-ai-results-' + now.getFullYear() + pad2(now.getMonth() + 1) + pad2(now.getDate()) + '-' + pad2(now.getHours()) + pad2(now.getMinutes()) + pad2(now.getSeconds()) + '.md';
document.body.appendChild(a);
a.click();
setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
showToast('Downloaded ' + chosen.length + ' AI result(s) as Markdown.', 'ok');
}

// ---------- clear stored data (two-step confirm) ----------
function openConfirm() {
lastFocus = document.activeElement;
loadPersisted();
document.getElementById('confirm-body').textContent = 'This removes everything TailLens stored in this browser: ' + importedPools.length + ' imported coin(s), ' + likedKeys.size + ' liked coin(s), ' + loadAIStore().length + ' saved AI result(s) and your display settings. This cannot be undone.';
document.getElementById('confirm-modal').hidden = false;
setTimeout(() => { const b = document.querySelector('#confirm-modal .btn-ghost'); if (b) b.focus(); }, 30);
}
function closeConfirm() {
document.getElementById('confirm-modal').hidden = true;
if (lastFocus && lastFocus.focus) lastFocus.focus();
}
function confirmClearCache() {
[LS_IMPORTS_KEY, LS_LIKES_KEY, LS_AI_KEY, LS_PAGESIZE_KEY, LS_SHARE_CHARTS_KEY].forEach(k => { try { localStorage.removeItem(k); } catch (e) {} });
const importedAddrs = new Set(importedPools.map(p => p.address));
importedPools = [];
likedKeys = new Set();
scoutData = scoutData.filter(p => !p.imported && !importedAddrs.has(p.address));
importedAddrs.forEach(a => { trendsSelectedPools.delete(a); summarySelected.delete(a); });
pageState.scout.size = 25; pageState.summary.size = 10;
Object.keys(pageState).forEach(k => { pageState[k].page = 1; });
shareCharts = new Set(['pie', 'multiples']);
aiSelected = new Set();
closeConfirm();
renderShareChartPicker();
refreshAllLists();
renderShare();
updateEdgeBadges();
if (aiPanelOpen) renderAIPanel();
showToast('Stored data cleared: imports, likes, saved AI results and settings.', 'ok');
}

// ---------- toast ----------
let toastTimer = null;
function showToast(msg, kind) {
const t = document.getElementById('toast');
if (!t) return;
t.textContent = msg;
t.className = 'toast show' + (kind ? ' ' + kind : '');
clearTimeout(toastTimer);
toastTimer = setTimeout(() => { t.className = 'toast' + (kind ? ' ' + kind : ''); }, 3600);
}

// ---------- cursor light (transform/opacity only; off on touch + reduced motion) ----------
function initCursorLight() {
const glow = document.getElementById('cursor-light');
const spec = document.getElementById('cursor-spec');
const mq = q => window.matchMedia && window.matchMedia(q).matches;
if (!glow || !spec || !mq('(hover: hover) and (pointer: fine)') || mq('(prefers-reduced-motion: reduce)')) {
if (glow) glow.remove();
if (spec) spec.remove();
return;
}
let x = 0, y = 0, queued = false;
const paint = () => { queued = false; const t = 'translate3d(' + x + 'px,' + y + 'px,0)'; glow.style.transform = t; spec.style.transform = t; };
window.addEventListener('pointermove', e => {
if (e.pointerType && e.pointerType !== 'mouse') return;
x = e.clientX; y = e.clientY;
if (!glow.classList.contains('on')) { glow.classList.add('on'); spec.classList.add('on'); }
if (!queued) { queued = true; requestAnimationFrame(paint); }
}, { passive: true });
const off = () => { glow.classList.remove('on'); spec.classList.remove('on'); };
document.documentElement.addEventListener('mouseleave', off);
window.addEventListener('blur', off);
}

function initV3() {
loadPersisted();
loadPageSizes();
loadShareCharts();
renderShareChartPicker();
renderFilterBars();
updateEdgeBadges();
initChartTips();
initCursorLight();
document.addEventListener('keydown', e => {
if (e.key !== 'Escape') return;
if (!document.getElementById('confirm-modal').hidden) closeConfirm();
else if (!document.getElementById('filters-modal').hidden) closeFilters();
else if (aiPanelOpen) closeAIPanel();
});
}
initV3();
// ---------------------------------------------------------------------------
// v4 Sentinel tab - watchlist monitoring WHILE THIS PAGE IS OPEN (a
// self-rescheduling setTimeout in this tab only; no background/24-7 claim). The server reads the data
// (GET /api/sentinel/check), diffs snapshots with one pure rule function
// (POST /api/sentinel/diff) and writes the briefing (POST /api/sentinel/explain,
// Gemini or a labelled rule-based fallback). The browser stores the watchlist
// with each entry's baseline + last snapshot, the alerts feed (max 50) and
// the delivery settings in localStorage. Nothing is sent anywhere except this
// server and, if the user sets one, their own Discord webhook.
// ---------------------------------------------------------------------------
const LS_SENTINEL_WATCH_KEY = 'poolscout_sentinel_watchlist';
const LS_SENTINEL_ALERTS_KEY = 'poolscout_sentinel_alerts';
const LS_SENTINEL_SETTINGS_KEY = 'poolscout_sentinel_settings';
// Rename note: the existing localStorage keys above keep their original names, so data stored before the
// rename to TailLens keeps working. The one new key (investigation cooldowns) uses the new name.
const LS_SENTINEL_INVEST_COOLDOWN_KEY = 'taillens_sentinel_invest_cooldown';
const SENTINEL_INVEST_AUTO_SEVERITIES = ['warning', 'critical'];  // info alerts: manual Investigate button only (bounds API cost)
const SENTINEL_INVEST_COOLDOWN_MS = 30 * 60000;                  // same token + rule: no repeat AUTO investigation within 30 min
const SENTINEL_INVEST_MAX_CHARS = 7000;                          // bound on one stored report (alerts stay capped at 50)
const sentinelInvestBusy = new Set();
const SENTINEL_MAX_ALERTS = 50;
const SENTINEL_MAX_WATCH = 20;
const SENTINEL_INTERVALS = [5, 15, 30];
const SENTINEL_ADDR_RE = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;  // same alphabet/length as the server's _BASE58_RE
const SENTINEL_DISCORD_RE = /^https:[/][/](discord[.]com|discordapp[.]com|ptb[.]discord[.]com|canary[.]discord[.]com)[/]api[/]webhooks[/][0-9]+[/][A-Za-z0-9_-]+$/;
let sentinelWatch = [];
let sentinelAlerts = [];
let sentinelSettings = { auto: false, interval: 15, webhook: '' };
let sentinelRules = null;
let sentinelTimer = null;      // pending setTimeout handle for the next auto-check cycle (null = none armed)
let sentinelNextAt = null;     // when that pending cycle will start (ms epoch)
let sentinelTimerGen = 0;      // bumped on every stop/re-arm so a cycle already running can never re-arm a stale timer
let sentinelBooted = false;
let sentinelAllRunning = false;
const sentinelBusy = new Set();

function sentinelLoad() {
  try { const a = JSON.parse(localStorage.getItem(LS_SENTINEL_WATCH_KEY) || '[]'); sentinelWatch = Array.isArray(a) ? a.filter(e => e && typeof e.token_address === 'string') : []; } catch (e) { sentinelWatch = []; }
  try { const a = JSON.parse(localStorage.getItem(LS_SENTINEL_ALERTS_KEY) || '[]'); sentinelAlerts = Array.isArray(a) ? a.slice(0, SENTINEL_MAX_ALERTS) : []; } catch (e) { sentinelAlerts = []; }
  try {
    const s = JSON.parse(localStorage.getItem(LS_SENTINEL_SETTINGS_KEY) || '{}') || {};
    sentinelSettings = {
      auto: !!s.auto,
      interval: SENTINEL_INTERVALS.indexOf(Number(s.interval)) >= 0 ? Number(s.interval) : 15,
      webhook: (typeof s.webhook === 'string' && SENTINEL_DISCORD_RE.test(s.webhook)) ? s.webhook : ''
    };
  } catch (e) { sentinelSettings = { auto: false, interval: 15, webhook: '' }; }
}
function sentinelSaveWatch() {
  for (let i = 0; i < 3; i++) {
    try { localStorage.setItem(LS_SENTINEL_WATCH_KEY, JSON.stringify(sentinelWatch)); return; } catch (e) {
      // quota: drop the bulky per-event lists from stored snapshots, then retry
      sentinelWatch.forEach(w => ['baseline', 'last'].forEach(k => { const s = w[k] && w[k].sections; if (s && s.liquidity_events && s.liquidity_events.events) s.liquidity_events.events = s.liquidity_events.events.slice(0, i === 0 ? 3 : 0); }));
    }
  }
}
function sentinelSaveAlerts() {
  while (sentinelAlerts.length > SENTINEL_MAX_ALERTS) sentinelAlerts.pop();
  for (;;) { try { localStorage.setItem(LS_SENTINEL_ALERTS_KEY, JSON.stringify(sentinelAlerts)); break; } catch (e) { if (sentinelAlerts.length <= 1) break; sentinelAlerts.pop(); } }
}
function sentinelSaveSettings() { try { localStorage.setItem(LS_SENTINEL_SETTINGS_KEY, JSON.stringify(sentinelSettings)); } catch (e) {} }
function sentinelEntry(addr) { return sentinelWatch.find(w => w.token_address === addr) || null; }
function sentinelShort(a) { a = String(a || ''); return a.length > 12 ? a.slice(0, 4) + '…' + a.slice(-4) : a; }
function sentinelStatus(msg) { const el = document.getElementById('sentinel-status'); if (el) el.textContent = msg; }
function sentinelIsActive() { const el = document.getElementById('tab-sentinel'); return !!(el && el.classList.contains('active')); }

// ---------- badge ----------
function sentinelUnread() { return sentinelAlerts.filter(a => !a.read).length; }
function sentinelUpdateBadge() {
  const b = document.getElementById('sentinel-tab-badge');
  if (!b) return;
  const n = sentinelUnread();
  b.textContent = n > 99 ? '99+' : String(n);
  b.hidden = n === 0;
  const btn = document.getElementById('tab-btn-sentinel');
  if (btn) btn.setAttribute('aria-label', n ? 'Sentinel, ' + n + ' unread alert' + (n === 1 ? '' : 's') : 'Sentinel');
}
function sentinelMarkAllRead() {
  let changed = false;
  sentinelAlerts.forEach(a => { if (!a.read) { a.read = true; changed = true; } });
  if (changed) sentinelSaveAlerts();
  sentinelUpdateBadge();
}

// ---------- boot / tab open ----------
function initSentinelBoot() {
  if (sentinelBooted) return;
  sentinelBooted = true;
  sentinelLoad();
  sentinelUpdateBadge();
  sentinelApplyTimer();
}
function initSentinel() {
  initSentinelBoot();
  if (typeof loadPersisted === 'function') loadPersisted();
  const auto = document.getElementById('sentinel-auto');
  const sel = document.getElementById('sentinel-interval');
  const hook = document.getElementById('sentinel-webhook');
  if (auto) auto.checked = !!sentinelSettings.auto;
  if (sel) sel.value = String(sentinelSettings.interval);
  if (hook && document.activeElement !== hook) hook.value = sentinelSettings.webhook || '';
  renderSentinel();
  sentinelMarkAllRead();
  sentinelRenderNotifyState();
  if (!sentinelRules) sentinelLoadRules();
}
async function sentinelLoadRules() {
  const el = document.getElementById('sentinel-rules');
  try {
    const r = await fetch('/api/sentinel/rules');
    const d = await r.json();
    if (!r.ok || !Array.isArray(d.rules)) throw new Error(d.error || ('HTTP ' + r.status));
    sentinelRules = d;
    el.innerHTML = '<table class="sn-rules"><thead><tr><th>Rule</th><th>Fires when</th><th>Compared with</th><th>Severity</th><th>Data</th></tr></thead><tbody>' +
      d.rules.map(x => '<tr><td data-label="Rule"><strong>' + escHtml(x.title) + '</strong></td><td data-label="Fires when">' + escHtml(x.threshold) + '</td><td data-label="Compared with">' + escHtml(x.compares) + '</td><td data-label="Severity"><span class="sn-sev sev-' + escHtml(x.severity) + '">' + escHtml(x.severity) + '</span></td><td data-label="Data"><span class="sn-src">' + escHtml((x.endpoints || []).join(', ')) + '</span></td></tr>').join('') +
      '</tbody></table><p class="muted" style="font-size:11.5px;margin:8px 0 0;">A rule is skipped (never guessed) when its data is unavailable on either check. Alerts describe observed changes in public onchain data; they are not accusations and not investment advice.</p>';
  } catch (e) {
    el.innerHTML = '<p class="sn-err">Rules could not be loaded: ' + escHtml(e.message || e) + '</p>';
  }
}

// ---------- watchlist ----------
function sentinelLikedCandidates() {
  if (typeof loadPersisted === 'function') loadPersisted();
  const pools = (typeof pickerPools === 'function' ? pickerPools() : []).concat(typeof importedPools !== 'undefined' ? importedPools : []);
  return Array.from(typeof likedKeys !== 'undefined' ? likedKeys : []).map(key => {
    const pool = pools.find(p => coinKey(p) === key) || null;
    const token = pool ? (pool.token_address || null) : key;  // an unresolved like key is validated by the import lookup
    return { key: key, token: token, label: pool ? (pool.token_symbol || pool.name || sentinelShort(key)) : 'Liked ' + sentinelShort(key) };
  });
}
function renderSentinelLiked() {
  const el = document.getElementById('sentinel-liked');
  if (!el) return;
  const items = sentinelLikedCandidates();
  if (!items.length) { el.innerHTML = '<span class="muted">Like coins on the Scout tab to add them here in one click.</span>'; return; }
  el.innerHTML = '<span class="muted">From your likes:</span>' + items.map(it => {
    if (!it.token) return '<button class="action-pill" type="button" disabled title="No token address is known for this pool">' + escHtml(it.label) + '</button>';
    if (sentinelEntry(it.token)) return '<button class="action-pill" type="button" disabled title="Already watched">&#10003; ' + escHtml(it.label) + '</button>';
    return '<button class="action-pill" type="button" onclick="sentinelAddToken(' + "'" + addrParam(it.token) + "'" + ')">+ ' + escHtml(it.label) + '</button>';
  }).join('');
}
async function sentinelAddAddress() {
  const input = document.getElementById('sentinel-address');
  const addr = (input.value || '').trim();
  if (!addr) { sentinelStatus('Paste a token address first.'); input.focus(); return; }
  if (!SENTINEL_ADDR_RE.test(addr)) { sentinelStatus('Not a valid Solana address.'); showToast('Not a valid Solana address.', 'err'); return; }
  const ok = await sentinelAddToken(addr);
  if (ok) input.value = '';
}
async function sentinelAddToken(addr) {
  initSentinelBoot();
  if (sentinelEntry(addr)) { showToast('Already on your Sentinel watchlist.', 'err'); return false; }
  if (sentinelWatch.length >= SENTINEL_MAX_WATCH) { showToast('Sentinel watches up to ' + SENTINEL_MAX_WATCH + ' tokens.', 'err'); return false; }
  const btn = document.getElementById('sentinel-add-btn');
  if (btn) btn.disabled = true;
  sentinelStatus('Looking up ' + sentinelShort(addr) + '…');
  try {
    // existing import lookup = existing server-side address validation + main-pool resolution
    const res = await fetch('/api/token/' + encodeURIComponent(addr));
    const data = await res.json();
    if (!res.ok || data.error || !data.pool) throw new Error((data && data.error) || 'Lookup failed');
    const p = data.pool;
    sentinelWatch.push({
      token_address: addr, name: p.token_name || p.name || sentinelShort(addr), symbol: p.token_symbol || null,
      pool_name: p.name || null, added_at: new Date().toISOString(), baseline: null, last: null, last_error: null
    });
    sentinelSaveWatch();
    renderSentinel();
    showToast('Watching ' + (p.token_symbol || p.name) + (data.mode === 'sample' ? ' (SAMPLE data)' : '') + ' — recording baseline…', 'ok');
    await sentinelCheckOne(addr);
    sentinelApplyTimer();
    return true;
  } catch (e) {
    sentinelStatus('Could not add that address: ' + (e.message || e));
    showToast('Could not add that address: ' + (e.message || e), 'err');
    return false;
  } finally {
    if (btn) btn.disabled = false;
  }
}
function sentinelRemove(addr) {
  sentinelWatch = sentinelWatch.filter(w => w.token_address !== addr);
  sentinelSaveWatch();
  sentinelApplyTimer();
  renderSentinel();
}
function sentinelRebaseline(addr) {
  const w = sentinelEntry(addr);
  if (!w || !w.last) return;
  w.baseline = w.last;
  sentinelSaveWatch();
  renderSentinel();
  showToast('Baseline reset to the last check for ' + (w.symbol || w.name) + '.', 'ok');
}

// ---------- checks ----------
function sentinelCompact(snap) {
  const s = JSON.parse(JSON.stringify(snap));
  delete s.cached;
  if (s.sections && s.sections.liquidity_events && Array.isArray(s.sections.liquidity_events.events)) s.sections.liquidity_events.events = s.sections.liquidity_events.events.slice(0, 10);
  return s;
}
async function sentinelCheckOne(addr) {
  const w = sentinelEntry(addr);
  if (!w || sentinelBusy.has(addr)) return;
  let investId = null;
  sentinelBusy.add(addr);
  renderSentinelWatch();
  try {
    const r = await fetch('/api/sentinel/check?address=' + encodeURIComponent(addr));
    const snap = await r.json();
    if (!r.ok || snap.error) throw new Error(snap.error || ('HTTP ' + r.status));
    if (snap.mode === 'unavailable') { w.last_error = 'No source returned data for this token on this check.'; return; }
    const current = sentinelCompact(snap);
    if (!w.baseline) {
      w.baseline = current; w.last = current; w.last_error = null;
      sentinelStatus('Baseline recorded for ' + (w.symbol || w.name) + ' at ' + fmtStamp(current.checked_at) + '.');
      return;
    }
    const dr = await fetch('/api/sentinel/diff', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ baseline: w.baseline, last: w.last, current: current }) });
    const diff = await dr.json();
    if (!dr.ok || diff.error) throw new Error(diff.error || ('HTTP ' + dr.status));
    w.last = current; w.last_error = null; w.last_skipped = (diff.skipped || []).length;
    if ((diff.events || []).length) investId = await sentinelRaise(w, current, diff);
    else sentinelStatus('Checked ' + (w.symbol || w.name) + ' at ' + fmtStamp(current.checked_at) + ' — no rule crossed.');
  } catch (e) {
    w.last_error = 'Check failed: ' + (e.message || e);
  } finally {
    sentinelBusy.delete(addr);
    sentinelSaveWatch();
    renderSentinel();
  }
  // P1: the alert is already stored and shown; its automatic investigation runs now, before the next
  // token is checked, so CoinGecko calls stay sequential inside the existing check loop.
  if (investId) await sentinelInvestigate(investId, 'auto');
}
async function sentinelCheckAll(fromTimer) {
  if (sentinelAllRunning) return null;
  if (!sentinelWatch.length) { if (!fromTimer) sentinelStatus('Add a token to the watchlist first.'); return null; }
  sentinelAllRunning = true;
  const btn = document.getElementById('sentinel-checkall-btn');
  if (btn) btn.disabled = true;
  try {
    const addrs = sentinelWatch.map(w => w.token_address);
    for (let i = 0; i < addrs.length; i++) {
      sentinelStatus('Checking ' + (i + 1) + ' of ' + addrs.length + '…');
      await sentinelCheckOne(addrs[i]);  // one at a time: stays inside the CoinGecko rate budget
    }
    const msg = 'Checked ' + addrs.length + ' token' + (addrs.length === 1 ? '' : 's') + ' at ' + fmtStamp() + '.';
    sentinelStatus(msg + sentinelAutoText());
    return msg;
  } finally {
    sentinelAllRunning = false;
    if (btn) btn.disabled = false;
  }
}
function sentinelAutoText() {
  if (!sentinelSettings.auto || !sentinelTimer) return '';
  return ' Auto-check every ' + sentinelSettings.interval + ' min while this page is open' + (sentinelNextAt ? ' (next ≈ ' + fmtStamp(new Date(sentinelNextAt).toISOString()).slice(0, 5) + ')' : '') + '.';
}
// Fix 3: auto-check is a self-rescheduling setTimeout (no fixed-rate timer). The
// next cycle is armed only after the previous cycle has finished, so the gap
// between cycles is the selected interval and sentinelNextAt is the real start
// of the next cycle. At most one timeout is pending; stopping auto-check or
// changing the interval bumps sentinelTimerGen, so a cycle that is still
// running when that happens finishes without re-arming (no orphaned timers).
function sentinelStopTimer() {
  if (sentinelTimer) clearTimeout(sentinelTimer);
  sentinelTimer = null;
  sentinelNextAt = null;
  sentinelTimerGen += 1;
}
function sentinelScheduleNext() {
  if (sentinelTimer) { clearTimeout(sentinelTimer); sentinelTimer = null; }
  sentinelNextAt = null;
  if (!sentinelSettings.auto || !sentinelWatch.length) return;
  const gen = sentinelTimerGen;
  const ms = sentinelSettings.interval * 60000;
  sentinelNextAt = Date.now() + ms;
  sentinelTimer = setTimeout(() => { sentinelAutoCycle(gen); }, ms);
}
async function sentinelAutoCycle(gen) {
  if (gen !== sentinelTimerGen) return;  // stopped or re-armed after this timeout was set
  sentinelTimer = null;
  sentinelNextAt = null;
  let msg = null;
  try {
    msg = await sentinelCheckAll(true);  // the existing in-flight guard (sentinelAllRunning) still prevents overlap
  } finally {
    if (gen === sentinelTimerGen) {
      sentinelScheduleNext();  // one full interval after this cycle finished
      if (msg) sentinelStatus(msg + sentinelAutoText());  // now shows the real next-check time
    }
  }
}
function sentinelApplyTimer() {
  sentinelStopTimer();
  sentinelScheduleNext();
}
function sentinelSetAuto(on) {
  sentinelSettings.auto = !!on;
  sentinelSaveSettings();
  sentinelApplyTimer();
  sentinelStatus(on ? (sentinelWatch.length ? 'Auto-check on.' + sentinelAutoText() : 'Auto-check on — add a token to start.') : 'Auto-check off.');
}
function sentinelSetInterval(v) {
  const n = Number(v);
  if (SENTINEL_INTERVALS.indexOf(n) < 0) return;
  sentinelSettings.interval = n;
  sentinelSaveSettings();
  sentinelApplyTimer();
  if (sentinelSettings.auto) sentinelStatus('Auto-check interval set.' + sentinelAutoText());
}

// ---------- alerts ----------
function sentinelLocalRules(events, why) {
  // shown only if the briefing request itself failed - same labelled rule-based list the server would return
  return 'Rule-based alert (' + why + '): ' + events.length + ' event(s) fired.' + NL + events.map(ev => '- ' + String(ev.severity).toUpperCase() + ' · ' + ev.title + ': ' + ev.message).join(NL);
}
async function sentinelRaise(w, current, diff) {
  let b = null, why = '';
  try {
    const r = await fetch('/api/sentinel/explain', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: { address: w.token_address, name: w.name, symbol: w.symbol }, mode: current.mode, events: diff.events }) });
    b = await r.json();
    if (!r.ok || b.error) { why = 'briefing request failed: ' + (b.error || ('HTTP ' + r.status)); b = null; }
  } catch (e) { why = 'briefing request failed'; b = null; }
  const alert = {
    id: 'sn-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
    created_at: new Date().toISOString(), checked_at: current.checked_at,
    token_address: w.token_address, name: w.name, symbol: w.symbol, mode: current.mode,
    severity: (b && b.severity) || diff.severity || 'info',
    text: b ? b.text : sentinelLocalRules(diff.events, why),
    text_source: b ? b.source : 'rules', model: b ? b.model : null, note: b ? b.note : why,
    events: diff.events, read: sentinelIsActive() && document.visibilityState === 'visible'
  };
  sentinelAlerts.unshift(alert);
  sentinelSaveAlerts();
  sentinelUpdateBadge();
  sentinelStatus(alert.severity.toUpperCase() + ' alert for ' + (w.symbol || w.name) + ' at ' + fmtStamp(alert.created_at) + '.');
  showToast('Sentinel ' + alert.severity + ': ' + (w.symbol || w.name) + ' — ' + diff.events.map(e => e.title).join(', '), alert.severity === 'info' ? 'ok' : 'err');
  if (alert.severity === 'warning' || alert.severity === 'critical') {
    sentinelNotify(alert);
    sentinelDiscord(alert);
  }
  // P1: warning / critical alerts are investigated automatically (once per alert, 30-min cooldown per token + rule);
  // info alerts get a manual Investigate button instead. The caller runs it after this check has finished.
  if (sentinelAutoInvestDue(alert).length) return alert.id;
  if (sentinelAutoInvestRules(alert).length) {
    alert.investigation_auto = true;
    alert.investigation_note = 'Auto-investigation skipped: this token and rule were investigated automatically less than 30 minutes ago. Use Investigate to run it now.';
    sentinelSaveAlerts();
  }
  return null;
}

// ---------- P1: alert investigation (Research Agent tools, evidence-based report) ----------
function sentinelCooldownLoad() {
  try { const o = JSON.parse(localStorage.getItem(LS_SENTINEL_INVEST_COOLDOWN_KEY) || '{}'); return (o && typeof o === 'object' && !Array.isArray(o)) ? o : {}; } catch (e) { return {}; }
}
function sentinelCooldownSave(o) {
  const now = Date.now();
  Object.keys(o).forEach(k => { if (!(now - Number(o[k]) < SENTINEL_INVEST_COOLDOWN_MS)) delete o[k]; });
  try { localStorage.setItem(LS_SENTINEL_INVEST_COOLDOWN_KEY, JSON.stringify(o)); } catch (e) {}
}
function sentinelAutoInvestRules(alert) {
  const rules = [];
  (alert.events || []).forEach(e => { if (e && SENTINEL_INVEST_AUTO_SEVERITIES.indexOf(e.severity) >= 0 && rules.indexOf(e.rule) < 0) rules.push(e.rule); });
  return rules;
}
function sentinelAutoInvestDue(alert) {
  if (alert.investigation_auto) return [];  // at most one automatic investigation per alert
  const cd = sentinelCooldownLoad();
  const now = Date.now();
  return sentinelAutoInvestRules(alert).filter(r => !(now - Number(cd[alert.token_address + '|' + r] || 0) < SENTINEL_INVEST_COOLDOWN_MS));
}
function sentinelCompactReport(inv) {
  const cut = (s, n) => { const t = String(s == null ? '' : s); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
  const S = inv.sections || {};
  const secs = {};
  ['what_changed', 'data_shows', 'possible_explanations', 'unknowns', 'observed_at'].forEach(k => { secs[k] = cut(S[k], 1500); });
  const rep = {
    sections: secs,
    source: inv.source === 'gemini' ? 'gemini' : 'rules',
    model: inv.model ? cut(inv.model, 60) : null,
    note: inv.note ? cut(inv.note, 240) : null,
    label: cut(inv.label, 120),
    mode: inv.mode === 'sample' ? 'sample' : 'live',
    trigger: inv.trigger === 'auto' ? 'auto' : 'manual',
    observed_at: cut(inv.observed_at, 40),
    holder_methodology: inv.holder_concentration && inv.holder_concentration.methodology ? cut(inv.holder_concentration.methodology, 700) : null,
    evidence: (inv.evidence || []).slice(0, 16).map(x => ({ label: cut(x.label, 80), display: cut(x.display, 60), endpoint: cut(x.endpoint, 40), source: cut(x.source, 140) })),
    steps: (inv.steps || []).slice(0, 12).map(s => ({ tool: cut(s.tool, 60), status: cut(s.status, 12) }))
  };
  while (JSON.stringify(rep).length > SENTINEL_INVEST_MAX_CHARS && rep.evidence.length) rep.evidence.pop();
  if (JSON.stringify(rep).length > SENTINEL_INVEST_MAX_CHARS) { rep.steps = []; Object.keys(secs).forEach(k => { secs[k] = cut(secs[k], 700); }); }
  return rep;
}
async function sentinelInvestigate(alertId, trigger) {
  const al = sentinelAlerts.find(a => a.id === alertId);
  if (!al || sentinelInvestBusy.has(alertId)) return;
  if (trigger === 'auto') {
    if (al.investigation_auto) return;
    al.investigation_auto = true;
    const cd = sentinelCooldownLoad();
    const now = Date.now();
    sentinelAutoInvestRules(al).forEach(r => { cd[al.token_address + '|' + r] = now; });
    sentinelCooldownSave(cd);
  }
  sentinelInvestBusy.add(alertId);
  al.investigation_note = null;
  sentinelSaveAlerts();
  renderSentinelAlerts();  // loading state; the alert itself stays readable above it
  sentinelStatus('Investigating the ' + al.severity + ' alert for ' + (al.symbol || al.name) + '…');
  let note = null;
  try {
    const r = await fetch('/api/sentinel/investigate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: { address: al.token_address, name: al.name, symbol: al.symbol }, mode: al.mode, events: al.events, trigger: trigger, alert_checked_at: al.checked_at }) });
    let d = null;
    try { d = await r.json(); } catch (e) { d = null; }
    if (!r.ok || !d || d.error) note = (r.status === 429 ? 'Investigation rate-limited: ' : 'Investigation failed: ') + ((d && d.error) || ('HTTP ' + r.status));
    else if (d.status === 'skipped') note = d.note || 'Auto-investigation skipped.';
    else if (d.investigation) al.investigation = sentinelCompactReport(d.investigation);
    else note = 'Investigation failed: empty response.';
  } catch (e) {
    note = 'Investigation failed: ' + (e.message || e);
  } finally {
    sentinelInvestBusy.delete(alertId);
    // a failed or rate-limited investigation never touches the alert's own text, events or severity
    al.investigation_note = note ? note + ' The alert itself is unchanged; use the button to retry.' : null;
    sentinelSaveAlerts();
    renderSentinelAlerts();
    sentinelStatus(note ? 'Investigation for ' + (al.symbol || al.name) + ' did not complete.' : 'Investigation for ' + (al.symbol || al.name) + ' attached at ' + fmtStamp() + '.');
  }
}
function sentinelInvestHtml(al) {
  const id = String(al.id || '').replace(/[^A-Za-z0-9_-]/g, '');
  const busy = sentinelInvestBusy.has(al.id);
  const inv = al.investigation;
  const autoKind = sentinelAutoInvestRules(al).length > 0;
  const btn = '<button class="action-pill" type="button" ' + (busy ? 'disabled ' : '') + 'onclick="sentinelInvestigate(' + "'" + id + "', 'manual'" + ')">' + (inv ? 'Re-run investigation' : 'Investigate') + '</button>';
  let h = '<div class="sn-inv"><div class="sn-inv-head"><strong>AI investigation</strong>';
  if (inv) {
    h += (inv.mode === 'sample' ? '<span class="mode-badge mode-sample">SAMPLE</span>' : '') +
      '<span class="muted">' + escHtml(inv.label || (inv.source === 'gemini' ? 'Google Gemini' : 'Rule-based investigation summary')) + ' · ' + (inv.trigger === 'auto' ? 'auto' : 'manual') + '</span>';
  } else if (!busy) {
    h += '<span class="muted">' + (autoKind ? 'Not investigated yet.' : 'Info alerts are investigated on request only.') + '</span>';
  }
  h += '<span class="sn-row-actions">' + btn + '</span></div>';
  if (busy) h += '<div class="sn-inv-loading" role="status"><span class="sn-inv-pulse" aria-hidden="true"></span>Investigating with the Research Agent tools (fresh CoinGecko + Solana RPC data)…</div>';
  if (inv) {
    const S = inv.sections || {};
    const sec = (title, body) => '<div class="sn-inv-sec"><h5>' + title + '</h5><p>' + escHtml(body || 'n/a') + '</p></div>';
    const ev = (inv.evidence || []).map(x => '<li>' + escHtml(x.label) + ': <strong>' + escHtml(x.display) + '</strong> <span class="sn-ep" title="' + escHtml(x.source || '') + '">· ' + escHtml(x.source === 'SAMPLE' ? 'SAMPLE · ' + (x.endpoint || '') : (x.endpoint || 'n/a')) + '</span></li>').join('');
    h += sec('What changed', S.what_changed) +
      (inv.source === 'gemini' ? sec('What the data shows', S.data_shows) : '<div class="sn-inv-sec"><h5>What the data shows</h5></div>') +
      (ev ? '<ul class="sn-evidence">' + ev + '</ul>' : '<p class="muted" style="margin:2px 0 0;font-size:12px;">No fresh figures could be fetched.</p>') +
      (inv.holder_methodology ? '<p class="sn-inv-note">Holder methodology: ' + escHtml(inv.holder_methodology) + '</p>' : '') +
      sec('Possible explanations (hedged — not confirmed causes)', S.possible_explanations) +
      sec('Unknowns', S.unknowns) +
      '<div class="sn-inv-sec"><h5>Observed at</h5><p><span class="ai-stamp" title="' + escHtml(S.observed_at || '') + '">' + escHtml(fmtStampFull(S.observed_at)) + '</span>' +
        (inv.source === 'gemini' ? ' · written by Google Gemini' + (inv.model ? ' (' + escHtml(inv.model) + ')' : '') + ' from the tool data and verified' : ' · rule-based' + (inv.note ? ' — ' + escHtml(inv.note) : '')) + '</p></div>';
  }
  if (al.investigation_note) h += '<div class="sn-inv-note">' + escHtml(al.investigation_note) + '</div>';
  return h + '</div>';
}
function sentinelClearAlerts() {
  sentinelAlerts = [];
  sentinelSaveAlerts();
  sentinelUpdateBadge();
  renderSentinelAlerts();
}

// ---------- delivery: browser notifications + optional Discord webhook ----------
function sentinelRenderNotifyState() {
  const el = document.getElementById('sentinel-notify-status');
  const btn = document.getElementById('sentinel-notify-btn');
  if (!el) return;
  if (!('Notification' in window)) { el.textContent = 'This browser does not support notifications.'; if (btn) btn.disabled = true; return; }
  const p = Notification.permission;
  el.textContent = p === 'granted' ? 'Notifications enabled.' : (p === 'denied' ? 'Notifications are blocked in this browser’s site settings.' : 'Notifications off.');
  if (btn) btn.disabled = p === 'granted' || p === 'denied';
}
async function sentinelEnableNotifications() {
  if (!('Notification' in window)) { sentinelRenderNotifyState(); return; }
  try { await Notification.requestPermission(); } catch (e) {}
  sentinelRenderNotifyState();
}
function sentinelNotify(alert) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  try {
    const n = new Notification('TailLens Sentinel · ' + alert.severity.toUpperCase() + ' · ' + (alert.symbol || alert.name) + (alert.mode === 'sample' ? ' (SAMPLE)' : ''), { body: String(alert.text || '').slice(0, 240), tag: 'poolscout-sentinel-' + alert.token_address });
    n.onclick = () => { window.focus(); showTab('sentinel'); n.close(); };
  } catch (e) {}
}
function sentinelDiscordContent(alert) {
  const ev = [];
  (alert.events || []).forEach(e => (e.evidence || []).slice(0, 3).forEach(x => ev.push('• ' + x.label + ': ' + x.display + ' [' + (x.endpoint || x.source || 'n/a') + ']')));
  const src = alert.text_source === 'gemini' ? 'Gemini briefing: ' : '';  // rule-based text already starts with its own label
  const body = '**TailLens Sentinel — ' + alert.severity.toUpperCase() + '**' + NL +
    'Token: ' + (alert.symbol || alert.name) + ' (' + alert.token_address + ')' + (alert.mode === 'sample' ? ' · SAMPLE DATA' : '') + NL +
    src + String(alert.text || '') + NL + 'Evidence:' + NL + ev.slice(0, 6).join(NL) + NL +
    'Observed changes in public onchain data; not investment advice.';
  return body.slice(0, 1900);
}
async function sentinelPostDiscord(content) {
  const url = sentinelSettings.webhook;
  if (!url || !SENTINEL_DISCORD_RE.test(url)) return false;
  try {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: 'TailLens Sentinel', content: content, allowed_mentions: { parse: [] } }) });
    return r.ok;
  } catch (e) { return false; }
}
async function sentinelDiscord(alert) {
  if (!sentinelSettings.webhook) return;
  const ok = await sentinelPostDiscord(sentinelDiscordContent(alert));
  const el = document.getElementById('sentinel-webhook-status');
  if (el) el.textContent = ok ? 'Last alert posted to Discord at ' + fmtStamp() + '.' : 'Discord webhook post failed at ' + fmtStamp() + ' — check the URL.';
}
function sentinelSaveWebhook() {
  const input = document.getElementById('sentinel-webhook');
  const el = document.getElementById('sentinel-webhook-status');
  const v = (input.value || '').trim();
  if (v && !SENTINEL_DISCORD_RE.test(v)) { el.textContent = 'That is not a Discord webhook URL (https://discord.com/api/webhooks/…). Nothing was saved.'; return; }
  sentinelSettings.webhook = v;
  sentinelSaveSettings();
  el.textContent = v ? 'Saved in this browser. Warning and critical alerts will be posted to this webhook only.' : 'Discord delivery disabled.';
}
async function sentinelTestWebhook() {
  const el = document.getElementById('sentinel-webhook-status');
  if (!sentinelSettings.webhook) { el.textContent = 'Save a Discord webhook URL first.'; return; }
  const ok = await sentinelPostDiscord('TailLens Sentinel test message — this webhook will receive warning and critical alerts while the Sentinel page is open.');
  el.textContent = ok ? 'Test message delivered.' : 'Test message failed — check the webhook URL.';
}

// ---------- rendering ----------
function sentinelCell(sec, valueHtml) {
  if (!sec) return '<span class="sn-val">n/a</span>';
  const ep = escHtml(sec.endpoint || '');
  const title = escHtml(sec.source || '');
  if (!sec.available) return '<span class="sn-val">n/a</span><span class="sn-src sn-na" title="' + escHtml(sec.reason || '') + '">unavailable · ' + ep + '</span>';
  const tag = sec.source === 'SAMPLE' ? 'SAMPLE · ' + ep : ep;
  return '<span class="sn-val">' + valueHtml + '</span><span class="sn-src" title="' + title + '">' + escHtml(tag) + '</span>';
}
function sentinelAuthText(sec) {
  if (!sec || !sec.available) return '';
  const f = v => v ? 'set (' + escHtml(sentinelShort(v)) + ')' : 'revoked';
  return 'Mint ' + f(sec.mint_authority) + '<br>Freeze ' + f(sec.freeze_authority);
}
function sentinelTradesText(sec) {
  if (!sec || !sec.available) return '';
  return escHtml(sec.buy_count + ' buys / ' + sec.sell_count + ' sells') + '<br><span class="muted" style="font-size:11px;">sells ' + (sec.sell_share_pct == null ? 'n/a' : escHtml(Number(sec.sell_share_pct).toFixed(1) + '%')) + ' of ' + escHtml(fmtUsd((sec.buy_volume_usd || 0) + (sec.sell_volume_usd || 0))) + '</span>';
}
function renderSentinelWatch() {
  const body = document.getElementById('sentinel-watch-body');
  const count = document.getElementById('sentinel-watch-count');
  if (!body) return;
  if (count) count.textContent = sentinelWatch.length + ' / ' + SENTINEL_MAX_WATCH;
  if (!sentinelWatch.length) { body.innerHTML = '<tr class="empty-row"><td colspan="9" class="sn-empty">No tokens watched yet. Paste a token address above or add one of your liked coins.</td></tr>'; return; }
  body.innerHTML = sentinelWatch.map(w => {
    const s = (w.last && w.last.sections) || {};
    const a = addrParam(w.token_address);
    const busy = sentinelBusy.has(w.token_address);
    const mode = w.last ? w.last.mode : null;
    const holders = s.holders && s.holders.available && s.holders.count != null ? Number(s.holders.count).toLocaleString() : 'n/a';
    return '<tr>' +
      '<td data-label="Token"><strong>' + escHtml(w.symbol || w.name) + '</strong>' + (mode ? ' <span class="mode-badge ' + (mode === 'sample' ? 'mode-sample' : 'mode-live') + '">' + (mode === 'sample' ? 'SAMPLE' : 'LIVE') + '</span>' : '') +
        '<span class="sn-src" title="' + escHtml(w.token_address) + '">' + escHtml(sentinelShort(w.token_address)) + (w.last && w.last.main_pool && w.last.main_pool.name ? ' · ' + escHtml(w.last.main_pool.name) : '') + '</span></td>' +
      '<td data-label="Price">' + (w.last ? sentinelCell(s.price, escHtml(fmtMemoValue('price_usd', s.price && s.price.value_usd))) : '—') + '</td>' +
      '<td data-label="Main-pool liquidity">' + (w.last ? sentinelCell(s.liquidity, escHtml(fmtUsd(s.liquidity && s.liquidity.value_usd))) : '—') + '</td>' +
      '<td data-label="Top-10 share">' + (w.last ? sentinelCell(s.top_holders, s.top_holders && s.top_holders.top10_share_pct != null ? escHtml(Number(s.top_holders.top10_share_pct).toFixed(2) + '%') : 'n/a') : '—') + '</td>' +
      '<td data-label="Holders">' + (w.last ? sentinelCell(s.holders, escHtml(holders)) : '—') + '</td>' +
      '<td data-label="Authorities">' + (w.last ? sentinelCell(s.authorities, sentinelAuthText(s.authorities)) : '—') + '</td>' +
      '<td data-label="Recent trades">' + (w.last ? sentinelCell(s.trades, sentinelTradesText(s.trades)) : '—') + '</td>' +
      '<td data-label="Last check">' + (busy ? '<span class="muted">Checking…</span>' : (w.last ? '<span class="ai-stamp" title="' + escHtml(fmtStampFull(w.last.checked_at)) + '">' + fmtStamp(w.last.checked_at) + '</span>' : '<span class="muted">not yet</span>')) +
        (w.baseline ? '<span class="sn-src" title="' + escHtml(fmtStampFull(w.baseline.checked_at)) + '">baseline ' + fmtStamp(w.baseline.checked_at) + '</span>' : '') +
        (w.last_error ? '<div class="sn-err">' + escHtml(w.last_error) + '</div>' : '') + '</td>' +
      '<td data-label=""><span class="sn-row-actions">' +
        '<button class="action-pill" type="button" ' + (busy ? 'disabled ' : '') + 'onclick="sentinelCheckOne(' + "'" + a + "'" + ')">Check now</button>' +
        (w.last ? '<button class="action-pill" type="button" title="Use the last check as the new baseline" onclick="sentinelRebaseline(' + "'" + a + "'" + ')">Re-baseline</button>' : '') +
        '<button class="action-pill" type="button" onclick="sentinelRemove(' + "'" + a + "'" + ')">Remove</button>' +
      '</span></td></tr>';
  }).join('');
}
function renderSentinelAlerts() {
  const el = document.getElementById('sentinel-alerts');
  if (!el) return;
  if (!sentinelAlerts.length) { el.innerHTML = '<div class="sn-empty">No alerts yet. Alerts appear here when a check crosses a rule threshold.</div>'; return; }
  el.innerHTML = sentinelAlerts.map(al => {
    const sev = ['info', 'warning', 'critical'].indexOf(al.severity) >= 0 ? al.severity : 'info';
    const src = al.text_source === 'gemini' ? 'Google Gemini' + (al.model ? ' (' + escHtml(al.model) + ')' : '') : 'Rule-based' + (al.note ? ' — ' + escHtml(al.note) : '');
    const ev = (al.events || []).map(e => '<li><strong>' + escHtml(e.title) + '</strong> <span class="sn-sev sev-' + escHtml(e.severity) + '">' + escHtml(e.severity) + '</span><ul class="sn-evidence">' +
      (e.evidence || []).map(x => '<li>' + escHtml(x.label) + ': <strong>' + escHtml(x.display) + '</strong> <span class="sn-ep" title="' + escHtml(x.source || '') + '">· ' + escHtml(x.source === 'SAMPLE' ? 'SAMPLE · ' + (x.endpoint || '') : (x.endpoint || x.source || 'n/a')) + '</span></li>').join('') + '</ul></li>').join('');
    return '<div class="sn-alert sev-' + sev + (al.read ? '' : ' unread') + '">' +
      '<div class="sn-alert-head"><span class="sn-sev sev-' + sev + '">' + sev + '</span><strong>' + escHtml(al.symbol || al.name) + '</strong>' +
      (al.mode === 'sample' ? '<span class="mode-badge mode-sample">SAMPLE</span>' : '') +
      '<span class="ai-stamp" title="' + escHtml(fmtStampFull(al.created_at)) + '">' + escHtml(fmtStampFull(al.created_at)) + '</span></div>' +
      '<div class="muted" style="font-size:11px;">Briefing: ' + src + '</div>' +
      '<div class="sn-text">' + escHtml(al.text) + '</div>' +
      '<ul class="sn-evidence">' + ev + '</ul>' + sentinelInvestHtml(al) + '</div>';
  }).join('');
}
function renderSentinel() {
  renderSentinelLiked();
  renderSentinelWatch();
  renderSentinelAlerts();
}

// Clearing stored data (edge dock) also clears Sentinel's own keys, so that
// dialog stays truthful about removing everything TailLens stored.
if (typeof confirmClearCache === 'function') {
  const sentinelPrevClear = confirmClearCache;
  confirmClearCache = function () {
    [LS_SENTINEL_WATCH_KEY, LS_SENTINEL_ALERTS_KEY, LS_SENTINEL_SETTINGS_KEY, LS_SENTINEL_INVEST_COOLDOWN_KEY].forEach(k => { try { localStorage.removeItem(k); } catch (e) {} });
    sentinelWatch = []; sentinelAlerts = []; sentinelSettings = { auto: false, interval: 15, webhook: '' };
    sentinelApplyTimer(); sentinelUpdateBadge();
    if (sentinelIsActive()) initSentinel();
    return sentinelPrevClear.apply(this, arguments);
  };
}
initSentinelBoot();
</script>
</body>
</html>
"""


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}


def _cg_upstream_error(exc: CoinGeckoError) -> JSONResponse | None:
    """Map a CoinGecko failure to an honest API response. Returns None only
    for a genuine 404, where the sample/404 handling should take over -
    rate limits, upstream 5xx and network failures are NOT 'token not
    found' and must never be reported as such."""
    status = getattr(exc, "status", None)
    if status == 404:
        return None
    if status == 429:
        return JSONResponse({"error": "CoinGecko rate limit reached - please try again in a minute."}, status_code=429)
    label = f"HTTP {status}" if status else "network error"
    return JSONResponse({"error": f"CoinGecko is temporarily unavailable ({label}) - please try again shortly."}, status_code=502)


# FIX-5: every user-supplied address is checked before it reaches CoinGecko,
# Solana RPC or a cache key. The built-in SAMPLE addresses stay allowed.
_SAMPLE_ADDRS = set(list_sample_token_addresses()) | {p["address"] for p in get_sample_pools()}


def _addr_ok(a) -> bool:
    return isinstance(a, str) and (bool(_BASE58_RE.match(a)) or a in _SAMPLE_ADDRS)


def _bad_addr() -> JSONResponse:
    return JSONResponse({"error": "Not a valid Solana address."}, status_code=400)


def _client_ip(request: Request) -> str:
    """FIX-10: behind Vercel's proxy the socket peer is not the user. Vercel's
    edge sets x-forwarded-for / x-real-ip; they are trusted only on Vercel."""
    if os.environ.get("VERCEL"):
        fwd = request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip") or ""
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# Best-effort protection for the public AI endpoints (per server instance):
# a per-IP sliding window over the Gemini-backed routes, plus a short
# cache of successful agent reports per token.
_AI_RATE: dict[str, list[float]] = {}
_AI_RATE_MAX = 12
_AI_RATE_WINDOW = 300.0
_AGENT_CACHE: dict[str, tuple[float, dict]] = {}
_AGENT_CACHE_TTL = 120.0
_AGENT_DEADLINE_S = 52.0   # whole /api/agent request, inside the 60s Vercel limit
_AGENT_FC_BUDGET_S = 35.0  # the Gemini function-calling attempt


_CACHE_MAX_SIZE = 256
_RATE_MAX_KEYS = 1024


def _cache_set(cache: dict, key, value, ttl: float, max_size: int = _CACHE_MAX_SIZE) -> None:
    """Store a timestamped (monotonic_ts, ...) entry while bounding cache size."""
    if key not in cache and len(cache) >= max_size:
        now = time.monotonic()
        expired = [k for k, v in cache.items() if now - v[0] >= ttl]
        for k in expired:
            del cache[k]
        while len(cache) >= max_size:
            oldest = min(cache, key=lambda k: cache[k][0])
            del cache[oldest]
    cache[key] = value


def _rate_prune(bucket: dict[str, list[float]], now: float, window: float, max_keys: int = _RATE_MAX_KEYS) -> None:
    """Evict expired IP buckets (and oldest active ones if still above cap)."""
    if len(bucket) < max_keys:
        return
    expired = [k for k, hits in bucket.items() if all(now - t >= window for t in hits)]
    for k in expired:
        del bucket[k]
    while len(bucket) >= max_keys:
        oldest = min(bucket, key=lambda k: max(bucket[k]) if bucket[k] else 0.0)
        del bucket[oldest]


def _ai_rate_check(request: Request) -> JSONResponse | None:
    ip = _client_ip(request)
    now = time.monotonic()
    hits = [t for t in _AI_RATE.get(ip, []) if now - t < _AI_RATE_WINDOW]
    if len(hits) >= _AI_RATE_MAX:
        return JSONResponse({"error": "Too many AI requests from this address - please wait a few minutes."}, status_code=429)
    hits.append(now)
    if ip not in _AI_RATE:
        _rate_prune(_AI_RATE, now, _AI_RATE_WINDOW)
    _AI_RATE[ip] = hits
    return None


def _now_iso() -> str:
    """UTC generation timestamp (to the second) attached to every AI output;
    the browser renders it as HH:MM:SS in the viewer's local time."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _verify_ai_text(text: str, facts: dict) -> str | None:
    """Shared check for the Trends/Share explanations: every figure must be
    in the facts and no advice/prediction language. Returns a reason string
    when the draft is rejected, None when it may be shown."""
    ungrounded = _summary_ungrounded(text, facts, strict_pct=False)
    if ungrounded:
        return "Gemini's draft quoted figures not in the data (" + ", ".join(ungrounded[:4]) + ")"
    if _SUMMARY_ADVICE_RE.search(text):
        return "Gemini's draft used advice or prediction language"
    return None


def _scout_limit(raw) -> int:
    """v5: effective Scout feed size for ?limit=. Valid sizes are the blocks
    50/100/150/200. Missing, empty, non-numeric, decimal, zero or negative
    values fall back to 50; a value between blocks rounds UP to the next
    block; anything above 200 clamps to 200."""
    text = str(raw).strip() if raw is not None else ""
    if not re.fullmatch(r"[0-9]+", text):
        return FEED_TARGET_POOLS
    if len(text) > 6:
        return FEED_MAX_POOLS
    n = int(text)
    if n <= 0:
        return FEED_TARGET_POOLS
    if n >= FEED_MAX_POOLS:
        return FEED_MAX_POOLS
    return -(-n // FEED_BLOCK_SIZE) * FEED_BLOCK_SIZE


def _scout_order(feed: list[dict]) -> list[dict]:
    """v5: score-sort each block of 50 separately, in feed (merge) order.
    For the default 50-pool feed this is exactly the old whole-list sort;
    for a grown feed the first 50 rows stay identical to the limit=50
    response, so pools the user already saw never reshuffle when the feed
    grows - new blocks are appended after them."""
    ordered: list[dict] = []
    for start in range(0, len(feed), FEED_BLOCK_SIZE):
        block = [dict(p) for p in feed[start:start + FEED_BLOCK_SIZE]]
        block.sort(key=lambda p: p["score"], reverse=True)
        ordered.extend(block)
    return ordered


@app.get("/api/scout")
async def api_scout(limit: str = "") -> JSONResponse:
    # v3: the feed is 50 pools (several CoinGecko pages), so it is shared
    # with the Summary tab through one short-lived cache instead of being
    # re-fetched on every page load.
    # v5: ?limit= grows the Scout feed in blocks of 50 up to 200 pools.
    effective = _scout_limit(limit)
    feed, mode, exhausted = await _scout_feed(effective)
    return JSONResponse({
        "mode": mode,
        "pools": _scout_order(feed),
        "feed_target": effective,
        "exhausted": bool(exhausted),
    })


@app.get("/api/diligence/{token_address}")
async def api_diligence(token_address: str) -> JSONResponse:
    if not _addr_ok(token_address):  # FIX-5
        return _bad_addr()
    try:
        memo = await fetch_token_diligence_live(token_address)
        extras = memo.pop("extras", None)
        return JSONResponse({"mode": "live", "token_address": token_address, "memo": memo, "extras": extras})
    except CoinGeckoError as exc:
        upstream = _cg_upstream_error(exc)
        if upstream is not None:
            return upstream
        sample_memo = get_sample_token(token_address)
        if sample_memo is not None:
            memo_with_pools = dict(sample_memo)
            memo_with_pools["pools"] = get_sample_pools_for_token(token_address)
            return JSONResponse(
                {"mode": "sample", "token_address": token_address, "memo": memo_with_pools, "extras": None}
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


@app.get("/api/token/{token_address}")
async def api_token(token_address: str):
    """Build a Scout-style, scored pool entry for any token address, so the
    homepage can import coins that are not in the 50-pool Scout feed."""
    if not _addr_ok(token_address):  # FIX-5
        return _bad_addr()
    try:
        memo = await fetch_token_diligence_live(token_address)
        mode = "live"
        memo.pop("extras", None)
    except CoinGeckoError as exc:
        upstream = _cg_upstream_error(exc)
        if upstream is not None:
            return upstream
        sample_memo = get_sample_token(token_address)
        if sample_memo is None:
            return JSONResponse(
                {"error": "Token not found on CoinGecko and not a built-in sample token."},
                status_code=404,
            )
        memo = dict(sample_memo)
        memo["pools"] = get_sample_pools_for_token(token_address)
        mode = "sample"
    pools = memo.get("pools") or []
    if not pools:
        return JSONResponse({"error": "No pools found for this token."}, status_code=404)

    def val(field):
        item = memo.get(field)
        return item.get("value") if isinstance(item, dict) else item

    top = max(pools, key=lambda p: p.get("liquidity_usd") or 0)
    entry = {
        "address": top.get("address"),
        "name": top.get("name") or ((val("symbol") or "Token") + " / SOL"),
        "token_address": token_address,
        "token_name": val("name"),
        "token_symbol": val("symbol"),
        "liquidity_usd": top.get("liquidity_usd"),
        "volume_24h_usd": top.get("volume_24h_usd"),
        "age_hours": top.get("age_hours"),
        "price_usd": top.get("price_usd") if top.get("price_usd") is not None else val("price_usd"),
        "price_change_24h_pct": top.get("price_change_24h_pct"),
        "price_change_1h_pct": top.get("price_change_1h_pct"),
        "price_change_6h_pct": top.get("price_change_6h_pct"),
        "market_cap_usd": top.get("market_cap_usd") if top.get("market_cap_usd") is not None else val("market_cap_usd"),
        "fdv_usd": top.get("fdv_usd") if top.get("fdv_usd") is not None else val("fdv_usd"),
        "txns_24h": top.get("txns_24h") or {},
        "source": top.get("source") or "CoinGecko (imported)",
        "imported": True,
    }
    scored = score_pool(entry)
    for key in ("score", "verdict", "reasons", "breakdown", "reason_categories"):
        entry[key] = scored[key]
    return {"mode": mode, "pool": entry}


@app.get("/api/solana/{token_address}")
async def api_solana(token_address: str):
    if not _addr_ok(token_address):  # FIX-5
        return _bad_addr()
    try:
        info = await fetch_mint_info_rpc(token_address)
        return JSONResponse({"mode": "live", "token_address": token_address, "mint": info})
    except SolanaRPCError as exc:
        msg = str(exc)
        if "account not found" in msg:
            code = 404
        elif "not an SPL token mint" in msg or "too short" in msg:
            code = 400
        else:
            code = 502
        return JSONResponse({"error": msg}, status_code=code)


def _rules_share_explain(facts: dict) -> str:
    coins = facts.get("coins", [])
    metric_label = "liquidity share" if facts.get("metric") == "share" else "price"
    if not coins:
        return "Comparison: No coins were selected.\nWatch-outs: Select at least one coin to compare."
    lead = max(coins, key=lambda c: c.get("multiple") or 0)
    base = min(coins, key=lambda c: c.get("multiple") or 0)
    lines = [
        f"Comparison: By {metric_label}, {lead['name']} is the largest of the selected coins at "
        f"{(lead.get('multiple') or 0):.2f}x the smallest ({base['name']}, counted as 100%). "
        f"The selected coins average a {(facts.get('average_multiple') or 0):.2f}x multiple."
    ]
    thin = [c["name"] for c in coins if (c.get("liquidity_usd") or 0) < 50000]
    if thin:
        lines.append("Watch-outs: " + ", ".join(thin) + " currently show under $50,000 of liquidity, so their share and price can move sharply on small trades.")
    else:
        lines.append("Watch-outs: Shares are computed from current liquidity among the selected coins only; they are not whole-market figures, and past movement does not predict future movement.")
    return "\n".join(lines)


async def _gemini_share_explain(facts: dict) -> tuple:
    prompt = (
        "You are the explanation step of TailLens's Market Share & Compare page. Using ONLY the JSON facts below, "
        "write exactly two short paragraphs. Start the first with 'Comparison:' and compare the selected coins by the "
        "given metric (each coin's multiple is relative to the smallest selected coin, counted as 100%; share_pct is "
        "its share of the selected coins' total liquidity). Start the second with 'Watch-outs:' and note the main "
        "cautions the facts support. Use only numbers present in the facts; never invent figures. No investment "
        "advice, no buy/sell language, no price predictions.\n\nFACTS:\n"
        + json.dumps(facts)
    )
    return await _gemini_generate(prompt)


def _finite_number(val, field: str) -> float | None:
    """Validate that an optional numeric field is a finite int/float (not bool)."""
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise ValueError(f"{field} must be a finite number")
    return float(val)


@app.post("/api/share/explain")
async def api_share_explain(payload: dict, request: Request):
    limited = _ai_rate_check(request)
    if limited is not None:
        return limited
    if not isinstance(payload, dict):
        return JSONResponse({"error": "Invalid request payload"}, status_code=400)
    coins_in = payload.get("coins")
    if coins_in is None:
        coins_in = []
    if not isinstance(coins_in, list):
        return JSONResponse({"error": "coins must be a list"}, status_code=400)
    metric = payload.get("metric") or "share"
    if metric not in ("share", "price"):
        return JSONResponse({"error": "metric must be share or price"}, status_code=400)
    coins = []
    for c in coins_in[:8]:
        if not isinstance(c, dict):
            return JSONResponse({"error": "each coin must be an object"}, status_code=400)
        name = c.get("name")
        if not isinstance(name, str) or not name.strip():
            return JSONResponse({"error": "each coin must have a non-empty string name"}, status_code=400)
        try:
            coins.append({
                "name": name.strip(),
                "liquidity_usd": _finite_number(c.get("liquidity_usd"), "liquidity_usd"),
                "price_usd": _finite_number(c.get("price_usd"), "price_usd"),
                "share_pct": _finite_number(c.get("share_pct"), "share_pct"),
                "multiple": _finite_number(c.get("multiple"), "multiple"),
            })
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
    if not coins:
        return JSONResponse({"error": "Select at least one coin"}, status_code=400)
    multiples = [c["multiple"] for c in coins if c.get("multiple") is not None]
    facts = {
        "metric": metric,
        "coins": coins,
        "average_multiple": round(sum(multiples) / len(multiples), 4) if multiples else None,
        "thin_liquidity_line_usd": 50000,
        "baseline_pct": 100,
    }
    text, model = await _gemini_share_explain(facts)
    note = _verify_ai_text(text, facts) if text else (f"Gemini unavailable ({model})" if model else None)
    if text and note is None:
        return {"source": "gemini", "model": model, "text": text, "facts": facts, "generated_at": _now_iso()}
    return {"source": "rules", "model": None, "note": note, "text": _rules_share_explain(facts), "facts": facts, "generated_at": _now_iso()}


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
    pool_addresses = [a for a in (x.strip() for x in addresses.split(",")) if a and _addr_ok(a)]  # FIX-5
    if not pool_addresses:
        return JSONResponse({"error": "No valid pool addresses supplied."}, status_code=400)
    # Defensive cap mirroring the UI's own 8-pool limit on the checkbox list.
    pool_addresses = pool_addresses[:8]
    params = RANGE_PARAMS[range]

    async def build_series(address: str) -> dict:
        error = None
        try:
            candles = await fetch_pool_ohlcv_live(
                address, params["timeframe"], params["aggregate"], params["limit"]
            )
            mode = "live"
        except CoinGeckoError as exc:
            sample_candles = get_sample_ohlcv(address, range)
            if sample_candles:
                candles = sample_candles
                mode = "sample"
            else:
                candles = []
                mode = "unavailable"
                error = str(exc)
        series = _series_from_candles(address, metric, mode, candles)
        if error is not None:
            series["error"] = error
        return series

    results = await asyncio.gather(*(build_series(address) for address in pool_addresses))
    return JSONResponse({"metric": metric, "range": range, "series": results})


def scout_mode() -> str:
    return "live" if os.environ.get("COINGECKO_API_KEY") else "sample"


def _rules_trends_explain(facts: dict) -> str:
    pools = facts.get("pools", [])
    lines = []
    ranked = [p for p in pools if p.get("pct_change") is not None]
    if ranked:
        lead = max(ranked, key=lambda p: p["pct_change"])
        trail = min(ranked, key=lambda p: p["pct_change"])
        lines.append(
            f"Comparison: Over the selected {facts['range']} window ({facts['metric']}), {lead['pool']} moved "
            f"{lead['pct_change']:+.1f}% while {trail['pool']} moved {trail['pct_change']:+.1f}%. "
            "Figures are computed from CoinGecko OHLCV candles; this is a description of past movement, not a forecast."
        )
        surging = [p for p in pools if (p.get("volume_shift_pct") or 0) > 50]
        if surging:
            lines.append("Volume picked up in the later half of the window for " + ", ".join(p["pool"] for p in surging) + ".")
    else:
        lines.append("Comparison: Not enough candle history was available to compare these pools over the selected window.")
    thin = [p for p in pools if (p.get("liquidity_usd") or 0) < 50000]
    if thin:
        lines.append(
            "Watch-outs: " + ", ".join(p["pool"] for p in thin)
            + " currently show under $50,000 of liquidity, so their price moves can be exaggerated by small trades. "
            "Liquidity shown is the current figure; CoinGecko provides no historical reserve series."
        )
    else:
        lines.append("Watch-outs: Past movement does not predict future movement, and new pools can move sharply on thin order flow.")
    return "\n".join(lines)


async def _gemini_trends_explain(facts: dict) -> tuple:
    prompt = (
        "You are the explanation step of TailLens's Trends comparison. Using ONLY the JSON facts below, "
        "write exactly two short paragraphs. Start the first with 'Comparison:' and compare the selected pools' "
        "movement over the window (percentage change, volatility as price range %, and whether volume rose or fell "
        "between the first and second halves). Start the second with 'Watch-outs:' and note the main cautions the "
        "facts support (thin liquidity, extreme moves, missing history). Use only numbers present in the facts; "
        "never invent figures. No investment advice, no buy/sell language, no price predictions.\n\nFACTS:\n"
        + json.dumps(facts)
    )
    return await _gemini_generate(prompt)


@app.post("/api/trends/explain")
async def api_trends_explain(payload: dict, request: Request):
    limited = _ai_rate_check(request)
    if limited is not None:
        return limited
    addresses = [a for a in (payload.get("addresses") or []) if _addr_ok(a)][:8]  # FIX-5
    metric = payload.get("metric") or "price"
    rng = payload.get("range") or "24H"
    if metric not in ("price", "volume"):
        return JSONResponse({"error": "metric must be price or volume"}, status_code=400)
    if rng not in RANGE_PARAMS:
        return JSONResponse({"error": "range must be one of 1H, 24H, 7D, 30D"}, status_code=400)
    if not addresses:
        return JSONResponse({"error": "Select at least one pool"}, status_code=400)
    try:
        # v3: reuse the shared 60s feed cache and use the feed's actual mode
        # instead of inferring it from the environment alone.
        pools_all, mode = await asyncio.wait_for(_summary_feed(), timeout=12)
    except Exception:
        pools_all, mode = [], scout_mode()
    by_addr = {p.get("address"): p for p in pools_all}
    params = RANGE_PARAMS[rng]

    async def _candles(addr: str) -> list[dict]:
        try:
            if mode == "live":
                return await fetch_pool_ohlcv_live(addr, params["timeframe"], params["aggregate"], params["limit"])
            return get_sample_ohlcv(addr, rng)
        except Exception:
            return []

    # FIX-4: all pools in parallel under one bound, instead of one after another
    try:
        all_candles = await asyncio.wait_for(asyncio.gather(*(_candles(a) for a in addresses)), timeout=15)
    except asyncio.TimeoutError:
        all_candles = [[] for _ in addresses]
    facts_pools = []
    for addr, candles in zip(addresses, all_candles):
        series = _series_from_candles(addr, metric, mode, candles)
        values = [pt.get("value") for pt in series.get("points", []) if pt.get("value") is not None]
        pct_change = None
        vol_pct = None
        volume_shift = None
        if len(values) >= 2 and values[0]:
            pct_change = (values[-1] - values[0]) / values[0] * 100.0
            mean_v = sum(values) / len(values)
            if mean_v:
                vol_pct = (max(values) - min(values)) / mean_v * 100.0
        vols = [c.get("v") or 0 for c in candles]
        if len(vols) >= 4:
            half = len(vols) // 2
            first = sum(vols[:half]) / max(half, 1)
            second = sum(vols[half:]) / max(len(vols) - half, 1)
            if first:
                volume_shift = (second - first) / first * 100.0
        pool_meta = by_addr.get(addr) or {}
        facts_pools.append({
            "pool": pool_meta.get("name") or (addr[:6] + "..." + addr[-4:]),
            "pct_change": None if pct_change is None else round(pct_change, 2),
            "price_range_pct": None if vol_pct is None else round(vol_pct, 2),
            "volume_shift_pct": None if volume_shift is None else round(volume_shift, 2),
            "liquidity_usd": pool_meta.get("liquidity_usd"),
            "insufficient_history": len(values) < 2,
        })
    facts = {"metric": metric, "range": rng, "mode": mode, "pools": facts_pools, "thin_liquidity_line_usd": 50000, "volume_pickup_line_pct": 50}
    try:
        with _gemini_budget(20):  # retries / fallback models stay inside the same 20s
            text, model = await asyncio.wait_for(_gemini_trends_explain(facts), timeout=20)  # FIX-4
    except asyncio.TimeoutError:
        text, model = None, "timed out inside the request deadline"
    note = _verify_ai_text(text, facts) if text else (f"Gemini unavailable ({model})" if model else None)
    if text and note is None:
        return {"source": "gemini", "model": model, "text": text, "facts": facts, "generated_at": _now_iso()}
    return {"source": "rules", "model": None, "note": note, "text": _rules_trends_explain(facts), "facts": facts, "generated_at": _now_iso()}


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return INDEX_HTML


# ---------------------------------------------------------------------------
# Research agent: orchestrates CoinGecko tools, the risk engine, holder
# checks and an LLM (Google Gemini) explanation layer. The LLM only ever
# sees computed facts and is instructed never to invent numbers; when no
# Gemini key is configured (or the call fails) a rule-based summary is
# returned instead and labelled as such.
# ---------------------------------------------------------------------------

_AGENT_INTERPRETATIONS = {
    "liquidity": "Thin liquidity means prices can move sharply on small trades, and exiting a position may be costly.",
    "age": "Very new pools have little track record; early trading is often dominated by launch speculation.",
    "volume": "Unusual volume relative to liquidity can reflect genuine interest or artificial activity - the ratio alone cannot distinguish the two.",
    "activity": "One-sided buy/sell flow can reflect one-directional demand; it is not, on its own, evidence of manipulation.",
    "data": "Missing market data limits what can be checked; unknown is not the same as safe.",
}


def _memo_value(memo: dict, key: str):
    field = memo.get(key) or {}
    return field.get("value") if isinstance(field, dict) else None


def _overview_top10(extras) -> float | None:
    """FIX-1: the token overview's top-10 holder share, or None when the
    distribution is missing or has no usable top_10 figure."""
    dist = (extras or {}).get("holders_distribution")
    raw = dist.get("top_10") if isinstance(dist, dict) else None
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# P3 - holder concentration methodology. The raw top-10 share is shown as it
# is; LP / pool wallets are identified ONLY deterministically (a top-holder
# address that equals one of this token's known pool addresses from the
# token_pools data, or a wallet CoinGecko itself labels as a pool / LP /
# staking wallet). Nothing is guessed: when nothing is identified, no
# "adjusted" figure is produced and the methodology note says why.
# ---------------------------------------------------------------------------
_HOLDER_STAKE_LABEL_RE = re.compile(r"\b(stak(?:e|ed|ing)|staking)\b", re.I)
_HOLDER_LP_LABEL_RE = re.compile(r"\b(liquidity pool|lp|amm|pool|pools)\b", re.I)


def _holder_pct(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def _holder_breakdown(holders_result, pools=None, overview_share=None) -> dict | None:
    """PURE: methodology breakdown of the top-10 holder share.

    ``holders_result`` is fetch_top_holders_live's output (or None);
    ``pools`` the token's pools (token_pools data); ``overview_share`` the
    token-info top-10 distribution used when there is no per-wallet list.
    Returns None when no top-10 figure exists at all."""
    hr = holders_result if isinstance(holders_result, dict) else {}
    raw = _holder_pct(hr.get("top10_share_pct"))
    if raw is None:
        try:  # the token-info distribution arrives as a string ("32.9547")
            ov = _holder_pct(float(overview_share)) if overview_share is not None and not isinstance(overview_share, bool) else None
        except (TypeError, ValueError):
            ov = None
        if ov is None:
            return None
        return {
            "raw_top10_pct": round(ov, 2),
            "raw_source": "CoinGecko token info holder distribution",
            "source": None,
            "holders_listed": 0,
            "pools_compared": 0,
            "lp_share_pct": None, "lp_wallets": [],
            "staked_share_pct": None, "staked_wallets": [],
            "unclassified_pct": None,
            "excl_lp_pct": None,
            "adjusted_available": False,
            "basis": "raw",
            "methodology": (
                f"The top-10 figure ({round(ov, 2)}%) comes from the CoinGecko token-info holder distribution, which has no "
                "per-wallet list, so LP / pool or staking wallets cannot be identified. The top-10 figure includes any LP/staking "
                "wallets; adjusted concentration cannot be established from the available data."
            ),
        }
    items = [h for h in (hr.get("holders") or []) if isinstance(h, dict)][:10]
    pool_addrs = {
        str(p.get("address")) for p in (pools or [])
        if isinstance(p, dict) and isinstance(p.get("address"), str) and p.get("address") not in ("", "n/a")
    }
    lp_wallets: list[dict] = []
    staked_wallets: list[dict] = []
    lp_sum = st_sum = 0.0
    for h in items:
        pct = _holder_pct(h.get("percentage"))
        if pct is None:
            continue
        addr = h.get("address")
        label = h.get("label").strip() if isinstance(h.get("label"), str) else ""
        if isinstance(addr, str) and addr in pool_addrs:
            lp_wallets.append({"address": addr, "percentage": round(pct, 2), "method": "pool-address match"})
            lp_sum += pct
        elif label and _HOLDER_STAKE_LABEL_RE.search(label):
            staked_wallets.append({"address": addr, "percentage": round(pct, 2), "method": "CoinGecko-labelled", "label": label[:60]})
            st_sum += pct
        elif label and _HOLDER_LP_LABEL_RE.search(label):
            lp_wallets.append({"address": addr, "percentage": round(pct, 2), "method": "CoinGecko-labelled", "label": label[:60]})
            lp_sum += pct
    identified = bool(lp_wallets or staked_wallets)
    lp = round(lp_sum, 2) if lp_wallets else None
    st = round(st_sum, 2) if staked_wallets else None
    unclassified = round(max(raw - lp_sum - st_sum, 0.0), 2) if identified else None
    excl_lp = round(max(raw - lp_sum, 0.0), 2) if lp_wallets else None
    raw_r = round(raw, 2)
    if identified:
        methods = sorted({w["method"] for w in lp_wallets + staked_wallets})
        parts = [f"Raw top-10 holder share: {raw_r}% (CoinGecko top holders; includes every wallet type)."]
        if lp_wallets:
            parts.append(f"Identified LP / pool wallets in the top 10: {len(lp_wallets)} wallet(s), {lp}% of supply.")
        else:
            parts.append("Identified LP / pool wallets in the top 10: none.")
        parts.append(f"Known staked share: {st}% (CoinGecko-labelled)." if staked_wallets else "Known staked share: not identified in the data.")
        parts.append(f"Unclassified remainder: {unclassified}% - may still include exchange or unidentified LP/staking wallets.")
        parts.append("Identification method: " + " and ".join(methods) + " only (an exact match against this token's known pool "
                     "addresses from token_pools, or CoinGecko's own wallet label); wallet types are never guessed.")
        methodology = " ".join(parts)
    else:
        why = []
        if not items:
            why.append("no per-wallet holder list was returned")
        elif not pool_addrs:
            why.append("no pool addresses are known for this token to compare against")
        else:
            why.append(f"none of the {len(items)} listed top holders matched one of this token's {len(pool_addrs)} known pool address(es)")
        if items:
            why.append("CoinGecko labelled none of them as a pool, LP or staking wallet")
        methodology = (
            f"The top-10 figure ({raw_r}%) includes any LP/staking wallets; adjusted concentration cannot be established "
            "from the available data (" + "; ".join(why) + ")."
        )
    return {
        "raw_top10_pct": raw_r,
        "raw_source": "CoinGecko top holders",
        "source": hr.get("source"),
        "holders_listed": len(items),
        "pools_compared": len(pool_addrs),
        "lp_share_pct": lp,
        "lp_wallets": lp_wallets,
        "staked_share_pct": st,
        "staked_wallets": staked_wallets,
        "unclassified_pct": unclassified,
        "excl_lp_pct": excl_lp,
        "adjusted_available": identified,
        "basis": "identified-LP-excluded" if lp_wallets else "raw",
        "methodology": methodology,
    }


def _holder_facts(hb: dict | None) -> dict | None:
    """The breakdown without wallet addresses or source paths, for AI facts
    (keeps the grounding number pool to the figures themselves)."""
    if not hb:
        return None
    return {
        "raw_top10_pct": hb["raw_top10_pct"],
        "raw_source": hb["raw_source"],
        "lp_share_pct": hb["lp_share_pct"],
        "lp_wallets_identified": len(hb["lp_wallets"]),
        "staked_share_pct": hb["staked_share_pct"],
        "unclassified_pct": hb["unclassified_pct"],
        "excl_lp_pct": hb["excl_lp_pct"],
        "adjusted_available": hb["adjusted_available"],
        "identification_methods": sorted({w["method"] for w in hb["lp_wallets"] + hb["staked_wallets"]}),
        "methodology": hb["methodology"],
    }


def _build_signals(scored, memo, extras, holders_result, rpc_info=None):
    risk: list[str] = []
    positive: list[str] = []
    unknowns: list[str] = []
    if scored:
        bd = scored.get("breakdown") or {}
        cats = scored.get("reason_categories") or []
        for reason, cat in zip(scored.get("reasons") or [], cats):
            if cat != "all" and (bd.get(cat) or 0) < 0:
                risk.append(reason)
        liq = scored.get("liquidity_usd")
        age = scored.get("age_hours")
        vol = scored.get("volume_24h_usd")
        txns = scored.get("txns_24h") or {}
        buys, sells = txns.get("buys"), txns.get("sells")
        if liq is not None and liq >= 50000:
            positive.append(f"Main pool liquidity ${liq:,.0f} - above the $50,000 low-liquidity threshold")
        if age is not None and age >= 24:
            positive.append(f"Pool has been trading for {age / 24:.1f} days")
        if buys and sells:
            positive.append(f"Two-sided trading in 24h ({buys} buys / {sells} sells)")
        if vol is not None and liq:
            ratio = vol / liq
            if 0.05 <= ratio <= 20:
                positive.append(f"Volume/liquidity ratio {ratio:.2f}x - inside the normal band")
        if liq is None:
            unknowns.append("Main pool liquidity (reserve) - not reported by CoinGecko")
        if age is None:
            unknowns.append("Pool age - unknown")
        if buys is None or sells is None:
            unknowns.append("24h buys and sells counts - unavailable")  # FIX-6: "buy/" trips the advice filter
        if scored.get("price_usd") is None:
            unknowns.append("Price - not reported")
    gt = _memo_value(memo, "gt_score")
    if isinstance(gt, (int, float)) and gt >= 70:
        positive.append(f"GeckoTerminal score {gt}")
    share = holders_result.get("top10_share_pct") if holders_result else None
    share_src = "CoinGecko top holders"
    hb = None
    if share is None:
        share = _overview_top10(extras)
        share_src = "CoinGecko token info holder distribution"
    else:
        hb = _holder_breakdown(holders_result, (memo or {}).get("pools") if isinstance(memo, dict) else None)
    if share is not None:
        # P3: every holder-concentration line says which figure it is based on.
        # Only a deterministically identified LP/pool share is ever excluded.
        if hb and hb.get("excl_lp_pct") is not None:
            value = hb["excl_lp_pct"]
            basis = f"top-10 share excluding identified LP/pool wallets ({hb['lp_share_pct']}%); raw top-10 figure {share}%"
            hedge = "the remaining top wallets may still include exchange or unidentified LP/staking wallets"
        else:
            value = share
            basis = "raw top-10 figure"
            hedge = "top wallets may include LP or exchange wallets"
        if value >= 50:
            risk.append(f"Top 10 holders control {value}% of supply ({basis}) - concentrated; {hedge} ({share_src})")
        elif value >= 25:
            unknowns.append(f"Top 10 holders hold {value}% of supply ({basis}) - concentration observed; context required ({hedge}) ({share_src})")
        else:
            positive.append(f"Top 10 holders hold {value}% of supply ({basis}) - lower concentration observed ({share_src})")
    else:
        unknowns.append("Holder concentration - not available from CoinGecko for this token")
    mint_auth = extras.get("mint_authority")
    freeze_auth = extras.get("freeze_authority")
    if rpc_info is not None:
        if rpc_info.get("mint_authority") is None:
            positive.append("Mint authority: none (verified directly on Solana RPC - supply cannot be inflated by minting)")
        else:
            risk.append("Mint authority is still held (verified directly on Solana RPC) - new supply can be minted")
        if rpc_info.get("freeze_authority") is None:
            positive.append("Freeze authority: none (verified directly on Solana RPC)")
        else:
            risk.append("Freeze authority is still held (verified directly on Solana RPC) - holder balances can be frozen")
    elif mint_auth == "no":
        positive.append("Mint authority: none (CoinGecko reports 'no' - supply cannot be inflated by minting)")
    elif mint_auth:
        risk.append("Mint authority is still held - new supply can be minted")
    if rpc_info is None and freeze_auth == "no":
        positive.append("Freeze authority: none (CoinGecko reports 'no')")
    elif rpc_info is None and freeze_auth:
        risk.append("Freeze authority is still held - holder balances can be frozen")
    if rpc_info is None and not mint_auth and not freeze_auth:
        unknowns.append("Mint / freeze authority - not reported in token info")
    _txns = (scored.get("txns_24h") or {}) if scored else {}
    _buy_sell_present = (
        True
        if (_txns.get("buys") is not None and _txns.get("sells") is not None)
        else None
    )
    present = 0
    missing: list[str] = []
    if scored:
        checks = [
            ("liquidity", scored.get("liquidity_usd")),
            ("pool age", scored.get("age_hours")),
            ("24h volume", scored.get("volume_24h_usd")),
            ("price", scored.get("price_usd")),
            ("buy/sell counts", _buy_sell_present),
        ]
        for name, value in checks:
            if value is not None:
                present += 1
            else:
                missing.append(name)
    level = "High" if present == 5 else ("Medium" if present >= 3 else "Low")
    return (
        {"risk": risk, "positive": positive, "unknowns": unknowns},
        {"level": level, "present": present, "total": 5, "missing": missing},
    )


def _rules_explain(facts: dict) -> str:
    name = facts.get("name") or "This token"
    symbol = facts.get("symbol") or ""
    def _fmt_money(v):
        return f"${v:,.0f}" if isinstance(v, (int, float)) else "n/a"

    def _fmt_price(v):
        if not isinstance(v, (int, float)):
            return "n/a"
        if v != 0 and abs(v) < 0.01:
            return "$" + f"{v:.10f}".rstrip("0")
        return f"${v:,.6g}"

    chg = facts.get("price_change_24h_pct")
    chg_str = f"{chg}%" if isinstance(chg, (int, float)) else "not available"
    obs = (
        f"{name} ({symbol}) scores {facts.get('score')} ({facts.get('verdict')}) on its main pool "
        f"{facts.get('pool_name')}; price {_fmt_price(facts.get('price_usd'))}, {facts.get('liquidity_label') or 'liquidity'} {_fmt_money(facts.get('liquidity_usd'))}, "
        f"24h volume {_fmt_money(facts.get('volume_24h_usd'))}, 24h price change {chg_str}."
    )
    bd = facts.get("breakdown") or {}
    top_key = min(bd, key=lambda k: bd.get(k) or 0) if bd else None
    if top_key and (bd.get(top_key) or 0) < 0:
        interp = _AGENT_INTERPRETATIONS.get(top_key, "The strongest signal comes from the " + top_key + " factor.")
    else:
        interp = "No strong risk signals appear in the available market data for this pool."
    risks = "; ".join(facts.get("risk_signals") or []) or "No risk signals triggered under the current rules."
    limits = (
        "Single-point-in-time snapshot of public market data. Unknowns that could not be verified: "
        + ("; ".join(facts.get("unknowns") or []) or "none")
        + ". TailLens does not audit contract code. This is research information, not investment advice."
    )
    return f"Observation: {obs}\nInterpretation: {interp}\nRisks: {risks}\nLimits: {limits}"


def _thinking_config(model: str) -> dict:
    """Gemini 3-series models ignore thinkingBudget and take a
    thinkingLevel instead; 2.x models take the budget. Sending the
    wrong one leaves Gemini 3 at its default (high) thinking level,
    which makes every call - and every function-calling round - slow."""
    if model.startswith("gemini-3") or model == "gemini-flash-latest":
        return {"thinkingLevel": "low"}
    if model.startswith("gemini-2.0"):
        # 2.0 models have no thinking mode; sending thinkingConfig risks
        # an HTTP 400, which now fails fast and would cut off the
        # remaining fallback models.
        return {}
    return {"thinkingBudget": 512}


async def _gemini_explain(facts: dict) -> tuple[str | None, str | None]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None, "GEMINI_API_KEY not set"
    import json as _json

    prompt = (
        "You are TailLens's research agent. Using ONLY the facts in the JSON below, write a short "
        "research summary with exactly four short paragraphs headed 'Observation:', 'Interpretation:', "
        "'Risks:' and 'Limits:'. Never invent numbers or facts that are not in the JSON. If something "
        "is listed under unknowns, state that it could not be verified. Do not give investment advice. "
        "The positive_signals, risk_signals and unknowns lists are Python's classifications: repeat them faithfully - never present a positive signal as a risk or invent a new risk category; if you add an observation of your own, make clear it is your interpretation. "
        "When you mention holder concentration, say which figure it is based on (the raw top-10 figure, or the top-10 share excluding identified LP/pool wallets) and never present an adjusted figure that is not in holder_concentration.\n\nFacts: "
        + _json.dumps(facts, default=str)
    )
    return await _gemini_generate(prompt)


# ---------------------------------------------------------------------------
# Gemini resilience (2026-12-10). Every Gemini call - Research Agent planning
# rounds and explanation, Summary (incl. its Drivers paragraph), Trends, Share,
# Sentinel briefing and Sentinel investigation - goes through _gemini_call():
#   * transient failures (HTTP 429/500/502/503/504, network timeouts and
#     connection errors) get ONE retry of the same model after a short
#     jittered backoff, then fall through to the next model in the list;
#   * HTTP 404 (model not offered to this key) and empty/unparseable replies
#     move to the next model without a retry, as before;
#   * HTTP 400/401/403 and any other 4xx fail fast: no retry, no cycling;
#   * every attempt, backoff and fallback stays inside the caller's deadline
#     (_gemini_budget), so resilience never turns into a platform timeout.
# Resilience is for transport/availability only: grounding and wording
# checks run at the call sites on whatever draft comes back, and a rejected
# draft is never re-requested from another model.
_GEMINI_MODELS = ("gemini-3-flash-preview", "gemini-3-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-flash-latest")
_GEMINI_TRANSIENT_STATUS = frozenset({429, 500, 502, 503, 504})
_GEMINI_NEXT_MODEL_STATUS = frozenset({404})  # model not available to this account/key
_GEMINI_CALL_CAP_S = 25.0        # per call, as before, when no tighter request budget is set
_GEMINI_ATTEMPT_TIMEOUT_S = 20.0  # per HTTP attempt, as before (shortened to the time left)
_GEMINI_BACKOFF_S = (1.0, 2.0)    # jittered pause before the one same-model retry
_GEMINI_MIN_ATTEMPT_S = 4.0       # a retry / fallback attempt needs at least this long left
_GEMINI_MIN_FIRST_S = 0.5         # the first attempt runs whenever the caller let it start
_GEMINI_DEADLINE_MARGIN_S = 0.25  # finish (with a recorded error) just before the caller's wait_for fires

# Request-scoped budget: {"deadline": monotonic, "prefer": model|None, "prefer_note": str|None}
_GEMINI_SCOPE: contextvars.ContextVar = contextvars.ContextVar("taillens_gemini_scope", default=None)


@contextlib.contextmanager
def _gemini_budget(seconds: float):
    """Bound every Gemini call made inside this block (including inside an
    asyncio.wait_for task started here - tasks copy the context) to the
    caller's own time budget. Inside one block, e.g. one function-calling
    conversation, a fallback model that answered is kept for later rounds."""
    token = _GEMINI_SCOPE.set({"deadline": time.monotonic() + max(0.0, float(seconds)), "prefer": None, "prefer_note": None})
    try:
        yield
    finally:
        _GEMINI_SCOPE.reset(token)


def _gemini_model_order(scope: dict | None) -> list:
    models = list(_GEMINI_MODELS)
    prefer = (scope or {}).get("prefer")
    if prefer in models:
        models.remove(prefer)
        models.insert(0, prefer)
    return models


def _gemini_classify_status(status: int) -> str:
    if status in _GEMINI_TRANSIENT_STATUS or status >= 500:
        return "transient"
    if status in _GEMINI_NEXT_MODEL_STATUS:
        return "next"
    return "fatal"  # 400 invalid request, 401/403 key or permission, other client errors


async def _gemini_attempt(client, model: str, build_body, extract, api_key: str, timeout: float) -> tuple:
    """One HTTP attempt. Returns (kind, result, short_reason, error) where kind
    is "ok", "transient", "next" or "fatal". Errors never echo the API key."""
    def _redact(msg: str) -> str:
        return msg.replace(api_key, "***")

    try:
        resp = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": api_key},
            json=build_body(model),
            timeout=timeout,
        )
    except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
        return "transient", None, type(exc).__name__, _redact("%s on %s: %s" % (type(exc).__name__, model, str(exc)[:120]))
    except Exception as exc:  # noqa: BLE001 - recorded, then the next model is tried as before
        return "next", None, type(exc).__name__, _redact("%s on %s: %s" % (type(exc).__name__, model, str(exc)[:120]))
    if resp.status_code != 200:
        err = _redact("HTTP %s on %s: %s" % (resp.status_code, model, resp.text[:200]))
        return _gemini_classify_status(resp.status_code), None, "HTTP %s" % resp.status_code, err
    try:
        result = extract(resp.json())
    except Exception as exc:  # noqa: BLE001 - e.g. a SAFETY candidate with no content
        return "next", None, type(exc).__name__, _redact("%s on %s: %s" % (type(exc).__name__, model, str(exc)[:120]))
    if not result:
        return "next", None, "empty response", f"empty response from {model}"
    return "ok", result, None, None


async def _gemini_call(build_body, extract) -> tuple:
    """The one shared Gemini transport path. ``build_body(model)`` returns the
    generateContent JSON; ``extract(data)`` returns the useful part of a 200
    reply or a falsy value. Returns (result, model_label, None) on success or
    (None, None, error) otherwise. model_label is the bare model id when the
    first attempt answered, and names the retry / fallback otherwise, e.g.
    "gemini-2.5-flash-lite (fallback after HTTP 503 on gemini-3-flash-preview)"."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None, None, "GEMINI_API_KEY not set"
    scope = _GEMINI_SCOPE.get()
    deadline = time.monotonic() + _GEMINI_CALL_CAP_S
    if scope and scope.get("deadline") is not None:
        deadline = min(deadline, scope["deadline"] - _GEMINI_DEADLINE_MARGIN_S)
    models = _gemini_model_order(scope)
    failed: list = []  # (model, short reason) per model given up on
    last_err = "no model attempted"
    skipped: list = []  # what the deadline cut short, appended to the final error
    first = True
    try:
        async with httpx.AsyncClient(timeout=_GEMINI_ATTEMPT_TIMEOUT_S) as client:
            for model in models:
                retry_reason = None
                out_of_time = False
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining < (_GEMINI_MIN_FIRST_S if first else _GEMINI_MIN_ATTEMPT_S):
                        out_of_time = True
                        if not first:
                            skipped.append("remaining models skipped")
                        break
                    first = False
                    kind, result, short, err = await _gemini_attempt(
                        client, model, build_body, extract, api_key, min(_GEMINI_ATTEMPT_TIMEOUT_S, remaining)
                    )
                    if kind == "ok":
                        return result, _gemini_label(model, retry_reason, failed, scope), None
                    last_err = err
                    if kind == "fatal":
                        return None, None, last_err  # fail fast: no retry, no model cycling
                    if kind == "transient" and retry_reason is None:
                        pause = random.uniform(*_GEMINI_BACKOFF_S)
                        if deadline - time.monotonic() - pause >= _GEMINI_MIN_ATTEMPT_S:
                            retry_reason = short
                            await asyncio.sleep(pause)
                            continue
                        if "retry skipped" not in skipped:
                            skipped.append("retry skipped")
                    failed.append((model, short))
                    break
                if out_of_time:
                    break
        if skipped and failed:
            last_err = f"{last_err} ({' and '.join(skipped)} to stay inside the request deadline)"
        return None, None, last_err
    except Exception as exc:  # noqa: BLE001
        return None, None, ("%s: %s" % (type(exc).__name__, str(exc)[:120])).replace(api_key, "***")


def _gemini_label(model: str, retry_reason: str | None, failed: list, scope: dict | None) -> str:
    """Name the model that actually answered and, when it was not the first
    attempt, why. A fallback model is kept for the rest of the scope."""
    notes = []
    if failed:
        notes.append("fallback after " + ", ".join(f"{why} on {m}" for m, why in failed))
    if retry_reason:
        notes.append(f"retry after {retry_reason}")
    if scope is not None:
        if failed:
            scope["prefer"], scope["prefer_note"] = model, notes[0]
        elif scope.get("prefer") == model and scope.get("prefer_note") and not notes:
            notes.append(scope["prefer_note"] + " earlier in this request")
    return f"{model} ({'; '.join(notes)})" if notes else model


def _gemini_extract_text(data: dict):
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts).strip()


def _gemini_extract_content(data: dict):
    content = data["candidates"][0]["content"]
    if not isinstance(content, dict) or not content.get("parts"):
        return None
    return content


async def _gemini_generate(prompt: str) -> tuple[str | None, str | None]:
    """Plain-text Gemini call via the shared resilient path. Returns
    (text, model_label) on success or (None, error) otherwise."""
    def _body(model: str) -> dict:
        return {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 3000, "thinkingConfig": _thinking_config(model)},
        }

    text, label, err = await _gemini_call(_body, _gemini_extract_text)
    return (text, label) if text else (None, err)


@app.post("/api/agent")
async def api_agent(payload: dict, request: Request) -> JSONResponse:
    limited = _ai_rate_check(request)
    if limited is not None:
        return limited
    address = str((payload or {}).get("token_address") or "").strip()
    cached = _AGENT_CACHE.get(address)
    if cached and time.monotonic() - cached[0] < _AGENT_CACHE_TTL:
        return JSONResponse(cached[1])
    try:
        resp = await _run_agent(payload)
        if resp.status_code == 200 and address:
            try:
                body = json.loads(bytes(resp.body))
                # FIX-12: a partial (deadline-hit) report is never cached
                if body.get("agent_mode") != "pipeline-partial":
                    _cache_set(_AGENT_CACHE, address, (time.monotonic(), body), _AGENT_CACHE_TTL)
            except Exception:
                pass
        return resp
    except Exception as exc:  # surface the failure honestly instead of a bare 500
        return JSONResponse({"error": f"Agent failed: {type(exc).__name__}: {exc}"}, status_code=500)


class _AgentNotFound(Exception):
    """The token is neither on CoinGecko nor in the built-in SAMPLE set."""


class _FCUnavailable(Exception):
    """The Gemini function-calling loop could not complete; the caller
    falls back to the deterministic pipeline."""


class _AgentUpstream(Exception):
    """FIX-2: CoinGecko failed (429 / 5xx / network) - never reported as 'not found'."""

    def __init__(self, exc):
        super().__init__(str(exc))
        self.exc = exc


def _agent_ctx(address: str) -> dict:
    return {
        "address": address,
        "mode": None,
        "memo": None,
        "extras": {},
        "pools": [],
        "top_pool": None,
        "scored": None,
        "holders": None,
        "rpc": None,
        "change_pct": None,
        "signals": None,
        "confidence": None,
        "steps": [],
    }


async def _tool_overview(ctx: dict):
    address = ctx["address"]
    try:
        memo_full = await fetch_token_diligence_live(address)
        ctx["mode"] = "live"
        step = {"tool": "get_token_overview", "status": "ok", "detail": "CoinGecko token info + data + pools, fetched in parallel"}
    except CoinGeckoError as exc:
        sample_memo = get_sample_token(address)
        if sample_memo is None:
            if getattr(exc, "status", None) == 404:
                raise _AgentNotFound(address)
            raise _AgentUpstream(exc)
        ctx["mode"] = "sample"
        memo_full = dict(sample_memo)
        memo_full["pools"] = get_sample_pools_for_token(address)
        step = {"tool": "get_token_overview", "status": "sample", "detail": "Live lookup unavailable - built-in SAMPLE data"}
    ctx["extras"] = memo_full.pop("extras", None) or {}
    ctx["memo"] = memo_full
    ctx["pools"] = memo_full.get("pools") or []
    ctx["top_pool"] = max(ctx["pools"], key=lambda p: p.get("liquidity_usd") or 0, default=None)
    tp = ctx["top_pool"] or {}
    result = {
        "mode": ctx["mode"],
        "name": _memo_value(memo_full, "name"),
        "symbol": _memo_value(memo_full, "symbol"),
        "price_usd": _memo_value(memo_full, "price_usd"),
        "market_cap_usd": _memo_value(memo_full, "market_cap_usd"),
        "liquidity_usd": _memo_value(memo_full, "liquidity_usd"),
        "volume_24h_usd": _memo_value(memo_full, "volume_24h_usd"),
        "gt_score": _memo_value(memo_full, "gt_score"),
        "holders_count": ctx["extras"].get("holders_count"),
        "holders_distribution_pct": ctx["extras"].get("holders_distribution"),
        "mint_authority_coingecko": ctx["extras"].get("mint_authority"),
        "freeze_authority_coingecko": ctx["extras"].get("freeze_authority"),
        "pools_found": len(ctx["pools"]),
        "top_pool": (
            {
                "name": tp.get("name"),
                "liquidity_usd": tp.get("liquidity_usd"),
                "age_hours": tp.get("age_hours"),
                "volume_24h_usd": tp.get("volume_24h_usd"),
            }
            if tp
            else None
        ),
    }
    return step, result


async def _tool_top_holders(ctx: dict):
    if ctx["mode"] is None:
        return (
            {"tool": "get_top_holders", "status": "unavailable", "detail": "Needs get_token_overview first"},
            {"available": False, "reason": "call get_token_overview first"},
        )
    if ctx["mode"] != "live":
        return (
            {"tool": "get_top_holders", "status": "unavailable", "detail": "Not queried in SAMPLE mode"},
            {"available": False, "reason": "sample mode"},
        )
    try:
        holders = await fetch_top_holders_live(ctx["address"])
        ctx["holders"] = holders
        return (
            {"tool": "get_top_holders", "status": "ok", "detail": "CoinGecko onchain API"},
            {"available": True, "top10_share_pct": holders.get("top10_share_pct"), "holders_returned": len(holders.get("holders") or []),
             # P3: raw vs identified-LP/pool share, with the methodology note
             "concentration": _holder_facts(_holder_breakdown(holders, ctx.get("pools")))},
        )
    except Exception as exc:
        # The endpoint is optional: when the token overview carries a usable
        # top-10 holder share, _build_signals uses it in place of the
        # top-holders list, so report that honestly as a fallback (a distinct
        # status). FIX-1: the failure is named, so a parsing bug is never
        # passed off as "not available on this plan".
        why = type(exc).__name__ + (f" HTTP {exc.status}" if getattr(exc, "status", None) else "")
        if _overview_top10(ctx.get("extras")) is not None:
            return (
                {"tool": "get_top_holders", "status": "fallback", "detail": f"Optional endpoint unavailable ({why}) — overview holder distribution used as fallback."},
                {"available": False, "reason": f"top-holders endpoint failed ({why}); the overview holder distribution (top-10 share) is used instead", "fallback": "overview holder distribution"},
            )
        return (
            {"tool": "get_top_holders", "status": "unavailable", "detail": f"Top-holders endpoint failed ({why})"},
            {"available": False, "reason": f"top-holders endpoint failed ({why}), and the overview has no top-10 holder distribution either"},
        )


async def _tool_mint_authorities(ctx: dict):
    if ctx["mode"] is None:
        return (
            {"tool": "get_mint_authorities", "status": "unavailable", "detail": "Needs get_token_overview first"},
            {"available": False, "reason": "call get_token_overview first"},
        )
    if ctx["mode"] != "live":
        return (
            {"tool": "get_mint_authorities", "status": "unavailable", "detail": "Not queried in SAMPLE mode"},
            {"available": False, "reason": "sample mode"},
        )
    try:
        info = await fetch_mint_info_rpc(ctx["address"])
        ctx["rpc"] = info
        return (
            {"tool": "get_mint_authorities", "status": "ok", "detail": "Direct Solana RPC getAccountInfo - not via CoinGecko"},
            {
                "available": True,
                "mint_authority": info.get("mint_authority"),
                "freeze_authority": info.get("freeze_authority"),
                "supply": info.get("supply"),
                "decimals": info.get("decimals"),
                "program": info.get("program"),
            },
        )
    except Exception:
        return (
            {"tool": "get_mint_authorities", "status": "unavailable", "detail": "Direct RPC read unavailable for this token"},
            {"available": False, "reason": "Solana RPC read failed"},
        )


async def _tool_pool_ohlcv(ctx: dict, range_key: str = "24H"):
    if not ctx.get("top_pool"):
        return (
            {"tool": "get_pool_ohlcv", "status": "unavailable", "detail": "Needs get_token_overview first"},
            {"available": False, "reason": "call get_token_overview first so the main pool is known"},
        )
    used_range = range_key if range_key in RANGE_PARAMS else "24H"
    params = RANGE_PARAMS[used_range]
    try:
        if ctx["mode"] == "live":
            candles = await fetch_pool_ohlcv_live(ctx["top_pool"]["address"], params["timeframe"], params["aggregate"], params["limit"])
        else:
            candles = get_sample_ohlcv(ctx["top_pool"]["address"], used_range)
        change = None
        if len(candles) >= 2 and candles[0].get("c"):
            change = round((candles[-1]["c"] / candles[0]["c"] - 1) * 100, 2)
        if used_range == "24H":
            ctx["change_pct"] = change
        return (
            {"tool": f"get_pool_ohlcv ({used_range})", "status": "ok" if change is not None else "unavailable", "detail": "Main pool price history"},
            {"available": change is not None, "range": used_range, "price_change_pct": change, "candles": len(candles)},
        )
    except Exception:
        return (
            {"tool": f"get_pool_ohlcv ({used_range})", "status": "unavailable", "detail": "No OHLCV history"},
            {"available": False, "reason": "no OHLCV history"},
        )


async def _tool_risk_signals(ctx: dict):
    if ctx.get("memo") is None:
        return (
            {"tool": "calculate_risk_signals", "status": "unavailable", "detail": "Needs get_token_overview first"},
            {"available": False, "reason": "call get_token_overview first"},
        )
    if ctx["top_pool"] and ctx["scored"] is None:
        ctx["scored"] = score_pool(ctx["top_pool"])
    signals, confidence = _build_signals(ctx["scored"], ctx["memo"], ctx["extras"], ctx["holders"], ctx["rpc"])
    ctx["signals"], ctx["confidence"] = signals, confidence
    scored = ctx["scored"] or {}
    return (
        {"tool": "calculate_risk_signals", "status": "ok", "detail": "Python risk engine - the model never computes scores"},
        {
            "score": scored.get("score"),
            "verdict": scored.get("verdict"),
            "breakdown": scored.get("breakdown"),
            "risk_signals": signals["risk"],
            "positive_signals": signals["positive"],
            "unknowns": signals["unknowns"],
            "data_confidence": confidence,
        },
    )


def _liquidity_scope(memo) -> tuple[str, str]:
    """FIX-11: (scope description for the Gemini facts, short label for prose)
    of memo.liquidity_usd. fetch_token_diligence_live falls back to the
    largest single pool (source ends in /pools) when CoinGecko reports no
    total_reserve_in_usd."""
    field = (memo or {}).get("liquidity_usd")
    src = str(field.get("source") or "") if isinstance(field, dict) else ""
    if src == "SAMPLE":
        return "SAMPLE data (built-in sample token)", "liquidity (SAMPLE data)"
    if src.endswith("/pools"):
        return ("largest single pool only (CoinGecko total_reserve_in_usd not reported for this token)",
                "largest pool liquidity")
    return "total token liquidity across all pools (CoinGecko total_reserve_in_usd)", "total token liquidity (all pools)"


def _agent_holder_concentration(ctx: dict) -> dict | None:
    """P3: the holder-concentration breakdown for this agent run - from the
    top-holders list when it was fetched, else from the overview's top-10
    distribution (raw figure + methodology note only)."""
    if ctx.get("holders"):
        hb = _holder_breakdown(ctx["holders"], ctx.get("pools"))
        if hb:
            return hb
    return _holder_breakdown(None, None, _overview_top10(ctx.get("extras")))


def _agent_facts(ctx: dict) -> dict:
    scored, memo, signals, confidence = ctx["scored"], ctx["memo"], ctx["signals"], ctx["confidence"]
    rpc = ctx["rpc"]
    return {
        "name": _memo_value(memo, "name"),
        "symbol": _memo_value(memo, "symbol"),
        "pool_name": ctx["top_pool"].get("name") if ctx["top_pool"] else None,
        "score": scored.get("score") if scored else None,
        "verdict": scored.get("verdict") if scored else None,
        "breakdown": scored.get("breakdown") if scored else None,
        "price_usd": _memo_value(memo, "price_usd"),
        "liquidity_usd": _memo_value(memo, "liquidity_usd"),
        "liquidity_scope": _liquidity_scope(memo)[0],  # FIX-11: follows where the figure came from
        "liquidity_label": _liquidity_scope(memo)[1],
        "main_pool_liquidity_usd": scored.get("liquidity_usd") if scored else None,
        "volume_24h_usd": _memo_value(memo, "volume_24h_usd"),
        "gt_score": _memo_value(memo, "gt_score"),
        "price_change_24h_pct": ctx["change_pct"],
        "top10_share_pct": ctx["holders"].get("top10_share_pct") if ctx["holders"] else None,
        "holder_concentration": _holder_facts(_agent_holder_concentration(ctx)),  # P3
        "solana_rpc_mint": (
            {
                "mint_authority": rpc.get("mint_authority"),
                "freeze_authority": rpc.get("freeze_authority"),
                "supply": rpc.get("supply"),
                "program": rpc.get("program"),
            }
            if rpc
            else None
        ),
        "risk_signals": signals["risk"],
        "positive_signals": signals["positive"],
        "unknowns": signals["unknowns"],
        "data_confidence": confidence["level"],
    }


def _agent_response(ctx: dict, text: str, source: str, agent_mode: str) -> JSONResponse:
    scored = ctx["scored"] or {}
    return JSONResponse(
        {
            "mode": ctx["mode"],
            "token_address": ctx["address"],
            "steps": ctx["steps"],
            "score": scored.get("score"),
            "verdict": scored.get("verdict"),
            "signals": ctx["signals"],
            "data_confidence": ctx["confidence"],
            "price_change_24h_pct": ctx["change_pct"],
            "holder_concentration": _agent_holder_concentration(ctx),  # P3: raw vs identified LP/pool share + methodology
            "explanation": {"source": source, "text": text},
            "agent_mode": agent_mode,
            "generated_at": _now_iso(),
        }
    )


_DISCLAIMER_RE = re.compile(
    r"\b(?:this\s+)?(?:is|are|does|do)?\s*(?:not|no)\s+(?:be\s+(?:taken|considered|construed)\s+as\s+|constitute\s+)?(?:financial|investment)\s+advice\b",
    re.I,
)


def _agent_verify(text: str, facts: dict) -> str | None:
    """FIX-6: the grounding + advice check the Trends/Share/Summary drafts
    already get. A standard 'not investment advice' disclaimer is ignored by
    the advice check. Returns a rejection reason, or None when acceptable."""
    return _verify_ai_text(_DISCLAIMER_RE.sub(" ", text or ""), facts)


async def _agent_pipeline(ctx: dict) -> JSONResponse:
    """Deterministic pipeline: fixed order, but the independent data
    collectors (top holders, Solana RPC mint read, OHLCV) run in parallel
    via asyncio.gather instead of one after another."""
    if ctx["memo"] is None:
        step, _ = await _tool_overview(ctx)
        ctx["steps"].append(step)
        if ctx["top_pool"]:
            ctx["scored"] = score_pool(ctx["top_pool"])
            ctx["steps"].append({"tool": "score_pool (risk engine)", "status": "ok", "detail": f"Main pool {ctx['top_pool'].get('name')}"})
    # else: the function-calling attempt already fetched the overview into
    # this shared ctx - reuse it instead of spending the remaining budget
    # on the same CoinGecko calls again (calculate_risk_signals below
    # scores the main pool if that has not happened yet).
    batch = await asyncio.gather(_tool_top_holders(ctx), _tool_mint_authorities(ctx), _tool_pool_ohlcv(ctx, "24H"))
    for step, _result in batch:
        ctx["steps"].append(step)
    await _tool_risk_signals(ctx)
    facts = _agent_facts(ctx)
    rejected = None
    if ctx.get("deadline") and time.monotonic() > ctx["deadline"] - 10:
        text, gemini_err = None, f"skipped to respect the {_AGENT_DEADLINE_S:g}s request deadline"
    else:
        # FIX-12: Gemini gets only the time left, so a report whose data was
        # fully collected is never cut down to a "partial" one.
        budget = (ctx["deadline"] - time.monotonic() - 2) if ctx.get("deadline") else 25.0
        try:
            with _gemini_budget(max(1.0, budget)):
                text, gemini_err = await asyncio.wait_for(_gemini_explain(facts), timeout=max(1.0, budget))
        except asyncio.TimeoutError:
            text, gemini_err = None, "timed out inside the request deadline"
    if text:
        rejected = _agent_verify(text, {"address": ctx["address"], "facts": facts})  # FIX-6
        if rejected:
            text = None
    if text:
        source = "gemini"
        ctx["steps"].append({"tool": "generate_explanation (Gemini)", "status": "ok", "detail": f"Google Gemini ({gemini_err})"})
    else:
        text = _rules_explain(facts)
        source = "rules"
        detail = (f"Gemini draft rejected ({rejected})" if rejected else f"Gemini unavailable ({gemini_err})") + " - rule-based summary used"
        ctx["steps"].append({"tool": "generate_explanation (rule-based)", "status": "fallback" if rejected else "ok", "detail": detail})
    return _agent_response(ctx, text, source, "pipeline")


_FC_TOOLS = [
    {
        "name": "get_token_overview",
        "description": "Fetch the token's CoinGecko overview: identity, price, market cap, total liquidity, 24h volume, GT score, holder count and holder distribution, CoinGecko-reported mint/freeze authority, and its pools with the largest pool summarised. Always call this first.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_top_holders",
        "description": "Fetch the token's top holders from CoinGecko and their combined share of supply, plus a methodology breakdown: the raw top-10 figure, any LP/pool wallets identified by exact pool-address match or CoinGecko label, known staked share and the unclassified remainder. May be unavailable on this plan; the overview's holder distribution is the fallback.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_mint_authorities",
        "description": "Read the token's mint account directly from Solana RPC (not via CoinGecko): mint authority, freeze authority, supply, decimals and token program.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_pool_ohlcv",
        "description": "Fetch OHLCV price history for the token's main pool and return the percentage price change over the chosen range.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "range": {"type": "STRING", "enum": ["1H", "24H", "7D", "30D"], "description": "Lookback range. Default 24H."}
            },
        },
    },
    {
        "name": "calculate_risk_signals",
        "description": "Run TailLens's Python risk engine over everything collected so far: score, verdict, per-factor breakdown, risk signals, positive signals, unknowns and data confidence. All scores are computed by Python only. Call this before writing the final summary.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]


async def _gemini_fc_call(contents: list, tools: list | None = None):
    """One Gemini generateContent round with function declarations
    (the Research Agent's tools unless ``tools`` is given), via the shared
    resilient path. Returns (content, model_label, None) or (None, None, error)."""
    def _body(model: str) -> dict:
        return {
            "contents": contents,
            "tools": [{"functionDeclarations": tools or _FC_TOOLS}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 3000, "thinkingConfig": _thinking_config(model)},
        }

    content, label, err = await _gemini_call(_body, _gemini_extract_content)
    return (content, label, None) if content else (None, None, err)


async def _agent_fc(ctx: dict) -> JSONResponse:
    """Gemini function-calling loop: the model plans the investigation,
    chooses and orders the tools, and writes the summary from the tool
    results. Python executes every tool and computes every number. Tool
    calls returned in the same turn run in dependency stages (overview,
    then data collection in parallel, then the risk calculation)."""
    address = ctx["address"]
    brief = (
        "You are TailLens's research agent investigating the Solana token "
        + address
        + ". Plan your own investigation with the tools provided: call get_token_overview first, then decide which other tools are worth calling "
        "(holder concentration, a direct on-chain mint check and price history are all optional - use your judgement about what the evidence so far calls for). "
        "You may call several tools in one turn when they are independent. Call calculate_risk_signals before finishing. "
        "Then write the final research summary as plain text with exactly four short paragraphs headed 'Observation:', 'Interpretation:', 'Risks:' and 'Limits:'. "
        "Use ONLY numbers returned by the tools; never invent figures. If a tool reports something unavailable, say it could not be verified. Do not give investment advice. "
        "The signals returned by calculate_risk_signals are Python's classifications: repeat them faithfully - never present a positive signal as a risk or invent a new risk category; if you add an observation of your own, make clear it is your interpretation. "
        "When you mention holder concentration, say which figure it is based on (the raw top-10 figure, or the top-10 share excluding identified LP/pool wallets, both in get_top_holders' concentration result) and never present an adjusted figure the tools did not return."
    )
    contents = [{"role": "user", "parts": [{"text": brief}]}]
    ctx["steps"].append(
        {"tool": "agent_planning (Gemini function calling)", "status": "ok", "detail": "The model chooses and orders the tools; Python executes them and computes every number"}
    )
    nudged = False
    final_text = None
    model_used = None
    for _round in range(6):
        content, model_used, err = await _gemini_fc_call(contents)
        if content is None:
            raise _FCUnavailable(err or "Gemini call failed")
        contents.append(content)
        parts = content.get("parts") or []
        calls = [p["functionCall"] for p in parts if isinstance(p, dict) and "functionCall" in p]
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not calls:
            if ctx["signals"] is None and not nudged:
                nudged = True
                contents.append(
                    {"role": "user", "parts": [{"text": "Before the summary, call calculate_risk_signals so the report includes the Python-computed score and signals, then write the summary."}]}
                )
                continue
            final_text = text
            break

        async def _exec(call):
            name = call.get("name") or ""
            args = call.get("args") or {}
            try:
                if name == "get_token_overview":
                    return await _tool_overview(ctx)
                if name == "get_top_holders":
                    return await _tool_top_holders(ctx)
                if name == "get_mint_authorities":
                    return await _tool_mint_authorities(ctx)
                if name == "get_pool_ohlcv":
                    return await _tool_pool_ohlcv(ctx, str(args.get("range") or "24H"))
                if name == "calculate_risk_signals":
                    return await _tool_risk_signals(ctx)
                return (
                    {"tool": name or "unknown_tool", "status": "unavailable", "detail": "Unknown tool name"},
                    {"available": False, "reason": "unknown tool"},
                )
            except _AgentNotFound:
                raise
            except Exception as exc:
                return (
                    {"tool": name, "status": "unavailable", "detail": f"Tool error: {type(exc).__name__}"},
                    {"available": False, "reason": f"tool error: {type(exc).__name__}"},
                )

        # Dependency stages run in order; calls inside a stage run in
        # parallel. The backend - not the model's good behaviour - enforces
        # that the overview lands before data collection, and data
        # collection before the risk calculation.
        _STAGE = {"get_token_overview": 0, "get_top_holders": 1, "get_mint_authorities": 1, "get_pool_ohlcv": 1, "calculate_risk_signals": 2}
        executed = [None] * len(calls)
        for _stage in (0, 1, 2):
            _idx = [i for i, c in enumerate(calls) if _STAGE.get(c.get("name") or "", 1) == _stage]
            if _idx:
                _results = await asyncio.gather(*[_exec(calls[i]) for i in _idx])
                for _i, _r in zip(_idx, _results):
                    executed[_i] = _r
        responses = []
        for call, (step, result) in zip(calls, executed):
            ctx["steps"].append(step)
            ctx.setdefault("tool_results", []).append(result)  # FIX-6: grounding evidence
            responses.append({"functionResponse": {"name": call.get("name") or "", "response": {"result": result}}})
        contents.append({"role": "user", "parts": responses})
    if not final_text:
        raise _FCUnavailable("model did not produce a summary within the round limit")
    if ctx["memo"] is None:
        # FIX-6: a summary written without the token overview has no data behind it
        raise _FCUnavailable("model finished without fetching the token overview")
    if ctx["signals"] is None:
        await _tool_risk_signals(ctx)
        ctx["steps"].append({"tool": "calculate_risk_signals", "status": "ok", "detail": "Python risk engine (run by the backend to complete the report)"})
    # FIX-6: same grounding / advice check as the other AI outputs; a rejected
    # draft is replaced by the labelled rule-based summary.
    reject = _agent_verify(final_text, {"address": ctx["address"], "facts": _agent_facts(ctx), "tools": ctx.get("tool_results", [])})
    if reject:
        ctx["steps"].append({"tool": "generate_explanation (rule-based)", "status": "fallback", "detail": f"Gemini draft rejected ({reject}) - rule-based summary used"})
        return _agent_response(ctx, _rules_explain(_agent_facts(ctx)), "rules", "function-calling")
    ctx["steps"].append({"tool": "generate_explanation (Gemini)", "status": "ok", "detail": f"Written by the model from its own tool results ({model_used})"})
    return _agent_response(ctx, final_text, "gemini", "function-calling")


async def _agent_partial_response(ctx: dict) -> JSONResponse:
    """Build the report from whatever the shared ctx had already gathered
    when the request's time budget ran out mid-pipeline. The report is
    labelled partial in its step trace and at the top of its summary text,
    and anything that was not collected still surfaces under Unknowns via
    the normal signal rules - it is never silently presented as complete."""
    if ctx.get("memo") is None:
        return JSONResponse(
            {"error": "The research agent used up its time budget before any token data could be collected. Please try again."},
            status_code=504,
        )
    if ctx["signals"] is None:
        # Pure Python over data already sitting in ctx (no I/O), so it is
        # safe to run after the deadline instead of leaving the report
        # without the risk engine's output.
        await _tool_risk_signals(ctx)
    ctx["steps"].append(
        {"tool": "generate_explanation (partial report)", "status": "partial", "detail": "Time budget reached - partial report returned with the data collected so far"}
    )
    note = (
        "Partial report: the agent's time budget was reached before the investigation finished, "
        "so this report is based only on the data collected before the deadline - treat the "
        "Unknowns list as incomplete.\n"
    )
    return _agent_response(ctx, note + _rules_explain(_agent_facts(ctx)), "rules", "pipeline-partial")


async def _run_agent(payload: dict) -> JSONResponse:
    address = str((payload or {}).get("token_address") or "").strip()
    if not address:
        return JSONResponse({"error": "token_address is required"}, status_code=400)
    if not _addr_ok(address):  # FIX-5
        return _bad_addr()
    not_found = JSONResponse(
        {"error": "Token not found on CoinGecko and this address is not one of the built-in SAMPLE tokens."},
        status_code=404,
    )
    # One global deadline for the whole request (the Vercel function limit
    # is 60s): the FC loop gets at most 35s, and the deterministic pipeline
    # then gets only the time remaining up to the same started+52s deadline,
    # enforced with asyncio.wait_for around the WHOLE pipeline - its data
    # collection included, not just its final Gemini call. If that budget
    # runs out mid-pipeline, whatever has already been gathered is returned
    # as a clearly labelled partial report instead of overrunning the
    # function limit. Both attempts share one ctx, so data the FC loop
    # already fetched (e.g. the token overview) is reused, not re-fetched.
    started = time.monotonic()
    deadline = started + _AGENT_DEADLINE_S
    ctx = _agent_ctx(address)
    ctx["deadline"] = deadline
    fc_error = None
    if os.environ.get("GEMINI_API_KEY"):
        try:
            # every planning round's retries / fallback models share the FC budget,
            # and a fallback model that answered keeps the rest of the conversation
            with _gemini_budget(min(_AGENT_FC_BUDGET_S, _AGENT_DEADLINE_S)):
                return await asyncio.wait_for(_agent_fc(ctx), timeout=min(_AGENT_FC_BUDGET_S, _AGENT_DEADLINE_S))
        except _AgentNotFound:
            return not_found
        except _AgentUpstream as exc:  # FIX-2: rate limit / outage, not "not found"
            return _cg_upstream_error(exc.exc) or not_found
        except asyncio.TimeoutError:
            fc_error = f"function-calling loop exceeded its {_AGENT_FC_BUDGET_S:g}s budget"
        except _FCUnavailable as exc:
            fc_error = str(exc)[:220]
    if fc_error:
        ctx["steps"].append(
            {"tool": "agent_planning (Gemini function calling)", "status": "unavailable", "detail": f"Loop unavailable ({fc_error}) - deterministic pipeline used"}
        )
    try:
        return await asyncio.wait_for(_agent_pipeline(ctx), timeout=max(deadline - time.monotonic(), 0.05))
    except _AgentNotFound:
        return not_found
    except _AgentUpstream as exc:  # FIX-2
        return _cg_upstream_error(exc.exc) or not_found
    except asyncio.TimeoutError:
        return await _agent_partial_response(ctx)


# ---------------------------------------------------------------------------
# AI Summary — POST /api/summary
#
# A stats-first summary over the Scout feed's 10 most outstanding coins (or a
# custom selection). The server computes every statistic first; Gemini may
# only rephrase those facts into Standouts / Trends / Watch-outs prose, and
# its draft is verified (structure, grounding, no advice language) before it
# is shown — otherwise a deterministic rule-based summary from the same pack
# is returned, labelled as such.
# ---------------------------------------------------------------------------
import re
import statistics
from datetime import datetime, timezone

SUMMARY_MAX_COINS = 50  # v3: server cap for Top N and for custom picks
SUMMARY_MAX_DEPTH = FEED_MAX_POOLS  # v6: Top N above 50 grows the ranked feed in FEED_BLOCK_SIZE blocks, up to 200 (custom picks stay capped at SUMMARY_MAX_COINS)
SUMMARY_DEFAULT_TOP = 10
SUMMARY_TREND_FETCH_MAX = 10  # OHLCV trends are fetched for the first 10 coins only (rate-limit budget, same as v2)
SUMMARY_EXPLAIN_MAX = 3  # coins the AI may investigate for "why did the price move"
SUMMARY_EXPLAIN_MIN_MOVE_PCT = 5.0
SUMMARY_TREND_RANGES = ("24H", "7D")
SUMMARY_FLAT_BAND_PCT = 1.0
SUMMARY_THIN_LIQUIDITY_USD = 50_000
SUMMARY_EXTREME_MOVE_PCT = 50.0
_SUMMARY_FEED_TTL = 60.0
_SUMMARY_OHLCV_TTL = 120.0
_SUMMARY_CACHE_TTL = _AGENT_CACHE_TTL
_SUMMARY_STATS_BUDGET = 24.0
_SUMMARY_GEMINI_CUTOFF = 30.0
_SUMMARY_OHLCV_CONCURRENCY = 5
_SUMMARY_STATS_RATE_MAX = 30
_SUMMARY_PICK_ORDER = ("gainer", "decliner", "volume", "liquidity", "score")
_SUMMARY_VERDICTS = ("Lower risk signals", "Mixed risk signals", "Higher risk signals")
_SUMMARY_SECTION_RE = re.compile(r"^[#*>\-\s]*(standouts|trends|watch[\s-]?outs|drivers|price drivers|why prices moved)\s*[:\-]\s*(.*)$", re.I)
_SUMMARY_NUM_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*([KMB](?![A-Za-z]))?", re.I)  # v3: "980 buys" is not 980B
_SUMMARY_ADVICE_RE = re.compile(
    r"\b(buy|sell|invest|investing|investment|recommend|price target|guaranteed|will (rise|fall|reach|moon|pump|dump))\b",
    re.I,
)
_SUMMARY_FEED_CACHE: dict = {}
# v5: raw CoinGecko pool pages (key, page) -> (monotonic_ts, rows), shared by
# the Scout feed sizes so growing 50 -> 100 does not refetch block 1's pages.
# At most 2 sources x 10 pages; entries live for _SUMMARY_FEED_TTL.
_SCOUT_PAGE_CACHE: dict = {}
_SUMMARY_OHLCV_CACHE: dict = {}
_SUMMARY_STATS_CACHE: dict = {}
_SUMMARY_TEXT_CACHE: dict = {}
_SUMMARY_STATS_RATE: dict = {}
_SUMMARY_CONTEXT_CACHE: dict = {}
_SUMMARY_CONTEXT_TTL = 300.0
_SUMMARY_DEADLINE = 50.0  # whole /api/summary request, inside the 60s function limit
_SUMMARY_CAUSAL_RE = re.compile(r"\b(caused by|because of|due to|driven by|led to|resulted in|results? from|triggered by|the reason)\b", re.I)
_SUMMARY_HEDGE_RE = re.compile(r"\b(likely|may|might|possibly|appears?|suggests?|consistent with|coincides?|coinciding|inference|inferred|could|probably|plausibly)\b", re.I)
_BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def _summary_stats_rate_check(request: Request) -> JSONResponse | None:
    ip = _client_ip(request)
    now = time.monotonic()
    hits = [t for t in _SUMMARY_STATS_RATE.get(ip, []) if now - t < _AI_RATE_WINDOW]
    if len(hits) >= _SUMMARY_STATS_RATE_MAX:
        return JSONResponse({"error": "Too many summary requests from this address - please wait a few minutes."}, status_code=429)
    hits.append(now)
    if ip not in _SUMMARY_STATS_RATE:
        _rate_prune(_SUMMARY_STATS_RATE, now, _AI_RATE_WINDOW)
    _SUMMARY_STATS_RATE[ip] = hits
    return None


def _sm_pct(v) -> str:
    if v is None:
        return "n/a"
    return f"{v:+.1f}%"


def _sm_money(v) -> str:
    if v is None:
        return "n/a"
    a = abs(v)
    if a >= 1e9:
        return f"${v / 1e9:.2f}B"
    if a >= 1e6:
        return f"${v / 1e6:.2f}M"
    if a >= 1e3:
        return f"${v / 1e3:.1f}K"
    return f"${v:.0f}"


def _sm_price(v) -> str:
    if v is None:
        return "n/a"
    if v >= 1:
        return f"${v:,.2f}"
    if v >= 0.01:
        return f"${v:.4f}"
    return f"${v:.8f}".rstrip("0").rstrip(".") if v else "$0"


def _sm_age(hours) -> str:
    if hours is None:
        return "n/a"
    if hours >= 48:
        return f"{hours / 24:.1f}d"
    if hours >= 1:
        return f"{hours:.0f}h"
    return f"{max(1, round(hours * 60))}m"


def _summary_numbers(text: str, typed: bool = False) -> list:
    """Every number in ``text`` as (token, value) - or (token, value, is_pct)
    with ``typed`` - where K/M/B suffixes are expanded."""
    out = []
    text = text or ""
    for m in _SUMMARY_NUM_RE.finditer(text):
        bare = float(m.group(1).replace(",", ""))
        mult = {"k": 1e3, "m": 1e6, "b": 1e9}.get((m.group(2) or "").lower(), 1.0)
        if typed:
            out.append((m.group(0).strip(), bare * mult, text[m.end():m.end() + 2].lstrip()[:1] == "%"))
        else:
            out.append((m.group(0).strip(), bare * mult))
    return out


def _summary_ungrounded(text: str, facts: dict, strict_pct: bool = True) -> list[str]:
    """Figures in ``text`` that are not in ``facts`` (2.5% tolerance for
    rounding). v3: with ``strict_pct`` a percentage can only be grounded by
    a percentage in the facts, so "+999.9%" cannot borrow "980 buys"."""
    typed = _summary_numbers(json.dumps(facts, ensure_ascii=False), typed=True)
    allowed = {v for _, v, _ in typed}
    allowed_pct = {v for _, v, pct in typed if pct}

    def ok(v, pool):
        if v in pool:
            return True
        for a in pool:
            if v == a or abs(v - a) <= 0.025 * max(abs(a), abs(v)) or (abs(v) >= 1 and abs(v - a) <= 0.051):
                return True
        return False

    return [token for token, value, pct in _summary_numbers(text, typed=True)
            if not ok(value, allowed_pct if (pct and strict_pct) else allowed)]


def _summary_sections(text: str) -> dict | None:
    sections = {"standouts": "", "trends": "", "watch_outs": ""}
    current = None
    for raw in text.splitlines():
        line = raw.strip().replace("**", "").replace("__", "")
        m = _SUMMARY_SECTION_RE.match(line)
        if m:
            current = m.group(1).lower().replace("-", "_").replace(" ", "_")
            if current == "watchouts":
                current = "watch_outs"
            if current in ("price_drivers", "why_prices_moved"):
                current = "drivers"
            sections[current] = m.group(2).strip()
        elif current:
            sections[current] += (" " + line) if sections[current] else line
    if all(sections[k] for k in ("standouts", "trends", "watch_outs")):
        return sections
    return None


def _summary_names(names: list[str], limit: int | None = None) -> str:
    if not names:
        return ""
    if limit is None:
        limit = len(names)
    shown = names[:limit]
    more = len(names) - len(shown)
    if more > 0:
        return ", ".join(shown) + f" and {more} more"
    if len(shown) == 1:
        return shown[0]
    return ", ".join(shown[:-1]) + " and " + shown[-1]


def _summary_text(sections: dict) -> str:
    return f"Standouts: {sections['standouts']}\nTrends: {sections['trends']}\nWatch-outs: {sections['watch_outs']}"


async def _scout_page_recorded(key: str, page: int) -> list[dict]:
    """v5: fetch one CoinGecko pool page and remember it for _SCOUT_PAGE_CACHE.
    Failures are never cached."""
    rows = await _cg._pool_page(key, page)
    _SCOUT_PAGE_CACHE[(key, page)] = (time.monotonic(), rows)
    return rows


async def _scout_page_cached(key: str, page: int) -> list[dict]:
    """v5: page fetcher for grown Scout feeds - reuse a page fetched within
    _SUMMARY_FEED_TTL (by any feed size) instead of asking CoinGecko again."""
    hit = _SCOUT_PAGE_CACHE.get((key, page))
    if hit and time.monotonic() - hit[0] < _SUMMARY_FEED_TTL:
        return hit[1]
    return await _scout_page_recorded(key, page)


async def _summary_feed() -> tuple[list[dict], str]:
    now = time.monotonic()
    hit = _SUMMARY_FEED_CACHE.get("feed")
    if hit and now - hit[0] < _SUMMARY_FEED_TTL:
        return hit[1], hit[2]
    exhausted = False
    try:
        # v5: same fetch as before (always fresh from CoinGecko); the pages are
        # also recorded so a grown Scout feed can reuse them.
        raw, exhausted = await fetch_pools_feed_live(FEED_TARGET_POOLS, page_fetcher=_scout_page_recorded)
        mode = "live"
    except CoinGeckoError:
        raw = get_sample_pools()
        mode = "sample"
        exhausted = len(raw) < FEED_TARGET_POOLS
    scored = [score_pool(pool) for pool in raw]
    _SUMMARY_FEED_CACHE["feed"] = (now, scored, mode, exhausted)
    return scored, mode


def _scout_cache_key(limit: int) -> str:
    """v5: the default 50-pool feed keeps its original "feed" key (shared with
    Summary/Trends); grown Scout feeds are keyed by their effective limit."""
    return "feed" if limit <= FEED_TARGET_POOLS else f"feed:{limit}"


async def _scout_feed(limit: int) -> tuple[list[dict], str, bool]:
    """v5: the Scout feed for an effective limit (50/100/150/200) as
    (scored pools in merge order, mode, exhausted).

    limit=50 goes through _summary_feed() exactly as before. Larger limits are
    cached per limit for _SUMMARY_FEED_TTL; a fresh cached feed of a LARGER
    limit also answers a smaller one (its first `limit` pools are, by the
    merge's prefix stability, that smaller feed). CoinGecko failures fall
    back to the labelled SAMPLE set (all sample pools, exhausted) and are not
    cached, so a retry reaches CoinGecko again. Pools are never invented: a
    short feed is returned short."""
    if limit <= FEED_TARGET_POOLS:
        feed, mode = await _summary_feed()
        hit = _SUMMARY_FEED_CACHE.get("feed")
        if mode == "live" and hit and len(hit) > 3 and hit[1] is feed:
            return feed, mode, bool(hit[3])
        return feed, mode, len(feed) < FEED_TARGET_POOLS
    now = time.monotonic()
    for size in range(limit, FEED_MAX_POOLS + 1, FEED_BLOCK_SIZE):
        hit = _SUMMARY_FEED_CACHE.get(_scout_cache_key(size))
        if hit and len(hit) > 3 and now - hit[0] < _SUMMARY_FEED_TTL:
            feed = hit[1][:limit]
            return feed, hit[2], len(feed) < limit and bool(hit[3])
    try:
        raw, exhausted = await fetch_pools_feed_live(limit, page_fetcher=_scout_page_cached)
    except CoinGeckoError:
        sample = [score_pool(pool) for pool in get_sample_pools()]
        return sample, "sample", len(sample) < limit
    scored = [score_pool(pool) for pool in raw]
    _SUMMARY_FEED_CACHE[_scout_cache_key(limit)] = (now, scored, "live", exhausted)
    return scored, "live", exhausted


async def _summary_candles(address: str, rng: str, mode: str, sem: asyncio.Semaphore, deadline: float) -> tuple[str, str, list[dict]]:
    key = (address, rng)
    hit = _SUMMARY_OHLCV_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < _SUMMARY_OHLCV_TTL:
        return address, rng, hit[1]
    # FIX-3a: returns None (= "not loaded", never cached) when the deadline
    # passed or CoinGecko failed; [] is a real "no history" answer.
    async with sem:
        if time.monotonic() > deadline:  # re-checked after waiting for the semaphore
            return address, rng, None
        if mode != "live":
            candles = get_sample_ohlcv(address, rng)
        else:
            try:
                params = RANGE_PARAMS[rng]
                candles = await fetch_pool_ohlcv_live(address, params["timeframe"], params["aggregate"], params["limit"])
            except CoinGeckoError:
                return address, rng, None
    _cache_set(_SUMMARY_OHLCV_CACHE, key, (time.monotonic(), candles), _SUMMARY_OHLCV_TTL)
    return address, rng, candles


def _summary_trend(candles: list[dict]) -> dict:
    closes = [c["c"] for c in candles if c.get("c") is not None]
    vols = [c.get("v") or 0 for c in candles]
    if len(closes) < 2 or not closes[0]:
        return {"direction": "unknown", "change_pct": None, "display": "n/a", "volume_shift_pct": None, "candles": len(candles)}
    change = (closes[-1] - closes[0]) / closes[0] * 100
    if change > SUMMARY_FLAT_BAND_PCT:
        direction = "up"
    elif change < -SUMMARY_FLAT_BAND_PCT:
        direction = "down"
    else:
        direction = "flat"
    half = len(vols) // 2
    v_first, v_second = sum(vols[:half]), sum(vols[half:])
    vshift = ((v_second - v_first) / v_first * 100) if v_first else None
    return {
        "direction": direction,
        "change_pct": round(change, 2),
        "display": _sm_pct(change),
        "volume_shift_pct": None if vshift is None else round(vshift, 1),
        "candles": len(candles),
    }


def _summary_trend_not_loaded() -> dict:
    """Trend placeholder for picks beyond SUMMARY_TREND_FETCH_MAX: OHLCV was
    deliberately not requested (rate-limit budget), which is different from
    a pool having no history - so it never raises a 'no history' signal."""
    return {"direction": "not_loaded", "change_pct": None, "display": "n/a", "volume_shift_pct": None, "candles": 0}


def _summary_coin(pool: dict, picked_for: list[dict], trends: dict, mode: str) -> dict:
    change = pool.get("price_change_24h_pct")
    if change is None:
        change = (trends.get("24H") or {}).get("change_pct")
    liq = pool.get("liquidity_usd")
    vol = pool.get("volume_24h_usd")
    age = pool.get("age_hours")
    txns = pool.get("txns_24h") or {}
    buys, sells = txns.get("buys"), txns.get("sells")
    risk: list[str] = []
    if liq is not None and liq < SUMMARY_THIN_LIQUIDITY_USD:
        risk.append(f"Liquidity is {_sm_money(liq)}, under the $50,000 thin-liquidity line")
    if change is not None and abs(change) >= SUMMARY_EXTREME_MOVE_PCT and liq is not None and liq < SUMMARY_THIN_LIQUIDITY_USD:
        risk.append(f"Moved {_sm_pct(change)} in 24h on under $50,000 of liquidity - thin liquidity can exaggerate moves")
    if buys is not None and sells is not None and (buys + sells) >= 100:
        if sells > 0 and buys / max(sells, 1) >= 3:
            risk.append(f"One-sided flow in the last 24h ({buys} buys vs {sells} sells)")
        elif buys > 0 and sells / max(buys, 1) >= 3:
            risk.append(f"One-sided flow in the last 24h ({buys} buys vs {sells} sells)")
    if age is not None and age < 24:
        risk.append(f"Brand-new pool, {_sm_age(age)} old")
    if liq and vol is not None and liq > 0 and vol / liq >= 5:
        risk.append(f"24h volume is {vol / liq:.1f}x its liquidity - very high turnover for its size")
    if all((trends.get(r) or {}).get("direction") == "unknown" for r in SUMMARY_TREND_RANGES):
        risk.append("No OHLCV history in the 24H or 7D ranges yet")
    display = {
        "price": _sm_price(pool.get("price_usd")),
        "change_24h": _sm_pct(change),
        "volume_24h": _sm_money(vol),
        "liquidity": _sm_money(liq),
        "age": _sm_age(age),
        "score": pool.get("score"),
        "market_cap": _sm_money(pool.get("market_cap_usd")),
        "fdv": _sm_money(pool.get("fdv_usd")),
    }
    return {
        "name": pool.get("name") or "n/a",
        "address": pool.get("address"),
        "token_address": pool.get("token_address"),
        "price_usd": pool.get("price_usd"),
        "price_change_24h_pct": change,
        "price_change_1h_pct": pool.get("price_change_1h_pct"),
        "price_change_6h_pct": pool.get("price_change_6h_pct"),
        "volume_24h_usd": vol,
        "volume_1h_usd": pool.get("volume_1h_usd"),
        "volume_6h_usd": pool.get("volume_6h_usd"),
        "liquidity_usd": liq,
        "market_cap_usd": pool.get("market_cap_usd"),
        "fdv_usd": pool.get("fdv_usd"),
        "txns_24h": {"buys": buys, "sells": sells},
        "imported": bool(pool.get("imported")),
        "age_hours": age,
        "score": pool.get("score"),
        "verdict": pool.get("verdict"),
        "display": display,
        "trends": trends,
        "picked_for": picked_for,
        "data_origin": pool.get("data_origin") or ("SAMPLE" if pool.get("source") == "SAMPLE" else "Scout feed"),
        "risk_signals": risk,
    }


def _summary_rankings(feed: list[dict], depth: int = 10) -> dict:
    def val(p, field):
        v = p.get(field)
        return v if isinstance(v, (int, float)) else None

    pools = list(feed)
    return {
        "gainer": sorted([p for p in pools if (val(p, "price_change_24h_pct") or 0) > 0], key=lambda p: -val(p, "price_change_24h_pct"))[:depth],
        "decliner": sorted([p for p in pools if (val(p, "price_change_24h_pct") or 0) < 0], key=lambda p: val(p, "price_change_24h_pct"))[:depth],
        "volume": sorted([p for p in pools if (val(p, "volume_24h_usd") or 0) > 0], key=lambda p: -val(p, "volume_24h_usd"))[:depth],
        "liquidity": sorted([p for p in pools if (val(p, "liquidity_usd") or 0) > 0], key=lambda p: -val(p, "liquidity_usd"))[:depth],
        "score": sorted([p for p in pools if val(p, "score") is not None], key=lambda p: -val(p, "score"))[:depth],
    }



def _summary_pick_label(cat: str, pos: int, pool: dict) -> str:
    if cat == "gainer":
        return f"#{pos} 24h gainer ({_sm_pct(pool.get('price_change_24h_pct'))})"
    if cat == "decliner":
        return f"#{pos} 24h decliner ({_sm_pct(pool.get('price_change_24h_pct'))})"
    if cat == "volume":
        return f"#{pos} by 24h volume ({_sm_money(pool.get('volume_24h_usd'))})"
    if cat == "liquidity":
        return f"#{pos} by liquidity ({_sm_money(pool.get('liquidity_usd'))})"
    return f"#{pos} Scout score ({pool.get('score')})"


def _summary_pick(feed: list[dict], limit: int) -> tuple[list[tuple[dict, list[dict]]], list[str]]:
    ranks = _summary_rankings(feed, max(10, limit))
    position = {cat: {p["address"]: i + 1 for i, p in enumerate(lst)} for cat, lst in ranks.items()}
    picked: list[tuple[dict, list[dict]]] = []
    seen: set = set()
    cursors = {cat: 0 for cat in _SUMMARY_PICK_ORDER}
    while len(picked) < limit:
        progressed = False
        for cat in _SUMMARY_PICK_ORDER:
            if len(picked) >= limit:
                break
            lst = ranks[cat]
            while cursors[cat] < len(lst) and lst[cursors[cat]]["address"] in seen:
                cursors[cat] += 1
            if cursors[cat] >= len(lst):
                continue
            pool = lst[cursors[cat]]
            cursors[cat] += 1
            seen.add(pool["address"])
            reasons = [
                {"category": c, "label": _summary_pick_label(c, position[c][pool["address"]], pool)}
                for c in _SUMMARY_PICK_ORDER
                if pool["address"] in position.get(c, {})
            ]
            picked.append((pool, reasons))
            progressed = True
        if not progressed:
            break
    skipped = [p.get("name") or p["address"] for p in feed if p["address"] not in seen]
    return picked, skipped


_SNAPSHOT_NUM_FIELDS = (
    "liquidity_usd", "volume_24h_usd", "age_hours", "price_usd", "price_change_24h_pct",
    "price_change_1h_pct", "price_change_6h_pct", "market_cap_usd", "fdv_usd",
    "volume_1h_usd", "volume_6h_usd",
)


def _summary_clean_snapshot(snap: dict) -> dict:
    """FIX-9: a client-sent pool snapshot reduced to known fields with type
    checks, re-scored server-side and labelled as the user's own data."""
    def num(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        v = float(v)
        return v if v == v and v not in (float("inf"), float("-inf")) else None

    def count(v):
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

    tok = snap.get("token_address")
    txns = snap.get("txns_24h") if isinstance(snap.get("txns_24h"), dict) else {}
    clean = {
        "address": snap["address"],
        "name": str(snap.get("name") or "n/a")[:80],
        "token_address": tok if _addr_ok(tok) else None,
        "txns_24h": {"buys": count(txns.get("buys")), "sells": count(txns.get("sells"))},
        "imported": bool(snap.get("imported")),
        "source": "client snapshot",
        "data_origin": "your imported snapshot",
    }
    for f in _SNAPSHOT_NUM_FIELDS:
        clean[f] = num(snap.get(f))
    return score_pool(clean)


def _summary_cache_key(selection: str, top_n: int, addresses: list[str], snapshots) -> str:
    """FIX-9: custom selections also key on the client snapshots, so one
    user's snapshot data / AI text is never served to another."""
    digest = ""
    if selection == "custom":
        digest = hashlib.sha256(json.dumps(snapshots or [], sort_keys=True, default=str).encode()).hexdigest()[:16]
    return f"{selection}|{top_n}|" + ",".join(sorted(addresses)) + "|" + digest


async def _summary_resolve_custom(addresses: list[str], snapshots, feed: list[dict], mode: str) -> tuple[list[tuple[dict, list[dict]]], list[str]]:
    by_addr = {p["address"]: p for p in feed}
    for snap in snapshots or []:
        # FIX-9 / FIX-5: never trusted as-is - valid address required,
        # fields type-checked, score always recomputed, labelled as the user's.
        if isinstance(snap, dict) and _addr_ok(snap.get("address")):
            by_addr.setdefault(snap["address"], _summary_clean_snapshot(snap))
    picked: list[tuple[dict, list[dict]]] = []
    skipped: list[str] = []
    for addr in addresses:
        pool = by_addr.get(addr)
        if pool is None:
            skipped.append(addr)
            continue
        picked.append((pool, [{"category": "custom", "label": "Picked by you"}]))
    return picked, skipped


def _summary_aggregate(coins: list[dict]) -> tuple[dict, dict, dict, list[dict]]:
    def brief(c):
        if c is None:
            return None
        return {
            "name": c["name"],
            "change_24h": c["display"]["change_24h"],
            "volume_24h": c["display"]["volume_24h"],
            "liquidity": c["display"]["liquidity"],
            "score": c["score"],
            "verdict": c["verdict"],
        }

    changes = [c["price_change_24h_pct"] for c in coins if c["price_change_24h_pct"] is not None]
    up = sum(1 for v in changes if v > SUMMARY_FLAT_BAND_PCT)
    down = sum(1 for v in changes if v < -SUMMARY_FLAT_BAND_PCT)
    flat = len(changes) - up - down
    median = statistics.median(changes) if changes else None
    gainers = [c for c in coins if (c["price_change_24h_pct"] or 0) > 0]
    decliners = [c for c in coins if (c["price_change_24h_pct"] or 0) < 0]
    verdicts: dict[str, int] = {}
    for c in coins:
        if c.get("verdict"):
            verdicts[c["verdict"]] = verdicts.get(c["verdict"], 0) + 1
    trend_counts: dict[str, dict[str, int]] = {}
    for rng in SUMMARY_TREND_RANGES:
        counts: dict[str, int] = {}
        for c in coins:
            d = (c["trends"].get(rng) or {}).get("direction") or "unknown"
            counts[d] = counts.get(d, 0) + 1
        trend_counts[rng] = counts
    volume_rising = [c["name"] for c in coins if ((c["trends"].get("24H") or {}).get("volume_shift_pct") or 0) > 50]
    thin = [c["name"] for c in coins if c["liquidity_usd"] is not None and c["liquidity_usd"] < SUMMARY_THIN_LIQUIDITY_USD]
    scores = [c["score"] for c in coins if c.get("score") is not None]
    set_stats = {
        "coin_count": len(coins),
        "up_24h": up,
        "down_24h": down,
        "flat_24h": flat,
        "median_change_24h_pct": None if median is None else round(median, 2),
        "verdicts": verdicts,
        "trend_counts": trend_counts,
        "momentum_24h": {"volume_rising_count": len(volume_rising)},
        "volume_rising_24h": volume_rising,
        "thin_liquidity": thin,
        "biggest_gainer": brief(max(gainers, key=lambda c: c["price_change_24h_pct"])) if gainers else None,
        "biggest_decliner": brief(min(decliners, key=lambda c: c["price_change_24h_pct"])) if decliners else None,
        "top_volume": brief(max(coins, key=lambda c: c["volume_24h_usd"] or 0)) if coins else None,
        "top_liquidity": brief(max(coins, key=lambda c: c["liquidity_usd"] or 0)) if coins else None,
        "top_score": brief(max(coins, key=lambda c: (c.get("score") or 0, c["liquidity_usd"] or 0))) if coins else None,
    }
    display = {
        "median_change_24h": _sm_pct(median),
        "total_volume_24h": _sm_money(sum(c["volume_24h_usd"] or 0 for c in coins)),
        "total_liquidity": _sm_money(sum(c["liquidity_usd"] or 0 for c in coins)),
        "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
    }
    standouts = {
        "biggest_gainer": set_stats["biggest_gainer"],
        "biggest_decliner": set_stats["biggest_decliner"],
        "top_volume": set_stats["top_volume"],
        "top_liquidity": set_stats["top_liquidity"],
        "top_score": set_stats["top_score"],
    }
    watch_outs = [
        {"name": c["name"], "verdict": c.get("verdict"), "signals": c["risk_signals"]}
        for c in coins if c["risk_signals"]
    ]
    return set_stats, display, standouts, watch_outs


async def _summary_stats_pack(selection: str, addresses: list[str], snapshots, started: float, top_n: int = SUMMARY_DEFAULT_TOP) -> dict:
    # v6: depth <= 50 (and custom picks) rank over the default 50-pool feed
    # exactly as before (_scout_feed(50) delegates to _summary_feed()); a
    # deeper Top N ranks over the Scout feed grown to that block
    # (100/150/200), through the same per-limit feed cache + page cache the
    # Scout tab uses - no second fetching path.
    feed_target = _summary_feed_target(selection, top_n)
    deep = feed_target > FEED_TARGET_POOLS
    cache_key = _summary_cache_key(selection, top_n, addresses, snapshots)
    if deep:
        # v6: stats cache first, so repeating a depth inside the TTL never
        # asks CoinGecko again (the feed cache's TTL is the shorter one).
        hit = _SUMMARY_STATS_CACHE.get(cache_key)
        if hit and time.monotonic() - hit[0] < _SUMMARY_CACHE_TTL:
            return dict(hit[1], cached=True)
    feed, mode, exhausted = await _scout_feed(feed_target)
    if deep:
        feed = [dict(p) for p in feed]  # v6: never mutate the cached Scout feed rows
    sem = asyncio.Semaphore(_SUMMARY_OHLCV_CONCURRENCY)
    deadline = started + _SUMMARY_STATS_BUDGET
    if not deep:
        hit = _SUMMARY_STATS_CACHE.get(cache_key)
        if hit and time.monotonic() - hit[0] < _SUMMARY_CACHE_TTL:
            return dict(hit[1], cached=True)

    if selection == "custom":
        picked, skipped = await _summary_resolve_custom(addresses, snapshots, feed, mode)
    else:
        # Ranking needs a 24h change per pool. Live pools carry CoinGecko's
        # price_change_percentage.h24; when no pool has one (sample mode),
        # derive it from 24H candles instead (cheap and deterministic there).
        # v6: never for a deep LIVE feed - that would be up to 200 OHLCV calls.
        derive_change = not deep or mode != "live"
        if feed and derive_change and all(p.get("price_change_24h_pct") is None for p in feed):
            results = await asyncio.gather(
                *(_summary_candles(p["address"], "24H", mode, sem, deadline) for p in feed)
            )
            by_addr = {addr: candles or [] for addr, _, candles in results}
            for p in feed:
                p["price_change_24h_pct"] = _summary_trend(by_addr.get(p["address"], []))["change_pct"]
        picked, skipped = _summary_pick(feed, top_n)

    # OHLCV trends only for the first SUMMARY_TREND_FETCH_MAX picks: a Top 50
    # would otherwise cost 100 CoinGecko calls per request.
    trend_jobs = [
        _summary_candles(pool["address"], rng, mode, sem, deadline)
        for pool, _ in picked[:SUMMARY_TREND_FETCH_MAX] for rng in SUMMARY_TREND_RANGES
    ]
    trend_results = await asyncio.gather(*trend_jobs) if trend_jobs else []
    trends_by_addr: dict[str, dict] = {}
    for addr, rng, candles in trend_results:
        trends_by_addr.setdefault(addr, {})[rng] = _summary_trend(candles) if candles is not None else _summary_trend_not_loaded()
    coins = [
        _summary_coin(pool, reasons, trends_by_addr.get(pool["address"], {}), mode)
        for pool, reasons in picked
    ]
    for i, coin in enumerate(coins):
        for rng in SUMMARY_TREND_RANGES:
            coin["trends"].setdefault(rng, _summary_trend([]) if i < SUMMARY_TREND_FETCH_MAX else _summary_trend_not_loaded())
    set_stats, display, standouts, watch_outs = _summary_aggregate(coins)
    set_stats["display"] = display

    notes = [
        "- Standouts: who is moving and by how much - the biggest 24h gainers and decliners, the 24h volume and liquidity leaders, and the top Scout score.\n",
        "- Trends: direction and momentum across the whole set - how many coins are up, down or flat over 24h and 7D, and where volume picked up in the second half of the 24h window.\n",
        "- Watch-outs: the risk signals present in the set - thin liquidity, one-sided flow, very new pools, large moves on thin liquidity, missing history, sample data.\n",
        f"Trend: close-to-close change over each OHLCV range ({', '.join(SUMMARY_TREND_RANGES)}); within +/-{SUMMARY_FLAT_BAND_PCT:g}% counts as flat. ",
        "Direction: close-to-close change, |change| <= flat band = \"flat\".",
        "24h change: CoinGecko's pool-feed price_change_percentage.h24 where available, otherwise the close-to-close change of 24H OHLCV candles.",
        "Momentum compares the second half of the 24H window with the first.",
        "Summary scores always use all five scoring criteria; the Scout criteria toggles only change the Scout view.",
    ]
    if selection != "custom":
        notes.insert(0, f"Top {top_n} outstanding: round-robin over the biggest 24h gainers and decliners, highest 24h volume, highest liquidity and highest Scout score in the current feed.")
    if len(coins) > SUMMARY_TREND_FETCH_MAX:
        notes.append(f"OHLCV trends are loaded for the first {SUMMARY_TREND_FETCH_MAX} coins only (CoinGecko rate-limit budget); the rest show 'not loaded'.")
    if mode == "sample":
        notes.append("SAMPLE data - CoinGecko was unreachable, so built-in sample pools and synthetic OHLCV are shown.")
    if deep:
        notes.append(f"Ranked over {len(feed)} pools: the Scout feed grown in blocks of {FEED_BLOCK_SIZE} to the {feed_target}-pool block.")
        if exhausted:
            notes.append(
                f"End of available pools: the built-in SAMPLE set has only {len(feed)} pools." if mode == "sample"
                else f"End of available pools: CoinGecko's new and trending pool sources ran out at {len(feed)} pools, below the {feed_target}-pool block."
            )
        if selection == "auto" and mode == "live" and feed and all(p.get("price_change_24h_pct") is None for p in feed):
            notes.append("No pool in this feed carries a 24h price change, so the gainer/decliner rankings are empty (not derived from OHLCV for feeds above 50 pools - rate-limit budget).")

    pack = {
        "selection": selection,
        "top_n": top_n,
        "mode": mode,
        "feed_size": len(feed),  # v6: the effective pool count the rankings were computed over
        "feed_target": feed_target,  # v6: the feed block requested (50/100/150/200), as in /api/scout
        "exhausted": bool(exhausted),  # v6: sources ran dry below feed_target, as in /api/scout
        "flat_band_pct": SUMMARY_FLAT_BAND_PCT,
        "trend_ranges": list(SUMMARY_TREND_RANGES),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "skipped": skipped,
        "notes": notes,
        "coins": coins,
        "set": set_stats,
        "display": display,
        "standouts": standouts,
        "watch_outs": watch_outs,
        "cached": False,
    }
    _cache_set(_SUMMARY_STATS_CACHE, cache_key, (time.monotonic(), pack), _SUMMARY_CACHE_TTL)
    return pack


def _summary_facts(pack: dict) -> dict:
    """The compact, display-formatted facts Gemini may use - nothing else."""
    s = pack.get("set") or {}
    d = pack.get("display") or {}

    def trend_text(t):
        if t and t.get("direction") == "not_loaded":
            return "trend not loaded"
        if not t or t.get("direction") in (None, "unknown"):
            return "no OHLCV history"
        text = f"{t['direction']} {t['display']}"
        if t.get("volume_shift_pct") is not None:
            text += f", volume shift {t['volume_shift_pct']:+.0f}%"
        return text

    return {
        "data_mode": pack.get("mode"),
        "selection": (f"top {pack.get('top_n', SUMMARY_DEFAULT_TOP)} outstanding coins in the Scout feed" if pack.get("selection") == "auto" else "coins picked by the user"),
        "flat_band": f"+/-{pack.get('flat_band_pct', SUMMARY_FLAT_BAND_PCT):g}%",
        "coin_count": s.get("coin_count"),
        "up_24h": s.get("up_24h"),
        "down_24h": s.get("down_24h"),
        "flat_24h": s.get("flat_24h"),
        "median_change_24h": d.get("median_change_24h"),
        "total_volume_24h": d.get("total_volume_24h"),
        "total_liquidity": d.get("total_liquidity"),
        "average_scout_score": d.get("avg_score"),
        "verdict_counts": s.get("verdicts"),
        "trend_counts": s.get("trend_counts"),
        "momentum_24h": s.get("momentum_24h"),
        "volume_rising_in_second_half_of_24h": s.get("volume_rising_24h"),
        "under_50k_liquidity": s.get("thin_liquidity"),
        "coins": [
            {
                "name": c["name"],
                "price": c["display"]["price"],
                "change_24h": c["display"]["change_24h"],
                "volume_24h": c["display"]["volume_24h"],
                "liquidity": c["display"]["liquidity"],
                "age": c["display"]["age"],
                "market_cap": c["display"].get("market_cap"),
                "fdv": c["display"].get("fdv"),
                "verdict": c.get("verdict"),
                "picked_for": [p["label"] for p in c.get("picked_for") or []],
                **{f"trend_{rng}": trend_text(c["trends"].get(rng)) for rng in pack.get("trend_ranges") or []},
            }
            for c in pack.get("coins") or []
        ],
        "standouts": pack.get("standouts"),
        "watch_outs": pack.get("watch_outs"),
    }


def _rules_summary(pack: dict) -> dict:
    """Deterministic Standouts / Trends / Watch-outs from the stats pack."""
    coins = pack.get("coins") or []
    if not coins:
        empty = "No coins were available to summarise."
        return {"standouts": empty, "trends": empty, "watch_outs": empty}
    s = pack.get("set") or {}
    d = pack.get("display") or {}

    parts: list[str] = []
    gainer, decliner = s.get("biggest_gainer"), s.get("biggest_decliner")
    if gainer:
        parts.append(f"{gainer['name']} is the biggest 24h gainer in the set at {gainer['change_24h']}.")
    if decliner:
        parts.append(f"{decliner['name']} is the biggest 24h decliner at {decliner['change_24h']}.")
    if not gainer and not decliner:
        parts.append("No coin in the set has a 24h price change available.")
    leaders: dict[str, list[str]] = {}
    if s.get("top_volume"):
        leaders.setdefault(s["top_volume"]["name"], []).append(f"leads 24h volume ({s['top_volume']['volume_24h']})")
    if s.get("top_liquidity"):
        leaders.setdefault(s["top_liquidity"]["name"], []).append(f"holds the deepest liquidity ({s['top_liquidity']['liquidity']})")
    if s.get("top_score"):
        leaders.setdefault(s["top_score"]["name"], []).append(f"has the highest Scout score ({s['top_score']['score']}, {s['top_score']['verdict']})")
    extra = [name + " " + _summary_names(facts_, limit=len(facts_)) for name, facts_ in leaders.items()]
    if extra:
        parts.append("; ".join(extra) + ".")
    standouts = " ".join(parts)

    trend_bits: list[str] = []
    def _counted(n, singular, plural):
        return f"{n} {singular if n == 1 else plural}"

    trend_bits.append(
        f"{s.get('up_24h', 0)} of {s.get('coin_count', 0)} coins are up over 24h, "
        f"{_counted(s.get('down_24h', 0), 'coin is', 'coins are')} down and "
        f"{_counted(s.get('flat_24h', 0), 'coin is', 'coins are')} flat (within {pack.get('flat_band_pct', SUMMARY_FLAT_BAND_PCT):g}%)"
        + (f", with a median change of {d.get('median_change_24h')}" if d.get("median_change_24h") not in (None, "n/a") else "")
        + "."
    )
    tc7 = (s.get("trend_counts") or {}).get("7D") or {}
    if tc7:
        trend_bits.append(
            f"Over 7D, {tc7.get('up', 0)} are up, {tc7.get('down', 0)} are down, {tc7.get('flat', 0)} are flat and "
            f"{_counted(tc7.get('unknown', 0), 'coin has', 'coins have')} no OHLCV history"
            + (f"; trends were not loaded for {tc7['not_loaded']} more" if tc7.get("not_loaded") else "")
            + "."
        )
    if s.get("volume_rising_24h"):
        trend_bits.append(f"Volume picked up in the second half of the 24h window for {_summary_names(s['volume_rising_24h'])}.")
    trends = " ".join(trend_bits)

    watch: list[str] = []
    for item in pack.get("watch_outs") or []:
        watch.append(f"{item['name']} ({item['verdict']}): " + "; ".join(item["signals"]) + ".")
    v = s.get("verdicts") or {}
    if v.get("Higher risk signals"):
        watch.append(f"{v['Higher risk signals']} of the set show Higher risk signals.")
    if pack.get("mode") == "sample":
        watch.append("All figures in this summary come from SAMPLE data.")
    if not watch:
        watch.append("No major watch-outs in this set: no thin-liquidity, one-sided or brand-new pools among the selected coins.")
    return {"standouts": standouts, "trends": trends, "watch_outs": " ".join(watch)}


# ---------------------------------------------------------------------------
# v3 Summary AI: "why did the price move". The agent investigates the coins
# whose moves most need explaining with three evidence tools - CoinGecko
# Coin Insights, the token's GeckoTerminal category movements and new-pool
# activity around the token. Python fetches and formats every figure; the
# model only chooses what to investigate and phrases the result, which is
# verified (grounding, advice language, hedged causal wording) before use.
# ---------------------------------------------------------------------------
_SUMMARY_FC_TOOLS = [
    {
        "name": "get_category_moves",
        "description": "Category-level movement for one coin: the token's GeckoTerminal/CoinGecko categories and, for each, the category's 24h and 6h trading-volume change and 24h volume (top 50 categories by 24h volume). Use it to see whether a move was category-wide.",
        "parameters": {"type": "OBJECT", "properties": {"coin": {"type": "STRING", "description": "Coin name exactly as in facts.coins[].name"}}, "required": ["coin"]},
    },
    {
        "name": "get_new_pool_activity",
        "description": "New-pool activity around one coin's token: pools found, pools created in the last 24h and their liquidity (new liquidity added), the 1h/6h price change, last-hour and last-6h volume versus the 24h hourly average, and 24h buy/sell counts.",
        "parameters": {"type": "OBJECT", "properties": {"coin": {"type": "STRING", "description": "Coin name exactly as in facts.coins[].name"}}, "required": ["coin"]},
    },
    {
        "name": "get_coin_insights",
        "description": "CoinGecko Coin Insights (CoinGecko's AI-generated insight titles) for one coin from the last 7 days, when the token is listed on CoinGecko and the plan provides them.",
        "parameters": {"type": "OBJECT", "properties": {"coin": {"type": "STRING", "description": "Coin name exactly as in facts.coins[].name"}}, "required": ["coin"]},
    },
]


def _summary_unhedged(text: str) -> list[str]:
    """Sentences that state a cause without hedging ("due to X" instead of
    "likely due to X" / "consistent with X"). Empty list = acceptable."""
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", text or ""):
        if _SUMMARY_CAUSAL_RE.search(sent) and not _SUMMARY_HEDGE_RE.search(sent):
            out.append(sent.strip())
    return out


def _summary_movers(coins: list[dict], limit: int = SUMMARY_EXPLAIN_MAX) -> list[dict]:
    movers = [c for c in coins if c.get("price_change_24h_pct") is not None and abs(c["price_change_24h_pct"]) >= SUMMARY_EXPLAIN_MIN_MOVE_PCT]
    movers.sort(key=lambda c: -abs(c["price_change_24h_pct"]))
    return movers[:limit]


def _summary_find_coin(pack: dict, name) -> dict | None:
    want = str(name or "").strip().lower()
    if not want:
        return None
    coins = pack.get("coins") or []
    for c in coins:
        if (c.get("name") or "").lower() == want:
            return c
    for c in coins:
        if want in (c.get("name") or "").lower():
            return c
    return None


def _ev_pool_activity(coin: dict, context: dict | None, unavailable_reason: str | None = None) -> tuple[dict, dict]:
    """Pure: (display evidence, raw values) for new-pool activity and
    volume/flow shifts. Raw values feed the rule-based inferences only."""
    ev: dict = {"available": True}
    raw: dict = {}
    if context is not None:
        pools = context.get("pools") or []
        fresh = [p for p in pools if p.get("age_hours") is not None and p["age_hours"] < 24]
        ev["pools_found"] = len(pools)
        ev["pools_created_last_24h"] = len(fresh)
        raw["fresh"] = len(fresh)
        if fresh:
            fresh_liq = sum(p.get("liquidity_usd") or 0 for p in fresh)
            ev["newest_pool_age"] = _sm_age(min(p["age_hours"] for p in fresh))
            ev["new_pool_liquidity"] = _sm_money(fresh_liq)
            raw["fresh_liq"] = fresh_liq
        if pools:
            ev["liquidity_all_pools"] = _sm_money(sum(p.get("liquidity_usd") or 0 for p in pools))
    else:
        ev["pools_note"] = unavailable_reason or "token pools not available"
    v24, v1, v6 = coin.get("volume_24h_usd"), coin.get("volume_1h_usd"), coin.get("volume_6h_usd")
    if v24 and v1 is not None:
        r1 = v1 / (v24 / 24)
        ev["volume_1h_vs_24h_hourly_avg"] = f"{r1:.1f}x"
        raw["r1"] = round(r1, 1)
    if v24 and v6 is not None:
        r6 = (v6 / 6) / (v24 / 24)
        ev["volume_6h_vs_24h_hourly_avg"] = f"{r6:.1f}x"
        raw["r6"] = round(r6, 1)
    for key, label in (("price_change_1h_pct", "change_1h"), ("price_change_6h_pct", "change_6h")):
        if coin.get(key) is not None:
            ev[label] = _sm_pct(coin[key])
    txns = coin.get("txns_24h") or {}
    if txns.get("buys") is not None and txns.get("sells") is not None:
        ev["buys_24h"], ev["sells_24h"] = txns["buys"], txns["sells"]
        raw["buys"], raw["sells"] = txns["buys"], txns["sells"]
    ev["liquidity_history"] = "not available - CoinGecko pool data gives current reserves only, so outflows cannot be measured; new-pool liquidity is the inflow evidence"
    return ev, raw


def _ev_categories(context: dict | None, cat_map: dict | None, unavailable_reason: str | None = None) -> tuple[dict, list]:
    if context is None:
        return {"available": False, "reason": unavailable_reason or "token categories not available"}, []
    names = context.get("categories") or []
    ids = context.get("gt_category_ids") or []
    if not ids and not names:
        return {"available": False, "reason": "CoinGecko lists no categories for this token"}, []
    if not cat_map:
        return {"available": False, "categories": names, "reason": "category movement data unavailable on this CoinGecko plan or right now"}, []
    matched, unmatched, raw = [], [], []
    for i, cid in enumerate(ids):
        c = cat_map.get(cid)
        if c is None:
            unmatched.append(names[i] if i < len(names) else cid)
            continue
        matched.append({
            "name": c["name"],
            "volume_change_24h": _sm_pct(c.get("volume_change_24h_pct")),
            "volume_change_6h": _sm_pct(c.get("volume_change_6h_pct")),
            "volume_24h": _sm_money(c.get("h24_volume_usd")),
        })
        raw.append((c["name"], c.get("volume_change_24h_pct")))
    ev = {"available": bool(matched), "categories": matched}
    if unmatched:
        ev["not_in_top_categories"] = unmatched
    if not matched:
        ev["reason"] = "none of the token's categories are among the top 50 categories by 24h volume"
    return ev, raw


def _summary_inferences(coin: dict, pool_raw: dict, cat_raw: list, insights: list) -> list[str]:
    """Rule-based, hedged explanations of one coin's 24h move. Every figure
    comes from the evidence display strings, so the text stays grounded."""
    chg = coin.get("price_change_24h_pct") or 0
    up = chg > 0
    disp = coin.get("display") or {}
    out: list[str] = []
    for name, v24 in cat_raw:
        if v24 is None:
            continue
        if v24 >= 25 and up:
            out.append(f"The rise coincides with higher trading activity in its {name} category (24h category volume {_sm_pct(v24)}), consistent with a category-wide move.")
        elif v24 <= -25 and not up:
            out.append(f"The decline coincides with cooling activity in its {name} category (24h category volume {_sm_pct(v24)}), consistent with a category-wide pullback.")
        elif v24 <= -25 and up:
            out.append(f"Its {name} category saw lower 24h volume ({_sm_pct(v24)}), so the rise appears token-specific rather than category-wide.")
    if pool_raw.get("fresh"):
        liq = f", adding {_sm_money(pool_raw['fresh_liq'])} of liquidity" if pool_raw.get("fresh_liq") else ""
        out.append(f"{pool_raw['fresh']} new pool(s) for the token opened in the last 24h{liq}; the move is consistent with fresh-pool launch activity.")
    r1 = pool_raw.get("r1")
    if r1 is not None and r1 >= 2:
        out.append(f"Last-hour volume is {r1:.1f}x the 24h hourly average, suggesting the move is likely driven by recent order flow.")
    elif r1 is not None and r1 <= 0.5:
        out.append(f"Last-hour volume is only {r1:.1f}x the 24h hourly average, so the move appears to have happened earlier in the window.")
    b, sl = pool_raw.get("buys"), pool_raw.get("sells")
    if b is not None and sl is not None and (b + sl) >= 20:
        if up and b >= 1.5 * max(sl, 1):
            out.append(f"Buys outnumber sells ({b} vs {sl} in 24h), consistent with demand-led trading.")
        elif not up and sl >= 1.5 * max(b, 1):
            out.append(f"Sells outnumber buys ({sl} vs {b} in 24h), consistent with distribution by holders.")
    liq = coin.get("liquidity_usd")
    if liq is not None and liq < SUMMARY_THIN_LIQUIDITY_USD and abs(chg) >= 20:
        out.append(f"With {disp.get('liquidity', 'n/a')} of liquidity, small trades can move price sharply, so thin liquidity likely amplified the move.")
    for ins in insights[:1]:
        out.append(f"A CoinGecko insight posted {ins.get('posted', 'recently')} reports \u201c{ins['title']}\u201d; it may be related, but TailLens cannot confirm a causal link.")
    if not out:
        out.append("No category, new-pool, volume or insight evidence explains the move; it may reflect order flow specific to this pool.")
    return out


_INFLIGHT_SUMMARY: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[tuple, asyncio.Task]] = weakref.WeakKeyDictionary()


async def _dedup_summary(key: tuple, fn):
    """Coalesce concurrent in-flight lookups for the same cache key on this loop."""
    loop = asyncio.get_running_loop()
    inflight = _INFLIGHT_SUMMARY.setdefault(loop, {})
    task = inflight.get(key)
    if task is None:
        async def _run():
            try:
                return await fn()
            finally:
                inflight.pop(key, None)
        task = asyncio.create_task(_run())
        inflight[key] = task
    return await asyncio.shield(task)


async def _summary_context(coin: dict, ctx: dict) -> tuple[dict | None, str | None]:
    if ctx["mode"] != "live":
        return None, "not queried in SAMPLE mode"
    tok = coin.get("token_address")
    if not tok or not _addr_ok(tok):  # FIX-5
        return None, "token address unknown"
    key = ("ctx", tok)
    hit = _SUMMARY_CONTEXT_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < _SUMMARY_CONTEXT_TTL:
        return hit[1], None

    async def _fetch():
        try:
            data = await fetch_token_move_context_live(tok)
        except Exception as exc:
            return None, f"token info unavailable ({type(exc).__name__})"
        _cache_set(_SUMMARY_CONTEXT_CACHE, key, (time.monotonic(), data), _SUMMARY_CONTEXT_TTL)
        return data, None

    return await _dedup_summary(key, _fetch)


async def _summary_category_map(ctx: dict) -> dict | None:
    if ctx["mode"] != "live":
        return None
    key = ("cats",)
    hit = _SUMMARY_CONTEXT_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < _SUMMARY_CONTEXT_TTL * 2:
        return hit[1]

    async def _fetch():
        try:
            data = await fetch_onchain_categories_live()
        except Exception:
            return None
        _cache_set(_SUMMARY_CONTEXT_CACHE, key, (time.monotonic(), data), _SUMMARY_CONTEXT_TTL * 2)
        return data

    return await _dedup_summary(key, _fetch)


async def _summary_insights(context: dict | None, reason: str | None) -> dict:
    if context is None:
        return {"available": False, "reason": reason or "token info not available"}
    coin_id = context.get("coingecko_coin_id")
    if not coin_id:
        return {"available": False, "reason": "token is not listed on CoinGecko (no coin id), so no Coin Insights exist"}
    hit = _SUMMARY_CONTEXT_CACHE.get(("ins", coin_id))
    if hit and time.monotonic() - hit[0] < _SUMMARY_CONTEXT_TTL * 2:
        items = hit[1]
    else:
        try:
            items = await fetch_coin_insights_live(coin_id)
        except Exception:
            return {"available": False, "reason": "Coin Insights unavailable on this CoinGecko plan or right now"}
        _cache_set(_SUMMARY_CONTEXT_CACHE, ("ins", coin_id), (time.monotonic(), items), _SUMMARY_CONTEXT_TTL * 2)
    if not items:
        return {"available": False, "reason": "no CoinGecko insights in the last 7 days"}
    return {"available": True, "insights": [{"title": i["title"], "posted": (i.get("posted_at") or "")[:10]} for i in items]}


async def _summary_tool(name: str, args: dict, pack: dict, ctx: dict) -> tuple[dict, dict]:
    """Execute one evidence tool for one coin (shared by the function-calling
    loop and the deterministic pipeline). Results land in ctx['evidence']."""
    coin = _summary_find_coin(pack, (args or {}).get("coin"))
    if coin is None:
        return {"tool": name, "status": "unavailable", "detail": "unknown coin"}, {"available": False, "reason": "unknown coin name - use a name from facts.coins"}
    key = coin["address"]
    if key not in ctx["evidence"] and len(ctx["evidence"]) >= SUMMARY_EXPLAIN_MAX:
        return {"tool": f"{name} ({coin['name']})", "status": "unavailable", "detail": "investigation budget reached"}, {"available": False, "reason": f"investigation budget reached ({SUMMARY_EXPLAIN_MAX} coins)"}
    slot = ctx["evidence"].setdefault(key, {"coin": coin})
    context, reason = await _summary_context(coin, ctx)
    if name == "get_category_moves":
        cat_map = await _summary_category_map(ctx) if context is not None else None
        result, slot["cat_raw"] = _ev_categories(context, cat_map, reason)
        slot["categories"] = result
    elif name == "get_new_pool_activity":
        result, slot["pool_raw"] = _ev_pool_activity(coin, context, reason)
        slot["pool_activity"] = result
    elif name == "get_coin_insights":
        result = await _summary_insights(context, reason)
        slot["insights"] = result
    else:
        return {"tool": name or "unknown_tool", "status": "unavailable", "detail": "Unknown tool"}, {"available": False, "reason": "unknown tool"}
    status = "ok" if result.get("available") else ("sample" if ctx["mode"] != "live" else "unavailable")
    return {"tool": f"{name} ({coin['name']})", "status": status, "detail": "CoinGecko API" if status == "ok" else (result.get("reason") or result.get("pools_note") or "")}, result


def _summary_evidence_items(ctx: dict) -> list[dict]:
    """Evidence per investigated coin: display-only (safe to put in facts)
    plus the rule-based hedged inferences shown when Gemini is unavailable."""
    items = []
    for slot in ctx["evidence"].values():
        coin = slot["coin"]
        ins = (slot.get("insights") or {}).get("insights") or []
        item = {
            "coin": coin["name"],
            "change_24h": coin["display"]["change_24h"],
            "new_pool_activity": slot.get("pool_activity"),
            "category_moves": slot.get("categories"),
            "coin_insights": slot.get("insights"),
        }
        item["inferences"] = _summary_inferences(coin, slot.get("pool_raw") or {}, slot.get("cat_raw") or [], ins)
        items.append(item)
    return items


def _rules_drivers(items: list[dict], mode: str, movers: int = 0) -> str:
    if not items:
        if movers:
            return "The price-move investigation could not run inside the request time budget, so no driver analysis is available for this brief."
        return f"No coin in this set moved by {SUMMARY_EXPLAIN_MIN_MOVE_PCT:g}% or more over 24h, so no price-move investigation was needed."
    parts = [f"{it['coin']} ({it['change_24h']} over 24h): " + " ".join(it["inferences"]) for it in items]
    tail = " These are evidence-based inferences from CoinGecko data, not confirmed causes."
    if mode == "sample":
        tail += " SAMPLE mode: categories, new pools and CoinGecko insights were not queried."
    return " ".join(parts) + tail


def _summary_drop_unfetched(ctx: dict) -> None:
    """FIX-7: drop coins whose evidence was never fetched (cancelled by a
    timeout), so they are reported as 'not investigated in time', not as
    'no evidence explains the move'."""
    for key in [k for k, s in ctx["evidence"].items() if not any(f in s for f in ("categories", "pool_activity", "insights"))]:
        ctx["evidence"].pop(key, None)


async def _summary_gather_evidence(pack: dict, ctx: dict, timeout: float) -> None:
    """Deterministic pipeline: investigate the biggest movers with all three
    tools in parallel (used without Gemini, or when the agent loop fails)."""
    movers = [c for c in _summary_movers(pack.get("coins") or []) if c["address"] not in ctx["evidence"]]
    movers = movers[: max(0, SUMMARY_EXPLAIN_MAX - len(ctx["evidence"]))]
    jobs = [_summary_tool(t["name"], {"coin": c["name"]}, pack, ctx) for c in movers for t in _SUMMARY_FC_TOOLS]
    if not jobs:
        return
    try:
        results = await asyncio.wait_for(asyncio.gather(*jobs, return_exceptions=True), timeout=max(1.0, timeout))
    except asyncio.TimeoutError:
        ctx["steps"].append({"tool": "price-move evidence", "status": "unavailable", "detail": "evidence gathering hit its time budget"})
        _summary_drop_unfetched(ctx)  # FIX-7
        return
    for r in results:
        if isinstance(r, tuple):
            ctx["steps"].append(r[0])


def _summary_facts_with_evidence(pack: dict, ctx: dict) -> dict:
    facts = _summary_facts(pack)
    facts["price_move_rule"] = f"coins moving {SUMMARY_EXPLAIN_MIN_MOVE_PCT:g}% or more over 24h are investigated, at most {SUMMARY_EXPLAIN_MAX}"
    facts["price_move_evidence"] = [{k: v for k, v in it.items() if k != "inferences"} for it in _summary_evidence_items(ctx)]
    return facts


_SUMMARY_WRITING_RULES = (
    "Write exactly four short paragraphs, each on its own line, starting with 'Standouts:', 'Trends:', 'Watch-outs:' and 'Drivers:'. "
    "In Drivers, explain why the investigated coins' prices moved using ONLY price_move_evidence (category volume changes, new pools and "
    "their liquidity, recent volume versus the 24h average, 24h buys and sells counts, CoinGecko insight titles). Phrase every explanation "
    "as an evidence-based inference ('consistent with', 'likely driven by', 'coincides with') and never state a cause as certain fact; say "
    "plainly when evidence is missing or unavailable. Rules: copy figures exactly as written in the facts (for example '+12.4%' or '$1.25M'); "
    "never calculate, re-round, estimate or invent a number, and leave out any figure that is not in the facts. Neutral research language "
    "only: no investment advice, no price predictions, and refer to trading flow only as counts of 'buys' and 'sells'. Plain text only - "
    "no markdown, no bullet points."
)


async def _gemini_summary(facts: dict) -> tuple:
    prompt = (
        "You are the TailLens AI summary step. Summarise the selected coins using ONLY the figures in the JSON facts below. "
        + _SUMMARY_WRITING_RULES + "\n\nFACTS:\n" + json.dumps(facts, ensure_ascii=False)
    )
    return await _gemini_generate(prompt)


async def _summary_fc(pack: dict, ctx: dict) -> str:
    """Gemini function-calling loop: the model reads the stats pack, decides
    which coins' moves need explaining and which evidence tools to call
    (max SUMMARY_EXPLAIN_MAX coins, 4 rounds), then writes the brief.
    Raises _FCUnavailable on any failure so the caller can fall back."""
    brief = (
        "You are TailLens's Summary agent. Below are the computed stats for the selected Solana coins. First decide which coins' "
        f"24h price moves most need explaining (at most {SUMMARY_EXPLAIN_MAX}; prefer the largest moves and moves on thin liquidity) and "
        "investigate them with the tools - choose per coin which evidence is worth fetching (CoinGecko insights, category moves, new-pool "
        "activity); independent calls may go in one turn. Then write the brief. " + _SUMMARY_WRITING_RULES
        + "\n\nSTATS FACTS:\n" + json.dumps(_summary_facts(pack), ensure_ascii=False)
    )
    contents = [{"role": "user", "parts": [{"text": brief}]}]
    for _round in range(4):
        content, model, err = await _gemini_fc_call(contents, _SUMMARY_FC_TOOLS)
        if content is None:
            raise _FCUnavailable(err or "Gemini call failed")
        ctx["model"] = model
        contents.append(content)
        parts = content.get("parts") or []
        calls = [p["functionCall"] for p in parts if isinstance(p, dict) and "functionCall" in p]
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not calls:
            if not text:
                raise _FCUnavailable("empty final answer")
            return text
        executed = await asyncio.gather(*[_summary_tool(c.get("name") or "", c.get("args") or {}, pack, ctx) for c in calls])
        responses = []
        for call, (step, result) in zip(calls, executed):
            ctx["steps"].append(step)
            responses.append({"functionResponse": {"name": call.get("name") or "", "response": {"result": result}}})
        contents.append({"role": "user", "parts": responses})
    raise _FCUnavailable("model did not finish within the round limit")


def _summary_check_draft(text: str, facts: dict) -> tuple[dict | None, str | None, str | None]:
    """Verify a Gemini draft: structure, grounding, advice language and
    hedged causal wording. Returns (sections, drivers_text_or_None, note)."""
    parsed = _summary_sections(text)
    if parsed is None:
        return None, None, "Gemini's draft did not follow the Standouts / Trends / Watch-outs structure"
    ungrounded = _summary_ungrounded(text, facts)
    if ungrounded:
        return None, None, "Gemini's draft quoted figures not in the stats pack (" + ", ".join(ungrounded[:4]) + ")"
    if _SUMMARY_ADVICE_RE.search(text):
        return None, None, "Gemini's draft used advice or prediction language"
    drivers = parsed.pop("drivers", None)
    note = None
    if drivers:
        bad = _summary_unhedged(drivers)
        if bad or not _SUMMARY_HEDGE_RE.search(drivers):
            drivers, note = None, "Gemini's price-driver paragraph stated causes as fact, so the rule-based driver analysis is shown"
    return parsed, drivers, note


@app.post("/api/summary")
async def api_summary(payload: dict, request: Request):
    want_ai = bool(payload.get("ai"))
    limited = _ai_rate_check(request) if want_ai else _summary_stats_rate_check(request)
    if limited is not None:
        return limited
    selection = payload.get("selection") or "auto"
    if selection not in ("auto", "custom"):
        return JSONResponse({"error": "selection must be 'auto' or 'custom'."}, status_code=400)
    # v6: Top outstanding grows past 50 in feed blocks; custom picks unchanged
    top_n = _summary_depth(payload.get("top_n")) if selection == "auto" else _summary_top_n(payload.get("top_n"))
    if top_n is None:
        cap = SUMMARY_MAX_DEPTH if selection == "auto" else SUMMARY_MAX_COINS
        return JSONResponse({"error": f"top_n must be a whole number between 1 and {cap}."}, status_code=400)
    addresses: list[str] = []
    if selection == "custom":
        raw_addresses = payload.get("addresses")
        if not isinstance(raw_addresses, list) or not raw_addresses:
            return JSONResponse({"error": "Custom selection needs a non-empty 'addresses' list."}, status_code=400)
        addresses = [a for a in raw_addresses if isinstance(a, str)][:SUMMARY_MAX_COINS]
    snapshots = payload.get("pools") if isinstance(payload.get("pools"), list) else []
    cache_key = _summary_cache_key(selection, top_n, addresses, snapshots)

    if want_ai:
        hit = _SUMMARY_TEXT_CACHE.get(cache_key)
        if hit and time.monotonic() - hit[0] < _SUMMARY_CACHE_TTL:
            return JSONResponse(dict(hit[1]))

    started = time.monotonic()
    try:
        # FIX-3b: the stats step is bounded inside the 60s function limit
        pack = await asyncio.wait_for(_summary_stats_pack(selection, addresses, snapshots, started, top_n),
                                      timeout=_SUMMARY_STATS_BUDGET + 12)
    except asyncio.TimeoutError:
        return JSONResponse({"error": "Summary stats did not finish inside the request time budget - please retry."}, status_code=504)
    except Exception as exc:  # honest failure, never a fabricated pack
        return JSONResponse({"error": f"Summary stats failed: {type(exc).__name__}: {exc}"}, status_code=500)
    if not want_ai:
        return JSONResponse({"stats": pack, "summary": None})

    deadline = started + _SUMMARY_DEADLINE
    ctx = {"mode": pack.get("mode"), "evidence": {}, "steps": [], "model": None}
    sections, drivers, model, note, agent_mode, text = None, None, None, None, "pipeline", None
    if not pack["coins"]:
        note = "no coins to summarise"
    elif os.environ.get("GEMINI_API_KEY") and deadline - time.monotonic() > 20:
        agent_mode = "function-calling"
        ctx["steps"].append({"tool": "agent_planning (Gemini function calling)", "status": "ok", "detail": "The model picks which price moves to investigate and which evidence to fetch; Python fetches and formats every figure"})
        try:
            fc_budget = max(5.0, deadline - time.monotonic() - 10)
            with _gemini_budget(fc_budget):
                text = await asyncio.wait_for(_summary_fc(pack, ctx), timeout=fc_budget)
        except (asyncio.TimeoutError, _FCUnavailable) as exc:
            agent_mode = "pipeline"
            _summary_drop_unfetched(ctx)  # FIX-7
            ctx["steps"].append({"tool": "agent_planning (Gemini function calling)", "status": "unavailable", "detail": f"Loop unavailable ({str(exc)[:120] or 'timeout'}) - deterministic pipeline used"})
            text = None
    if pack["coins"] and text is None:
        await _summary_gather_evidence(pack, ctx, min(10.0, deadline - time.monotonic() - 4))
    facts = _summary_facts_with_evidence(pack, ctx)
    if pack["coins"] and text is None and note is None:
        remaining = deadline - time.monotonic() - 2
        if time.monotonic() - started > _SUMMARY_GEMINI_CUTOFF or remaining < 5:
            note = "Gemini skipped to stay inside the request deadline"
        else:
            try:  # FIX-3c: bounded by the time actually left
                with _gemini_budget(remaining):
                    text, model_or_err = await asyncio.wait_for(_gemini_summary(facts), timeout=remaining)
            except asyncio.TimeoutError:
                text, model_or_err = None, "timed out inside the request deadline"
            if text is None:
                note = f"Gemini unavailable ({model_or_err})"
            else:
                ctx["model"] = model_or_err
    if text is not None:
        sections, drivers, note = _summary_check_draft(text, facts)
        if sections is not None:
            model = ctx["model"]
    source = "gemini" if sections else "rules"
    if not sections:
        sections = _rules_summary(pack)
        drivers = None
    if drivers is None and not ctx["evidence"] and pack["coins"] and deadline - time.monotonic() > 6:
        # the agent loop finished without investigating anything usable:
        # the rule-based driver analysis still covers the biggest movers
        await _summary_gather_evidence(pack, ctx, min(8.0, deadline - time.monotonic() - 4))
        facts = _summary_facts_with_evidence(pack, ctx)
    items = _summary_evidence_items(ctx)
    drivers_source = "gemini" if drivers else "rules"
    if not drivers:
        drivers = _rules_drivers(items, pack.get("mode"), len(_summary_movers(pack.get("coins") or [])))
    body = {
        "stats": pack,
        "summary": {
            "source": source,
            "summary_mode": "gemini" if source == "gemini" else "rule-based",
            "model": model,
            "note": note,
            "sections": sections,
            "drivers": {"source": drivers_source, "text": drivers, "items": items},
            "text": _summary_text(sections) + "\nDrivers: " + drivers,
            "facts": facts,
            "steps": ctx["steps"],
            "agent_mode": agent_mode,
            "generated_at": _now_iso(),
            "cached": False,
        },
    }
    _cache_set(_SUMMARY_TEXT_CACHE, cache_key, (time.monotonic(), body), _SUMMARY_CACHE_TTL)
    return JSONResponse(body)


def _summary_top_n(raw) -> int | None:
    """Validate the requested Top N: default 10, clamp to 1..SUMMARY_MAX_COINS,
    reject non-integers (None = invalid)."""
    if raw is None or raw == "":
        return SUMMARY_DEFAULT_TOP
    if isinstance(raw, bool):
        return None
    if isinstance(raw, float):
        if raw != int(raw):
            return None
        raw = int(raw)
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return max(1, min(SUMMARY_MAX_COINS, n))


def _summary_depth(raw) -> int | None:
    """v6: the Summary depth (Top N) for selection='auto'. Same validation as
    _summary_top_n (None = invalid -> 400); 1..50 behave exactly as before,
    a value above 50 rounds UP to the next Scout feed block (100/150/200)
    and clamps at SUMMARY_MAX_DEPTH - the same rule as /api/scout?limit=."""
    top_n = _summary_top_n(raw)
    if top_n is None or top_n < SUMMARY_MAX_COINS:
        return top_n
    n = int(raw) if isinstance(raw, (int, float)) else int(str(raw).strip())
    return _scout_limit(n) if n > FEED_TARGET_POOLS else top_n


def _summary_feed_target(selection: str, top_n: int) -> int:
    """v6: how many feed pools the Summary ranks over. Custom picks and any
    depth <= 50 use the default 50-pool feed; a deeper Top N (already a
    block, from _summary_depth) uses the Scout feed of that size."""
    if selection != "auto" or top_n <= FEED_TARGET_POOLS:
        return FEED_TARGET_POOLS
    return _scout_limit(top_n)

# ---------------------------------------------------------------------------
# v4 SENTINEL - watchlist monitoring. One check pass per watched token reads
# NEW CoinGecko endpoints (pool state, liquidity events, token trades, holder
# history, simple token price) plus top holders and the direct Solana RPC
# authority read, returns one labelled snapshot, and a PURE diff function
# turns (baseline, last, current) snapshots into alert events. Gemini writes a
# short briefing from the fired events only; otherwise a labelled rule-based
# list is returned. Sentinel v1 monitors while the page is open - the browser
# schedules the checks; nothing here runs in the background.
# ---------------------------------------------------------------------------
SENTINEL_LIQ_DROP_PCT = 20.0            # main-pool liquidity drop since last check -> warning
SENTINEL_LIQ_DROP_CRITICAL_PCT = 40.0   # ... -> critical
SENTINEL_REMOVE_EVENT_SHARE_PCT = 15.0  # one remove-liquidity event vs current pool liquidity -> warning
SENTINEL_PRICE_MOVE_PCT = 25.0          # |price move| since last check -> warning
SENTINEL_TOP10_RISE_PP = 5.0            # top-10 holder share up (percentage points) vs baseline -> warning
SENTINEL_HOLDER_DROP_PCT = 10.0         # holder count down vs baseline -> warning
SENTINEL_SELL_SHARE_PCT = 70.0          # sells' share of recent-trade USD volume -> info (evidence only)
SENTINEL_SELL_WINDOW = 20               # ... over the last N trades
SENTINEL_SELL_MIN_TRADES = 5            # fewer trades than this = not enough flow to judge
SENTINEL_TOP_HOLDERS_N = 10
SENTINEL_INTERVALS_MIN = (5, 15, 30)
SENTINEL_MAX_WATCH = 20
SENTINEL_MAX_ALERTS = 50
SENTINEL_NOTE = "Sentinel v1 monitors while this page is open."
SENTINEL_SEVERITIES = ("info", "warning", "critical")
_SENTINEL_SECTION_TIMEOUT = 15.0
_SENTINEL_CHECK_CACHE: dict = {}
_SENTINEL_CHECK_TTL = 20.0
_SENTINEL_CHECK_RATE: dict = {}
_SENTINEL_CHECK_RATE_MAX = 120          # per IP per _AI_RATE_WINDOW (20 tokens x a few manual checks)
_SENTINEL_EXPLAIN_CACHE: dict = {}
_SENTINEL_EXPLAIN_TTL = 600.0
_SENTINEL_ADVICE_RE = re.compile(
    r"\b(buy now|sell now|should (buy|sell)|consider (buying|selling)|invest|investing|investment|recommend\w*|"
    r"price target|guaranteed|will (rise|fall|reach|moon|pump|dump|recover|crash))\b",
    re.I,
)
_SENTINEL_ACCUSE_RE = re.compile(
    r"\b(rug ?pull\w*|rugged|scam\w*|fraud\w*|manipulat\w*|pump[- ]and[- ]dump|insider\w*|exit scam|honeypot|"
    r"wash[- ]trad\w*|dumping|dumped|dumpers?)\b",
    re.I,
)

SENTINEL_RULES = [
    {"id": "liquidity_drop", "title": "Liquidity drop", "severity": "warning",
     "threshold": f"liquidity down >= {SENTINEL_LIQ_DROP_PCT:g}% since last check, or one remove-liquidity event >= "
                  f"{SENTINEL_REMOVE_EVENT_SHARE_PCT:g}% of current pool liquidity (critical at >= {SENTINEL_LIQ_DROP_CRITICAL_PCT:g}% drop)",
     "compares": "last check", "endpoints": ["pool_state", "pool_liquidity_events"]},
    {"id": "price_move", "title": "Price move", "severity": "warning",
     "threshold": f"price up or down >= {SENTINEL_PRICE_MOVE_PCT:g}% since last check",
     "compares": "last check", "endpoints": ["token_price_simple", "pool_state"]},
    {"id": "top10_concentration", "title": "Holder concentration up", "severity": "warning",
     "threshold": f"top-{SENTINEL_TOP_HOLDERS_N} holder share up >= {SENTINEL_TOP10_RISE_PP:g} percentage points",
     "compares": "baseline (fires once when crossed)", "endpoints": ["top_holders"]},
    {"id": "holder_drop", "title": "Holder count down", "severity": "warning",
     "threshold": f"holder count down >= {SENTINEL_HOLDER_DROP_PCT:g}%",
     "compares": "baseline (fires once when crossed)", "endpoints": ["token_holders_chart"]},
    {"id": "authority_change", "title": "Mint/freeze authority changed", "severity": "critical",
     "threshold": "mint or freeze authority differs from the last check (from the baseline when the last check is unavailable)",
     "compares": "last check (fires on each change, including a return to the baseline value)", "endpoints": ["Solana RPC getAccountInfo"]},
    {"id": "sell_pressure", "title": "Recent trades skew to sells", "severity": "info",
     "threshold": f"sells >= {SENTINEL_SELL_SHARE_PCT:g}% of the last {SENTINEL_SELL_WINDOW} trades' USD volume",
     "compares": "now (fires once when crossed)", "endpoints": ["token_trades"]},
]
SENTINEL_RULE_IDS = tuple(r["id"] for r in SENTINEL_RULES)
_SENTINEL_RULE_TITLES = {r["id"]: r["title"] for r in SENTINEL_RULES}


def _sentinel_rate_check(request: Request) -> JSONResponse | None:
    ip = _client_ip(request)
    now = time.monotonic()
    hits = [t for t in _SENTINEL_CHECK_RATE.get(ip, []) if now - t < _AI_RATE_WINDOW]
    if len(hits) >= _SENTINEL_CHECK_RATE_MAX:
        return JSONResponse({"error": "Too many Sentinel checks from this address - please wait a few minutes."}, status_code=429)
    hits.append(now)
    if ip not in _SENTINEL_CHECK_RATE:
        _rate_prune(_SENTINEL_CHECK_RATE, now, _AI_RATE_WINDOW)
    _SENTINEL_CHECK_RATE[ip] = hits
    return None


def _sentinel_reason(exc: BaseException) -> str:
    """Short, honest failure label. FIX-14 style: never echo exception text
    (it can carry an RPC URL or key)."""
    if isinstance(exc, asyncio.TimeoutError):
        return "timed out"
    if isinstance(exc, CoinGeckoError):
        status = getattr(exc, "status", None)
        if status == 404:
            return "no data from CoinGecko for this address (HTTP 404)"
        if status in (401, 403):
            return f"not available on this CoinGecko plan (HTTP {status})"
        if status == 429:
            return "CoinGecko rate limit reached (HTTP 429)"
        return f"CoinGecko unavailable (HTTP {status})" if status else "CoinGecko network or response error"
    if isinstance(exc, SolanaRPCError):
        return "Solana RPC read failed"
    return f"failed ({type(exc).__name__})"


def _sn_finite(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def _sentinel_trades_summary(trades: list[dict], window: int = SENTINEL_SELL_WINDOW) -> dict:
    """Pure: buy/sell split of the newest ``window`` trades (by count and USD volume)."""
    recent = [t for t in (trades or []) if isinstance(t, dict)][:window]
    buys = [t for t in recent if t.get("kind") == "buy"]
    sells = [t for t in recent if t.get("kind") == "sell"]
    buy_vol = round(sum(_sn_finite(t.get("volume_usd")) or 0.0 for t in buys), 2)
    sell_vol = round(sum(_sn_finite(t.get("volume_usd")) or 0.0 for t in sells), 2)
    total = buy_vol + sell_vol
    times = [t.get("time") for t in recent if t.get("time")]
    return {
        "count": len(recent),
        "window": window,
        "buy_count": len(buys),
        "sell_count": len(sells),
        "buy_volume_usd": buy_vol,
        "sell_volume_usd": sell_vol,
        "sell_share_pct": round(sell_vol / total * 100.0, 2) if total > 0 else None,
        "newest_trade_at": max(times) if times else None,
        "oldest_trade_at": min(times) if times else None,
    }


async def _sn_guard(coro):
    """Run one section fetch under the per-section timeout; failures come back
    as exceptions (never raised) so one source can't fail the whole pass."""
    try:
        return await asyncio.wait_for(coro, timeout=_SENTINEL_SECTION_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - every failure becomes "unavailable"
        return exc


async def _sentinel_snapshot(address: str) -> dict:
    """One Sentinel check pass for one token: resolve the main pool, then read
    every section in parallel. Every section carries endpoint + source +
    available; a failed section is unavailable, never fabricated."""
    checked_at = _now_iso()
    paths = sentinel_paths(address)
    pools_or_exc = await _sn_guard(fetch_token_pools_live(address))
    mode = "live"
    pools: list[dict] = []
    pools_reason = None
    if isinstance(pools_or_exc, Exception):
        sample_pools = get_sample_pools_for_token(address)
        if get_sample_token(address) is not None and sample_pools:
            mode, pools = "sample", sample_pools
        else:
            pools_reason = _sentinel_reason(pools_or_exc)
    else:
        pools = pools_or_exc
    main_pool = max(pools, key=lambda p: p.get("liquidity_usd") or 0, default=None)
    pool_addr = main_pool.get("address") if main_pool else None
    if pool_addr in (None, "n/a"):
        pool_addr = None
    paths = sentinel_paths(address, pool_addr)
    no_pool = f"main pool could not be resolved ({pools_reason or 'no pool found'})"

    sections: dict[str, dict] = {}
    if mode == "sample":
        tag = SAMPLE_SOURCE_TAG
        not_sample = "not queried in SAMPLE mode"
        state = get_sample_pool_state(pool_addr) if pool_addr else None
        events = get_sample_liquidity_events(pool_addr) if pool_addr else None
        results = {
            "pool_state": state or CoinGeckoError("no SAMPLE fixture", status=404),
            "pool_liquidity_events": events or CoinGeckoError("no SAMPLE fixture", status=404),
            "token_trades": get_sample_token_trades(address) or CoinGeckoError("no SAMPLE fixture", status=404),
            "token_holders_chart": get_sample_holders_chart(address) or CoinGeckoError("no SAMPLE fixture", status=404),
            "token_price_simple": get_sample_token_price([address]) or CoinGeckoError("no SAMPLE fixture", status=404),
        }
        sections["top_holders"] = sentinel_unavailable("top_holders", tag, not_sample)
        sections["authorities"] = sentinel_unavailable("Solana RPC getAccountInfo", tag, not_sample)
    else:
        jobs = {
            "token_trades": fetch_token_trades_live(address),
            "token_holders_chart": fetch_token_holders_chart_live(address),
            "token_price_simple": fetch_token_price_simple_live([address]),
            "top_holders": fetch_top_holders_live(address),
            "authorities": fetch_mint_info_rpc(address),
        }
        if pool_addr:
            jobs["pool_state"] = fetch_pool_state_live(pool_addr)
            jobs["pool_liquidity_events"] = fetch_pool_liquidity_events_live(pool_addr)
        done = await asyncio.gather(*(_sn_guard(c) for c in jobs.values()))
        results = dict(zip(jobs.keys(), done))
        tag = None

    def src(key: str) -> str | None:
        return tag or paths.get(key)

    # -- main pool liquidity (pool_state)
    r = results.get("pool_state")
    pool_state = None
    if not pool_addr:
        sections["liquidity"] = sentinel_unavailable("pool_state", None, no_pool)
    elif isinstance(r, Exception) or r is None:
        sections["liquidity"] = sentinel_unavailable("pool_state", src("pool_state"), _sentinel_reason(r) if r else "no data")
    else:
        pool_state = r.get("pool") or {}
        liq = _sn_finite(pool_state.get("liquidity_usd"))
        sections["liquidity"] = (
            {"available": True, "endpoint": "pool_state", "source": src("pool_state"), "value_usd": liq, "pool_address": pool_addr}
            if liq is not None else sentinel_unavailable("pool_state", src("pool_state"), "pool reports no reserve_in_usd")
        )

    # -- price (token_price_simple; pool_state base-token price as a labelled fallback)
    r = results.get("token_price_simple")
    price = None if isinstance(r, Exception) or r is None else _sn_finite((r.get("prices") or {}).get(address))
    if price is not None:
        sections["price"] = {"available": True, "endpoint": "token_price_simple", "source": src("token_price_simple"), "value_usd": price}
    elif pool_state and _sn_finite(pool_state.get("price_usd")) is not None:
        sections["price"] = {"available": True, "endpoint": "pool_state", "source": src("pool_state"),
                             "value_usd": _sn_finite(pool_state.get("price_usd")),
                             "note": "token_price_simple unavailable - main-pool base-token price used"}
    else:
        why = _sentinel_reason(r) if isinstance(r, Exception) else "no price returned"
        sections["price"] = sentinel_unavailable("token_price_simple", src("token_price_simple"), why)

    # -- top-10 holder share (existing top_holders fetcher)
    if "top_holders" not in sections:
        r = results.get("top_holders")
        share = None if isinstance(r, Exception) or r is None else _sn_finite(r.get("top10_share_pct"))
        sections["top_holders"] = (
            {"available": True, "endpoint": "top_holders", "source": paths["top_holders"], "top10_share_pct": share}
            if share is not None else sentinel_unavailable(
                "top_holders", paths["top_holders"], _sentinel_reason(r) if isinstance(r, Exception) else "no holder shares returned")
        )

    # -- holder count (latest holders_chart point)
    r = results.get("token_holders_chart")
    if isinstance(r, Exception) or r is None:
        sections["holders"] = sentinel_unavailable("token_holders_chart", src("token_holders_chart"), _sentinel_reason(r) if r else "no data")
    else:
        latest = r.get("latest") or {}
        sections["holders"] = {"available": True, "endpoint": "token_holders_chart", "source": src("token_holders_chart"),
                               "count": latest.get("holders"), "as_of": latest.get("t")}

    # -- mint / freeze authority (direct Solana RPC re-check)
    if "authorities" not in sections:
        r = results.get("authorities")
        if isinstance(r, Exception) or r is None:
            sections["authorities"] = sentinel_unavailable("Solana RPC getAccountInfo", "Solana RPC getAccountInfo",
                                                           _sentinel_reason(r) if r else "no data")
        else:
            sections["authorities"] = {
                "available": True, "endpoint": "Solana RPC getAccountInfo", "source": r.get("source"),
                "mint_authority": r.get("mint_authority"), "freeze_authority": r.get("freeze_authority"),
                "mint_authority_set": r.get("mint_authority") is not None,
                "freeze_authority_set": r.get("freeze_authority") is not None,
            }

    # -- recent liquidity events (main pool)
    r = results.get("pool_liquidity_events")
    if not pool_addr:
        sections["liquidity_events"] = sentinel_unavailable("pool_liquidity_events", None, no_pool)
    elif isinstance(r, Exception) or r is None:
        sections["liquidity_events"] = sentinel_unavailable("pool_liquidity_events", src("pool_liquidity_events"),
                                                            _sentinel_reason(r) if r else "no data")
    else:
        sections["liquidity_events"] = {"available": True, "endpoint": "pool_liquidity_events",
                                        "source": src("pool_liquidity_events"), "events": (r.get("events") or [])[:10]}

    # -- recent trades summary
    r = results.get("token_trades")
    if isinstance(r, Exception) or r is None:
        sections["trades"] = sentinel_unavailable("token_trades", src("token_trades"), _sentinel_reason(r) if r else "no data")
    else:
        sections["trades"] = {"available": True, "endpoint": "token_trades", "source": src("token_trades"),
                              **_sentinel_trades_summary(r.get("trades") or [])}

    if mode == "live" and not any(s.get("available") for s in sections.values()):
        mode = "unavailable"
    return {
        "token_address": address,
        "checked_at": checked_at,
        "mode": mode,
        "main_pool": {
            "available": bool(pool_addr),
            "address": pool_addr,
            "name": (main_pool or {}).get("name"),
            "endpoint": "token_pools",
            "source": SAMPLE_SOURCE_TAG if mode == "sample" else paths["token_pools"],
            "pools_found": len(pools),
            **({} if pool_addr else {"reason": no_pool}),
        },
        "sections": sections,
        "note": SENTINEL_NOTE,
    }


# ---- pure diffing ---------------------------------------------------------
def _sn_section(snap, name: str) -> dict | None:
    secs = snap.get("sections") if isinstance(snap, dict) else None
    sec = secs.get(name) if isinstance(secs, dict) else None
    return sec if isinstance(sec, dict) and sec.get("available") is True else None


def _sn_value(snap, name: str, key: str) -> float | None:
    sec = _sn_section(snap, name)
    return _sn_finite(sec.get(key)) if sec else None


def _sn_time(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _sn_utc(dt: datetime | None) -> datetime | None:
    """Fix 1: comparable timestamps - a naive value is read as UTC (CoinGecko
    and _now_iso are UTC), so naive vs aware never raises."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _sn_ev(label: str, value, display: str, sec: dict | None, endpoint: str | None = None) -> dict:
    return {
        "label": label,
        "value": value,
        "display": display,
        "endpoint": endpoint or (sec or {}).get("endpoint"),
        "source": (sec or {}).get("source"),
    }


def _sn_short(addr) -> str:
    if not addr:
        return "none (revoked)"
    a = str(addr)
    return a if len(a) <= 12 else a[:4] + "…" + a[-4:]


_SEV_RANK = {s: i for i, s in enumerate(SENTINEL_SEVERITIES)}


def sentinel_diff(baseline: dict | None, last: dict | None, current: dict | None) -> dict:
    """PURE event diff for one token. ``baseline`` = first snapshot, ``last`` =
    previous check (defaults to baseline), ``current`` = this check.

    - liquidity drop / price move compare against the LAST check; a
      remove-liquidity event counts only when its timestamp is valid and
      strictly newer than the last check (undated events are excluded and
      reported under ``skipped``);
    - top-10 share and holder count compare against the BASELINE and fire
      once when the threshold is crossed (not again on every later check
      while it stays crossed);
    - authorities compare the LAST check with the current one: every change
      between consecutive checks fires, including a return to the baseline
      value (the baseline stays in the message/evidence as context); with no
      usable last check they compare against the baseline;
    - sell pressure looks at the current trades and fires once when crossed.
    A rule whose inputs are unavailable on either side is skipped (listed
    under ``skipped`` with the reason) - never guessed."""
    events: list[dict] = []
    skipped: list[dict] = []
    if not isinstance(baseline, dict) or not isinstance(current, dict):
        return {"events": [], "skipped": [{"rule": "*", "reason": "baseline or current snapshot missing"}], "severity": None}
    last = last if isinstance(last, dict) else baseline
    if baseline.get("token_address") != current.get("token_address"):
        return {"events": [], "skipped": [{"rule": "*", "reason": "snapshots belong to different tokens"}], "severity": None}
    if current.get("mode") not in ("live", "sample"):
        return {"events": [], "skipped": [{"rule": "*", "reason": "current check returned no data"}], "severity": None}
    if baseline.get("mode") != current.get("mode"):
        reason = f"data mode changed ({baseline.get('mode')} -> {current.get('mode')}); re-baseline to compare"
        return {"events": [], "skipped": [{"rule": r, "reason": reason} for r in SENTINEL_RULE_IDS], "severity": None}
    last_ok = last.get("mode") == current.get("mode")

    def skip(rule: str, reason: str) -> None:
        skipped.append({"rule": rule, "reason": reason})

    # 1. liquidity drop since last check, or a large remove-liquidity event
    prev_sec, cur_sec = _sn_section(last, "liquidity"), _sn_section(current, "liquidity")
    if not last_ok:
        skip("liquidity_drop", "last check was in a different data mode")
    elif not prev_sec or not cur_sec:
        skip("liquidity_drop", "main-pool liquidity unavailable on the last or current check")
    elif prev_sec.get("pool_address") != cur_sec.get("pool_address"):
        skip("liquidity_drop", "main pool changed since the last check")
    else:
        prev_liq, cur_liq = _sn_finite(prev_sec.get("value_usd")), _sn_finite(cur_sec.get("value_usd"))
        drop = (prev_liq - cur_liq) / prev_liq * 100.0 if prev_liq and cur_liq is not None and prev_liq > 0 else None
        big_removes = []
        undated = 0  # Fix 1: remove-events that cannot be time-filtered
        ev_sec = _sn_section(current, "liquidity_events")
        last_at = _sn_utc(_sn_time(last.get("checked_at")))
        if ev_sec and cur_liq and cur_liq > 0:
            for e in ev_sec.get("events") or []:
                if not isinstance(e, dict) or e.get("kind") != "remove":
                    continue
                t, vol = _sn_utc(_sn_time(e.get("time"))), _sn_finite(e.get("volume_usd"))
                if vol is None:
                    continue
                if t is None or last_at is None:
                    undated += 1  # no valid time on the event or the last check: never treated as new
                    continue
                if t <= last_at:
                    continue  # only events strictly after the last check
                share = vol / cur_liq * 100.0
                if share >= SENTINEL_REMOVE_EVENT_SHARE_PCT:
                    big_removes.append((e, vol, share))
        if undated:
            if last_at is None:
                why = f"the last check has no valid timestamp, so {undated} remove-liquidity event(s) could not be time-filtered"
            else:
                why = f"{undated} remove-liquidity event(s) had no valid timestamp and could not be time-filtered"
            skip("liquidity_drop", f"{why}; they were excluded from the large-removal check (the liquidity %-drop check still ran)")
        if (drop is not None and drop >= SENTINEL_LIQ_DROP_PCT) or big_removes:
            sev = "critical" if drop is not None and drop >= SENTINEL_LIQ_DROP_CRITICAL_PCT else "warning"
            parts, evidence = [], [
                _sn_ev("Main-pool liquidity (last check)", prev_liq, _sm_money(prev_liq), prev_sec),
                _sn_ev("Main-pool liquidity (now)", cur_liq, _sm_money(cur_liq), cur_sec),
            ]
            if drop is not None:
                evidence.append(_sn_ev("Liquidity change since last check", round(-drop, 2), _sm_pct(-drop), cur_sec))
                if drop >= SENTINEL_LIQ_DROP_PCT:
                    parts.append(f"Main-pool liquidity fell {drop:.1f}% since the last check ({_sm_money(prev_liq)} to {_sm_money(cur_liq)}).")
            for e, vol, share in big_removes[:3]:
                parts.append(f"A remove-liquidity event of {_sm_money(vol)} equals {share:.1f}% of current pool liquidity.")
                evidence.append(_sn_ev("Remove-liquidity event", round(vol, 2), _sm_money(vol), ev_sec))
                evidence.append(_sn_ev("Event vs current liquidity", round(share, 2), f"{share:.1f}%", ev_sec))
            events.append({"rule": "liquidity_drop", "title": _SENTINEL_RULE_TITLES["liquidity_drop"], "severity": sev,
                           "message": " ".join(parts), "evidence": evidence})

    # 2. price move since last check
    p_prev, p_cur = _sn_value(last, "price", "value_usd"), _sn_value(current, "price", "value_usd")
    if not last_ok:
        skip("price_move", "last check was in a different data mode")
    elif p_prev is None or p_cur is None or p_prev <= 0:
        skip("price_move", "price unavailable on the last or current check")
    else:
        move = (p_cur - p_prev) / p_prev * 100.0
        if abs(move) >= SENTINEL_PRICE_MOVE_PCT:
            sec_prev, sec_cur = _sn_section(last, "price"), _sn_section(current, "price")
            events.append({
                "rule": "price_move", "title": _SENTINEL_RULE_TITLES["price_move"], "severity": "warning",
                "message": f"Price moved {_sm_pct(move)} since the last check ({_sm_price(p_prev)} to {_sm_price(p_cur)}).",
                "evidence": [
                    _sn_ev("Price (last check)", p_prev, _sm_price(p_prev), sec_prev),
                    _sn_ev("Price (now)", p_cur, _sm_price(p_cur), sec_cur),
                    _sn_ev("Price change since last check", round(move, 2), _sm_pct(move), sec_cur),
                ],
            })

    # 3. top-10 holder share up vs baseline (fires once when crossed)
    t_base, t_cur = _sn_value(baseline, "top_holders", "top10_share_pct"), _sn_value(current, "top_holders", "top10_share_pct")
    t_last = _sn_value(last, "top_holders", "top10_share_pct") if last_ok else None
    if t_base is None or t_cur is None:
        skip("top10_concentration", "top-10 holder share unavailable on the baseline or current check")
    else:
        rise = t_cur - t_base
        already = t_last is not None and (t_last - t_base) >= SENTINEL_TOP10_RISE_PP and last.get("checked_at") != baseline.get("checked_at")
        if rise >= SENTINEL_TOP10_RISE_PP and not already:
            sec_b, sec_c = _sn_section(baseline, "top_holders"), _sn_section(current, "top_holders")
            events.append({
                "rule": "top10_concentration", "title": _SENTINEL_RULE_TITLES["top10_concentration"], "severity": "warning",
                "message": f"The top-10 holders now hold {t_cur:.2f}% of supply, up {rise:.2f} percentage points from the baseline ({t_base:.2f}%).",
                "evidence": [
                    _sn_ev("Top-10 holder share (baseline)", t_base, f"{t_base:.2f}%", sec_b),
                    _sn_ev("Top-10 holder share (now)", t_cur, f"{t_cur:.2f}%", sec_c),
                    _sn_ev("Change (percentage points)", round(rise, 2), f"{rise:+.2f} pp", sec_c),
                ],
            })

    # 4. holder count down vs baseline (fires once when crossed)
    h_base, h_cur = _sn_value(baseline, "holders", "count"), _sn_value(current, "holders", "count")
    h_last = _sn_value(last, "holders", "count") if last_ok else None
    if h_base is None or h_cur is None or h_base <= 0:
        skip("holder_drop", "holder count unavailable on the baseline or current check")
    else:
        hdrop = (h_base - h_cur) / h_base * 100.0
        already = h_last is not None and (h_base - h_last) / h_base * 100.0 >= SENTINEL_HOLDER_DROP_PCT and last.get("checked_at") != baseline.get("checked_at")
        if hdrop >= SENTINEL_HOLDER_DROP_PCT and not already:
            sec_b, sec_c = _sn_section(baseline, "holders"), _sn_section(current, "holders")
            events.append({
                "rule": "holder_drop", "title": _SENTINEL_RULE_TITLES["holder_drop"], "severity": "warning",
                "message": f"Holder count is {int(h_cur):,}, down {hdrop:.1f}% from the baseline ({int(h_base):,}).",
                "evidence": [
                    _sn_ev("Holder count (baseline)", int(h_base), f"{int(h_base):,}", sec_b),
                    _sn_ev("Holder count (now)", int(h_cur), f"{int(h_cur):,}", sec_c),
                    _sn_ev("Change vs baseline", round(-hdrop, 2), _sm_pct(-hdrop), sec_c),
                ],
            })

    # 5. mint / freeze authority changed since the last check -> CRITICAL (each change, incl. back to baseline)
    a_base, a_cur = _sn_section(baseline, "authorities"), _sn_section(current, "authorities")
    a_last = _sn_section(last, "authorities") if last_ok else None
    if not a_base or not a_cur:
        skip("authority_change", "authority read unavailable on the baseline or current check")
    else:
        # Fix 2: change detection is LAST check -> current check, so a return to
        # the baseline value (B -> A) fires too; B -> B stays silent. With no
        # usable last check (unavailable / other data mode) compare to baseline.
        a_ref = a_last if a_last is not None else a_base
        changed, evidence = [], []
        for key, label in (("mint_authority", "Mint authority"), ("freeze_authority", "Freeze authority")):
            b, p, c = a_base.get(key), a_ref.get(key), a_cur.get(key)
            if p == c:
                continue  # unchanged since the last check: no repeat alert
            if p == b:  # previous value is the baseline value (first change, or fallback) - wording as before
                changed.append(f"{label.lower()} changed from {_sn_short(b)} at baseline to {_sn_short(c)} now")
                evidence.append(_sn_ev(f"{label} (baseline)", b, _sn_short(b), a_base))
            else:
                ctx = "back to its baseline value" if c == b else f"baseline: {_sn_short(b)}"
                changed.append(f"{label.lower()} changed from {_sn_short(p)} at the last check to {_sn_short(c)} now ({ctx})")
                evidence.append(_sn_ev(f"{label} (baseline)", b, _sn_short(b), a_base))
                evidence.append(_sn_ev(f"{label} (last check)", p, _sn_short(p), a_ref))
            evidence.append(_sn_ev(f"{label} (now)", c, _sn_short(c), a_cur))
        if changed:
            events.append({
                "rule": "authority_change", "title": _SENTINEL_RULE_TITLES["authority_change"], "severity": "critical",
                "message": "On-chain " + "; ".join(changed) + " (direct Solana RPC read).",
                "evidence": evidence,
            })

    # 6. sell pressure in the last N trades -> info, evidence-only wording
    tr = _sn_section(current, "trades")
    if not tr or _sn_finite(tr.get("sell_share_pct")) is None:
        skip("sell_pressure", "recent trades unavailable on the current check")
    elif (tr.get("count") or 0) < SENTINEL_SELL_MIN_TRADES:
        skip("sell_pressure", f"fewer than {SENTINEL_SELL_MIN_TRADES} recent trades")
    else:
        share = _sn_finite(tr.get("sell_share_pct"))
        prev_tr = _sn_section(last, "trades") if last_ok else None
        prev_share = _sn_finite(prev_tr.get("sell_share_pct")) if prev_tr else None
        already = prev_share is not None and prev_share >= SENTINEL_SELL_SHARE_PCT and last.get("checked_at") != baseline.get("checked_at")
        if share >= SENTINEL_SELL_SHARE_PCT and not already:
            sv, bv, n = _sn_finite(tr.get("sell_volume_usd")), _sn_finite(tr.get("buy_volume_usd")), int(tr.get("count") or 0)
            events.append({
                "rule": "sell_pressure", "title": _SENTINEL_RULE_TITLES["sell_pressure"], "severity": "info",
                "message": (f"Recent trades skew to sells: sells were {share:.1f}% of the USD volume of the last {n} trades "
                            f"({_sm_money(sv)} sells vs {_sm_money(bv)} buys). This describes recent trade flow only."),
                "evidence": [
                    _sn_ev("Sell share of recent-trade volume", share, f"{share:.1f}%", tr),
                    _sn_ev("Sell volume (recent trades)", sv, _sm_money(sv), tr),
                    _sn_ev("Buy volume (recent trades)", bv, _sm_money(bv), tr),
                    _sn_ev("Trades counted", n, str(n), tr),
                ],
            })

    events.sort(key=lambda e: _SEV_RANK.get(e["severity"], 0), reverse=True)
    top = events[0]["severity"] if events else None
    return {
        "events": events,
        "skipped": skipped,
        "severity": top,
        "compared": {"baseline_at": baseline.get("checked_at"), "last_at": last.get("checked_at"), "current_at": current.get("checked_at")},
    }


# ---- briefing ---------------------------------------------------------------
def _sentinel_clean_events(raw) -> list[dict] | None:
    """Validate + bound the client-supplied events (None = invalid)."""
    if not isinstance(raw, list) or not raw:
        return None
    out = []
    for ev in raw[:10]:
        if not isinstance(ev, dict) or ev.get("rule") not in SENTINEL_RULE_IDS or ev.get("severity") not in SENTINEL_SEVERITIES:
            return None
        evidence = []
        for item in (ev.get("evidence") or [])[:8]:
            if not isinstance(item, dict):
                continue
            evidence.append({
                "label": str(item.get("label") or "")[:80],
                "display": str(item.get("display") or "")[:60],
                "endpoint": str(item.get("endpoint") or "")[:60] or None,
            })
        out.append({
            "rule": ev["rule"],
            "title": _SENTINEL_RULE_TITLES[ev["rule"]],
            "severity": ev["severity"],
            "message": str(ev.get("message") or "")[:400],
            "evidence": evidence,
        })
    return out


def _sentinel_facts(token: dict, mode: str, events: list[dict]) -> dict:
    return {
        "token": token,
        "data_mode": "SAMPLE" if mode == "sample" else "LIVE",
        "event_count": len(events),
        "events": events,
        "thresholds": {
            "liquidity_drop_pct": SENTINEL_LIQ_DROP_PCT, "liquidity_drop_critical_pct": SENTINEL_LIQ_DROP_CRITICAL_PCT,
            "remove_event_share_pct": SENTINEL_REMOVE_EVENT_SHARE_PCT, "price_move_pct": SENTINEL_PRICE_MOVE_PCT,
            "top_holders_n": SENTINEL_TOP_HOLDERS_N, "top10_rise_pp": SENTINEL_TOP10_RISE_PP,
            "holder_drop_pct": SENTINEL_HOLDER_DROP_PCT, "sell_share_pct": SENTINEL_SELL_SHARE_PCT,
            "sell_window_trades": SENTINEL_SELL_WINDOW,
        },
    }


def _sentinel_severity(events: list[dict]) -> str:
    return max((e["severity"] for e in events), key=lambda s: _SEV_RANK.get(s, 0), default="info")


def _rules_sentinel_briefing(facts: dict) -> str:
    """Labelled rule-based fallback: a plain list of the fired events with their figures."""
    tok = facts.get("token") or {}
    name = tok.get("symbol") or tok.get("name") or "this token"
    lines = [f"Rule-based alert for {name} ({facts.get('data_mode')} data): {len(facts.get('events') or [])} event(s) fired."]
    for ev in facts.get("events") or []:
        lines.append(f"- {ev['severity'].upper()} · {ev['title']}: {ev['message']}")
    return "\n".join(lines)


async def _gemini_sentinel_briefing(facts: dict) -> tuple:
    prompt = (
        "You are the alert-briefing step of TailLens Sentinel, a monitor for one Solana token. Using ONLY the JSON facts "
        "below (the alert events that fired and their evidence figures), write a 2 to 4 sentence plain-text briefing for the "
        "user: say what changed, quote the key figures, and say what the evidence does and does not show. Rules: copy figures "
        "exactly as written in the facts (for example '-32.5%' or '$182.5K'); never calculate, round, estimate or invent a "
        "number, and leave out any figure that is not in the facts. Any explanation of why something changed must be hedged "
        "('may', 'is consistent with', 'could indicate') and never stated as fact. Describe trading flow only as 'buys' and "
        "'sells'; never accuse anyone of manipulation, a rug pull, a scam or dumping. No investment advice, no buy/sell "
        "recommendations, no predictions. If data_mode is SAMPLE, say the figures are sample data. No markdown, no bullet "
        "points.\n\nFACTS:\n" + json.dumps(facts, ensure_ascii=False)
    )
    return await _gemini_generate(prompt)


def _sentinel_check_draft(text: str, facts: dict) -> str | None:
    """Reason a Gemini briefing is rejected, or None when it may be shown."""
    if not text or not text.strip():
        return "Gemini returned an empty briefing"
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    if not 2 <= len(sentences) <= 4:
        return f"Gemini's briefing had {len(sentences)} sentences instead of 2-4"
    ungrounded = _summary_ungrounded(text, facts)
    if ungrounded:
        return "Gemini's briefing quoted figures not in the alert evidence (" + ", ".join(ungrounded[:4]) + ")"
    if _SENTINEL_ADVICE_RE.search(text):
        return "Gemini's briefing used advice or prediction language"
    if _SENTINEL_ACCUSE_RE.search(text):
        return "Gemini's briefing used accusatory wording"
    if _summary_unhedged(text):
        return "Gemini's briefing stated a cause as fact"
    return None


# ---- routes -----------------------------------------------------------------
@app.get("/api/sentinel/rules")
async def api_sentinel_rules():
    return {
        "rules": SENTINEL_RULES,
        "intervals_min": list(SENTINEL_INTERVALS_MIN),
        "max_watch": SENTINEL_MAX_WATCH,
        "max_alerts": SENTINEL_MAX_ALERTS,
        "note": SENTINEL_NOTE,
    }


@app.get("/api/sentinel/check")
async def api_sentinel_check(request: Request, address: str = ""):
    address = (address or "").strip()
    if not _addr_ok(address):  # FIX-5: same validation as every other address route
        return _bad_addr()
    limited = _sentinel_rate_check(request)
    if limited is not None:
        return limited
    hit = _SENTINEL_CHECK_CACHE.get(address)
    if hit and time.monotonic() - hit[0] < _SENTINEL_CHECK_TTL:
        return JSONResponse(dict(hit[1], cached=True))
    try:
        snap = await asyncio.wait_for(_sentinel_snapshot(address), timeout=40)
    except Exception as exc:  # last-resort guard: still a labelled, figure-free answer, never a 500
        snap = {
            "token_address": address, "checked_at": _now_iso(), "mode": "unavailable",
            "main_pool": {"available": False, "reason": _sentinel_reason(exc)},
            "sections": {name: sentinel_unavailable(ep, None, _sentinel_reason(exc)) for name, ep in (
                ("price", "token_price_simple"), ("liquidity", "pool_state"), ("top_holders", "top_holders"),
                ("holders", "token_holders_chart"), ("authorities", "Solana RPC getAccountInfo"),
                ("liquidity_events", "pool_liquidity_events"), ("trades", "token_trades"))},
            "note": SENTINEL_NOTE,
        }
    snap["cached"] = False
    if snap.get("mode") != "unavailable":
        _cache_set(_SENTINEL_CHECK_CACHE, address, (time.monotonic(), snap), _SENTINEL_CHECK_TTL)
    return JSONResponse(snap)


@app.post("/api/sentinel/diff")
async def api_sentinel_diff(payload: dict):
    if not isinstance(payload, dict):
        return JSONResponse({"error": "Invalid request payload"}, status_code=400)
    baseline, last, current = payload.get("baseline"), payload.get("last"), payload.get("current")
    if not isinstance(baseline, dict) or not isinstance(current, dict) or (last is not None and not isinstance(last, dict)):
        return JSONResponse({"error": "baseline and current must be snapshot objects (last optional)"}, status_code=400)
    return sentinel_diff(baseline, last, current)


@app.post("/api/sentinel/explain")
async def api_sentinel_explain(payload: dict, request: Request):
    if not isinstance(payload, dict):
        return JSONResponse({"error": "Invalid request payload"}, status_code=400)
    events = _sentinel_clean_events(payload.get("events"))
    if events is None:
        return JSONResponse({"error": "events must be a non-empty list of Sentinel events"}, status_code=400)
    tok_in = payload.get("token") if isinstance(payload.get("token"), dict) else {}
    address = tok_in.get("address")
    if address is not None and not _addr_ok(address):
        return _bad_addr()
    token = {"address": address, "name": str(tok_in.get("name") or "")[:60] or None,
             "symbol": str(tok_in.get("symbol") or "")[:20] or None}
    mode = "sample" if payload.get("mode") == "sample" else "live"
    facts = _sentinel_facts(token, mode, events)
    severity = _sentinel_severity(events)
    base = {"severity": severity, "severity_source": "rules", "facts": facts, "generated_at": _now_iso()}
    key = hashlib.sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    hit = _SENTINEL_EXPLAIN_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < _SENTINEL_EXPLAIN_TTL:
        return dict(hit[1], cached=True)
    text, model, note = None, None, None
    if not os.environ.get("GEMINI_API_KEY"):
        note = "Gemini unavailable (GEMINI_API_KEY not set)"
    elif _ai_rate_check(request) is not None:
        note = "AI rate limit reached - rule-based alert shown"
    else:
        try:
            with _gemini_budget(20):
                text, model = await asyncio.wait_for(_gemini_sentinel_briefing(facts), timeout=20)
        except asyncio.TimeoutError:
            text, model = None, "timed out inside the request deadline"
        if text:
            text = " ".join(text.split())
            note = _sentinel_check_draft(text, facts)
        else:
            note = f"Gemini unavailable ({model})"
    if text and note is None:
        body = dict(base, source="gemini", summary_mode="gemini", model=model, note=None, text=text, cached=False)
    else:
        body = dict(base, source="rules", summary_mode="rule-based", model=None, note=note,
                    text=_rules_sentinel_briefing(facts), cached=False)
    _cache_set(_SENTINEL_EXPLAIN_CACHE, key, (time.monotonic(), body), _SENTINEL_EXPLAIN_TTL)
    return body



# ---------------------------------------------------------------------------
# P1 - Sentinel alert -> AI investigation. When an alert fires, the Research
# Agent's own tools (token overview + pools, OHLCV, related pool activity, top
# holders, direct Solana RPC authority read, Python risk engine) fetch FRESH
# data for the token, and an evidence-based report is attached to the alert:
# What changed / What the data shows / Possible explanations / Unknowns /
# Observed at. Python runs every tool and computes every figure; Gemini may
# only phrase the report from the tool payloads and its draft is verified
# (grounding, advice, accusatory wording, unhedged causes, SAMPLE labelling);
# otherwise a labelled rule-based report from the same evidence is shown.
# Cost bounds: warning/critical alerts auto-investigate at most once per alert
# (browser) with a 30-minute cooldown per token + rule (browser and server);
# info alerts are investigated on request only; every request goes through
# the shared AI rate limit and a fixed, rule-driven tool set (no open loop).
# ---------------------------------------------------------------------------
SENTINEL_INVESTIGATE_COOLDOWN_S = 1800.0
SENTINEL_INVESTIGATE_AUTO_SEVERITIES = ("warning", "critical")
SENTINEL_INVESTIGATE_SECTIONS = ("what_changed", "data_shows", "possible_explanations", "unknowns", "observed_at")
_SENTINEL_INVESTIGATE_DEADLINE_S = 45.0       # whole request, inside the 60s function limit
_SENTINEL_INVESTIGATE_TOOL_TIMEOUT_S = 20.0   # each tool call
_SENTINEL_INVESTIGATE_MAX_DRAFT_CHARS = 3200
_SENTINEL_INVESTIGATE_MAX_EVIDENCE = 16
_SENTINEL_INVESTIGATE_COOLDOWN: dict = {}     # (token_address, rule) -> monotonic ts of the last AUTO investigation
# which Research Agent tools each rule's investigation runs (overview + risk engine always run)
_SENTINEL_INVESTIGATE_RULE_TOOLS = {
    "liquidity_drop": ("pool_ohlcv_1h", "pool_activity"),
    "price_move": ("pool_ohlcv_1h", "pool_ohlcv_24h", "pool_activity"),
    "top10_concentration": ("top_holders",),
    "holder_drop": ("top_holders", "pool_activity"),
    "authority_change": ("mint_authorities",),
    "sell_pressure": ("pool_ohlcv_1h", "pool_activity"),
}
_INVESTIGATE_HEAD_RE = re.compile(
    r"^[#*>\-\s]*(what changed|what the (?:freshly fetched |fresh )?data shows|possible explanations|unknowns|what remains unknown)\s*[:\-]\s*(.*)$",
    re.I,
)
_INVESTIGATE_ACCUSE_RE = re.compile(
    r"\b(rugs?|rugged|rug ?pull\w*|scam\w*|fraud\w*|manipulat\w*|pump[- ]and[- ]dump|insider\w*|exit scam|honeypot|"
    r"wash[- ]trad\w*|dump\w*)\b",
    re.I,
)


def sentinel_auto_investigate_rules(events: list[dict]) -> list[str]:
    """PURE: the rules of an alert that qualify for an AUTOMATIC investigation
    (warning / critical only; info alerts get a manual Investigate button)."""
    return sorted({e.get("rule") for e in (events or []) if isinstance(e, dict)
                   and e.get("severity") in SENTINEL_INVESTIGATE_AUTO_SEVERITIES and e.get("rule") in SENTINEL_RULE_IDS})


def _investigate_cooldown_prune(now: float) -> None:
    for k in [k for k, t in _SENTINEL_INVESTIGATE_COOLDOWN.items() if now - t >= SENTINEL_INVESTIGATE_COOLDOWN_S]:
        del _SENTINEL_INVESTIGATE_COOLDOWN[k]
    while len(_SENTINEL_INVESTIGATE_COOLDOWN) > _RATE_MAX_KEYS:
        oldest = min(_SENTINEL_INVESTIGATE_COOLDOWN, key=_SENTINEL_INVESTIGATE_COOLDOWN.get)
        del _SENTINEL_INVESTIGATE_COOLDOWN[oldest]


def _investigate_cooling(address: str, rule: str, now: float) -> float:
    """Seconds left on the token + rule auto-investigation cooldown (0 = none)."""
    t = _SENTINEL_INVESTIGATE_COOLDOWN.get((address, rule))
    if t is None:
        return 0.0
    return max(0.0, SENTINEL_INVESTIGATE_COOLDOWN_S - (now - t))


async def _inv_tool(coro, tool: str):
    """Run one Research Agent tool under its own timeout; a failure becomes an
    'unavailable' step, never an exception (one tool cannot sink the report)."""
    try:
        return await asyncio.wait_for(coro, timeout=_SENTINEL_INVESTIGATE_TOOL_TIMEOUT_S)
    except (_AgentNotFound, _AgentUpstream):
        raise
    except asyncio.TimeoutError:
        return ({"tool": tool, "status": "unavailable", "detail": "timed out inside the investigation budget"},
                {"available": False, "reason": "timed out"})
    except Exception as exc:  # noqa: BLE001
        return ({"tool": tool, "status": "unavailable", "detail": f"Tool error: {type(exc).__name__}"},
                {"available": False, "reason": f"tool error: {type(exc).__name__}"})


def _inv_ev(label: str, display, endpoint: str, source, tool: str) -> dict:
    return {"label": label, "display": str(display), "endpoint": endpoint, "source": source, "tool": tool}


def _inv_src(ctx: dict, real):
    return SAMPLE_SOURCE_TAG if ctx.get("mode") == "sample" else real


def _investigation_evidence(ctx: dict, results: dict, activity: dict | None, hb: dict | None) -> list[dict]:
    """Every figure the report may cite, each traceable to the tool payload and
    endpoint it came from (or labelled SAMPLE)."""
    memo = ctx.get("memo") or {}
    out: list[dict] = []

    def mfield(key):
        f = memo.get(key)
        return (f.get("value"), f.get("source")) if isinstance(f, dict) else (None, None)

    price, psrc = mfield("price_usd")
    if isinstance(price, (int, float)):
        out.append(_inv_ev("Token price (fresh)", _sm_price(price), "token_data", psrc, "get_token_overview"))
    liq, lsrc = mfield("liquidity_usd")
    if isinstance(liq, (int, float)):
        lab = _liquidity_scope(memo)[1]
        out.append(_inv_ev(lab[:1].upper() + lab[1:], _sm_money(liq), "token_data" if not str(lsrc or "").endswith("/pools") else "token_pools", lsrc, "get_token_overview"))
    vol, vsrc = mfield("volume_24h_usd")
    if isinstance(vol, (int, float)):
        out.append(_inv_ev("24h volume", _sm_money(vol), "token_data", vsrc, "get_token_overview"))
    hc = (ctx.get("extras") or {}).get("holders_count")
    if isinstance(hc, (int, float)) and not isinstance(hc, bool):
        out.append(_inv_ev("Holder count (token info)", f"{int(hc):,}", "token_info", _inv_src(ctx, (mfield("name")[1])), "get_token_overview"))
    tp = ctx.get("top_pool") or {}
    if tp:
        tsrc = tp.get("source")
        if isinstance(tp.get("liquidity_usd"), (int, float)):
            out.append(_inv_ev(f"Main-pool liquidity ({tp.get('name')})", _sm_money(tp["liquidity_usd"]), "token_pools", tsrc, "get_token_overview"))
        tx = tp.get("txns_24h") or {}
        if tx.get("buys") is not None and tx.get("sells") is not None:
            out.append(_inv_ev("Main pool 24h buys / sells", f"{tx['buys']} buys / {tx['sells']} sells", "token_pools", tsrc, "get_token_overview"))
    for key, rng in (("pool_ohlcv_1h", "1H"), ("pool_ohlcv_24h", "24H")):
        r = results.get(key)
        if r and r[1].get("available") and r[1].get("price_change_pct") is not None and tp.get("address"):
            tf = RANGE_PARAMS[rng]["timeframe"]
            out.append(_inv_ev(f"Main-pool price change ({rng}, OHLCV)", _sm_pct(r[1]["price_change_pct"]), "pool_ohlcv",
                               _inv_src(ctx, pool_ohlcv_path(tp["address"], tf)), f"get_pool_ohlcv ({rng})"))
    if activity is not None:
        asrc = _inv_src(ctx, (ctx.get("pools") or [{}])[0].get("source") if ctx.get("pools") else None)
        if activity.get("pools_found") is not None:
            out.append(_inv_ev("Pools trading the token", activity["pools_found"], "token_pools", asrc, "get_new_pool_activity"))
            out.append(_inv_ev("Pools opened in the last 24h", activity.get("pools_created_last_24h", 0), "token_pools", asrc, "get_new_pool_activity"))
        if activity.get("new_pool_liquidity"):
            out.append(_inv_ev("Liquidity in pools opened in the last 24h", activity["new_pool_liquidity"], "token_pools", asrc, "get_new_pool_activity"))
        if activity.get("liquidity_all_pools"):
            out.append(_inv_ev("Liquidity across all pools", activity["liquidity_all_pools"], "token_pools", asrc, "get_new_pool_activity"))
        if activity.get("volume_1h_vs_24h_hourly_avg"):
            out.append(_inv_ev("Last-hour volume vs 24h hourly average", activity["volume_1h_vs_24h_hourly_avg"], "token_pools", asrc, "get_new_pool_activity"))
    r = results.get("top_holders")
    if r and r[1].get("available") and hb:
        hsrc = hb.get("source")
        out.append(_inv_ev("Top-10 holder share (raw top-10 figure)", f"{hb['raw_top10_pct']}%", "top_holders", hsrc, "get_top_holders"))
        if hb.get("lp_share_pct") is not None:
            out.append(_inv_ev("Identified LP / pool wallets within the top 10", f"{hb['lp_share_pct']}%", "top_holders + token_pools", hsrc, "get_top_holders"))
        if hb.get("staked_share_pct") is not None:
            out.append(_inv_ev("Known staked share (CoinGecko-labelled)", f"{hb['staked_share_pct']}%", "top_holders", hsrc, "get_top_holders"))
        if hb.get("unclassified_pct") is not None:
            out.append(_inv_ev("Unclassified top-10 remainder", f"{hb['unclassified_pct']}%", "top_holders", hsrc, "get_top_holders"))
    r = results.get("mint_authorities")
    if r and r[1].get("available"):
        rsrc = (ctx.get("rpc") or {}).get("source") or "Solana RPC getAccountInfo"
        out.append(_inv_ev("Mint authority (fresh RPC read)", _sn_short(r[1].get("mint_authority")), "Solana RPC getAccountInfo", rsrc, "get_mint_authorities"))
        out.append(_inv_ev("Freeze authority (fresh RPC read)", _sn_short(r[1].get("freeze_authority")), "Solana RPC getAccountInfo", rsrc, "get_mint_authorities"))
    scored = ctx.get("scored") or {}
    if scored.get("score") is not None:
        out.append(_inv_ev("TailLens risk score (main pool)", f"{scored.get('score')} ({scored.get('verdict')})", "risk engine",
                           "TailLens risk engine (Python)", "calculate_risk_signals"))
    return out[:_SENTINEL_INVESTIGATE_MAX_EVIDENCE]


def _investigation_explanations(events: list[dict], ctx: dict, results: dict, activity: dict | None, raw: dict, hb: dict | None) -> list[str]:
    """Rule-based POSSIBLE explanations, always hedged. Figures come from the
    evidence display strings only; nothing is stated as a cause."""
    out: list[str] = []
    rules = [e["rule"] for e in events]
    tp = ctx.get("top_pool") or {}
    o1 = results.get("pool_ohlcv_1h")
    ch1 = o1[1].get("price_change_pct") if o1 and o1[1].get("available") else None
    act = activity or {}
    if "liquidity_drop" in rules:
        out.append("A drop in main-pool liquidity is consistent with a liquidity provider withdrawing part of the pool; the public data does not show who withdrew or why.")
        if (act.get("pools_found") or 0) > 1 and act.get("liquidity_all_pools"):
            out.append(f"The token trades in {act['pools_found']} pools ({act['liquidity_all_pools']} across all pools), so some liquidity may have moved to another pool; current reserves alone cannot confirm that.")
        if ch1 is not None:
            out.append(f"The main pool's price changed {_sm_pct(ch1)} over the last hour; lower liquidity could make price moves larger for the same trade size.")
    if "price_move" in rules:
        before = len(out)
        r1 = raw.get("r1")
        if r1 is not None and r1 >= 2:
            out.append(f"Last-hour volume is {act.get('volume_1h_vs_24h_hourly_avg')} the 24h hourly average, which may indicate the move coincides with a burst of recent trading.")
        elif r1 is not None and r1 <= 0.5:
            out.append(f"Last-hour volume is only {act.get('volume_1h_vs_24h_hourly_avg')} the 24h hourly average, so the move may have happened earlier rather than in the last hour.")
        liq = tp.get("liquidity_usd")
        if isinstance(liq, (int, float)) and liq < SUMMARY_THIN_LIQUIDITY_USD:
            out.append(f"With {_sm_money(liq)} of main-pool liquidity, comparatively small trades could move the price.")
        if raw.get("fresh"):
            out.append(f"{raw['fresh']} new pool(s) for the token opened in the last 24h, which could be consistent with launch or listing activity.")
        if len(out) == before:
            out.append("The fetched volume, liquidity and new-pool data do not point to a specific explanation; the move may reflect order flow in this pool.")
    if "top10_concentration" in rules:
        if hb and hb.get("lp_share_pct") is not None:
            out.append(f"Identified LP / pool wallets hold {hb['lp_share_pct']}% of supply within the top 10, so changes in pool reserves may account for part of the raw top-10 change.")
        else:
            out.append("The raw top-10 figure includes any LP, staking or exchange wallets, so the rise could reflect pool or exchange balances rather than individual holders; the available data cannot separate them.")
    if "holder_drop" in rules:
        out.append("A lower holder count may reflect wallets selling their full balance or consolidating into fewer wallets; the data does not show which.")
    if "authority_change" in rules:
        out.append("An authority change can reflect a planned administrative action, such as revoking or transferring an authority; the on-chain data cannot show the intent.")
        rpc = ctx.get("rpc")
        if rpc and rpc.get("mint_authority"):
            out.append("A mint authority that is still set could allow new supply to be minted; whether it will be used cannot be known from the data.")
        if rpc and rpc.get("freeze_authority"):
            out.append("A freeze authority that is still set could allow holder balances to be frozen; whether it will be used cannot be known from the data.")
    if "sell_pressure" in rules:
        out.append("Sell-heavy recent trades may reflect some holders taking profit or exiting positions; this describes trade flow only and says nothing about intent.")
        if raw.get("buys") is not None and raw.get("sells") is not None:
            out.append(f"Over 24h the main pool shows {raw['buys']} buys and {raw['sells']} sells, which may help show whether the skew is short-lived.")
    seen, uniq = set(), []
    for s in out:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq[:8]


def _investigation_unknowns(events: list[dict], ctx: dict, alert_mode: str) -> list[str]:
    out: list[str] = []
    for st in ctx.get("steps") or []:
        if st.get("status") in ("unavailable", "fallback", "partial"):
            out.append(f"{st.get('tool')}: {st.get('detail')}")
    if ctx.get("mode") == "sample":
        out.append("SAMPLE mode: top holders and the Solana RPC authority read are not queried, so they could not be verified.")
    rules = {e["rule"] for e in events}
    if "liquidity_drop" in rules:
        out.append("Liquidity history between checks is not available - CoinGecko pool data gives current reserves only.")
    hb = ctx.get("_inv_hb")
    if hb and not hb.get("adjusted_available"):
        out.append("Adjusted holder concentration (excluding LP / staking wallets) cannot be established from the available data.")
    if alert_mode != ctx.get("mode"):
        out.append(f"The alert was raised on {alert_mode.upper()} data but the fresh fetch returned {str(ctx.get('mode')).upper()} data, so the two are not directly comparable.")
    for u in ((ctx.get("signals") or {}).get("unknowns") or [])[:4]:
        out.append(u)
    out.append("Who initiated the change, and why, cannot be determined from public market data.")
    seen, uniq = set(), []
    for s in out:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq[:9]


def _rules_investigation_sections(facts: dict, observed_at: str) -> dict:
    """Labelled rule-based report from the same evidence (no Gemini)."""
    sample = facts.get("data_mode") == "SAMPLE"
    alert = facts.get("alert") or {}
    changed = [f"{ev['severity'].upper()} · {ev['title']}: {ev['message']}" for ev in alert.get("events") or []]
    shows = [f"{it['label']}: {it['display']} [{it['endpoint']}]" for it in facts.get("fresh_data") or []]
    hc = facts.get("holder_concentration")
    if hc:
        shows.append("Holder methodology: " + hc["methodology"])
    return {
        "what_changed": ("SAMPLE data (built-in sample figures, not live):\n" if sample else "") + "\n".join("- " + c for c in changed),
        "data_shows": "\n".join("- " + s for s in shows) if shows else "- No fresh figures could be fetched for this token.",
        "possible_explanations": "\n".join("- " + s for s in facts.get("possible_explanations") or [])
                                 + "\n- These are possible explanations only - correlation is not causation, and none is confirmed by the data.",
        "unknowns": "\n".join("- " + s for s in facts.get("unknowns") or []),
        "observed_at": observed_at,
    }


def _investigation_sections(text: str) -> dict | None:
    keys = {"what changed": "what_changed", "unknowns": "unknowns", "what remains unknown": "unknowns",
            "possible explanations": "possible_explanations"}
    out = {"what_changed": "", "data_shows": "", "possible_explanations": "", "unknowns": ""}
    current = None
    for raw_line in (text or "").splitlines():
        line = raw_line.strip().replace("**", "").replace("__", "")
        m = _INVESTIGATE_HEAD_RE.match(line)
        if m:
            head = m.group(1).lower()
            current = keys.get(head, "data_shows")
            out[current] = m.group(2).strip()
        elif current and line:
            out[current] += (" " + line) if out[current] else line
    return out if all(out.values()) else None


def _investigation_check_draft(text: str, facts: dict) -> tuple[dict | None, str | None]:
    """(sections, None) when Gemini's draft may be shown, else (None, reason)."""
    if not text or not text.strip():
        return None, "Gemini returned an empty draft"
    if len(text) > _SENTINEL_INVESTIGATE_MAX_DRAFT_CHARS:
        return None, "Gemini's draft was longer than the report limit"
    sections = _investigation_sections(text)
    if sections is None:
        return None, "Gemini's draft did not have the four required sections"
    clean = _DISCLAIMER_RE.sub(" ", text)
    ungrounded = _summary_ungrounded(clean, facts)
    if ungrounded:
        return None, "Gemini's draft quoted figures not in the tool data (" + ", ".join(ungrounded[:4]) + ")"
    if _SENTINEL_ADVICE_RE.search(clean):
        return None, "Gemini's draft used advice or prediction language"
    if _INVESTIGATE_ACCUSE_RE.search(text):
        return None, "Gemini's draft used accusatory wording"
    if _summary_unhedged(text):
        return None, "Gemini's draft stated a cause as fact"
    if not _SUMMARY_HEDGE_RE.search(sections["possible_explanations"]):
        return None, "Gemini's possible explanations were not hedged"
    if facts.get("data_mode") == "SAMPLE" and "sample" not in text.lower():
        return None, "Gemini's draft did not label the SAMPLE data"
    return sections, None


async def _gemini_investigation(facts: dict) -> tuple:
    prompt = (
        "You are the investigation step of TailLens Sentinel, a monitor for one Solana token. A monitoring rule fired and the "
        "research agent has just fetched fresh data with its tools. Using ONLY the JSON facts below, write four short plain-text "
        "sections, each starting on its own line with exactly one of these headings: 'What changed:', 'What the data shows:', "
        "'Possible explanations:', 'Unknowns:'. 'What changed' restates the alert events and their figures. 'What the data shows' "
        "describes only the fresh_data items and names the endpoint each came from. 'Possible explanations' must be hedged "
        "('may', 'could', 'is consistent with') - correlation is not causation, so never state a cause as fact; you may use the "
        "possible_explanations list. 'Unknowns' lists what could not be verified (see unknowns). Rules: copy figures exactly as "
        "written in the facts; never calculate, round, estimate or invent a number, and leave out any figure that is not in the "
        "facts. When you mention holder concentration, say which figure it is based on (the raw top-10 figure, or the top-10 "
        "share excluding identified LP/pool wallets) and never present an adjusted figure that is not in holder_concentration. "
        "Describe trading flow only as 'buys' and 'sells'; never accuse anyone of manipulation, a rug pull, a scam, fraud or "
        "dumping. No investment advice, no recommendations, no price predictions. If data_mode is SAMPLE, say the figures are "
        "SAMPLE data. No markdown, no bullet points.\n\nFACTS:\n" + json.dumps(facts, ensure_ascii=False)
    )
    return await _gemini_generate(prompt)


async def _sentinel_investigation(address: str, token: dict, alert_mode: str, events: list[dict],
                                  alert_checked_at: str | None, trigger: str, deadline: float) -> dict:
    """Run the Research Agent tools for one alert and build the report."""
    ctx = _agent_ctx(address)
    ctx["deadline"] = deadline
    observed_at = _now_iso()
    step, _overview = await _inv_tool(_tool_overview(ctx), "get_token_overview")  # not-found / upstream propagate
    ctx["steps"].append(step)
    if ctx.get("memo") is None:
        raise _AgentUpstream(CoinGeckoError("token overview unavailable"))
    if ctx["top_pool"]:
        ctx["scored"] = score_pool(ctx["top_pool"])
        ctx["steps"].append({"tool": "score_pool (risk engine)", "status": "ok", "detail": f"Main pool {ctx['top_pool'].get('name')}"})
    wanted: set = set()
    for e in events:
        wanted.update(_SENTINEL_INVESTIGATE_RULE_TOOLS.get(e["rule"], ()))
    jobs: dict = {}
    if "top_holders" in wanted:
        jobs["top_holders"] = _inv_tool(_tool_top_holders(ctx), "get_top_holders")
    if "mint_authorities" in wanted:
        jobs["mint_authorities"] = _inv_tool(_tool_mint_authorities(ctx), "get_mint_authorities")
    if "pool_ohlcv_1h" in wanted:
        jobs["pool_ohlcv_1h"] = _inv_tool(_tool_pool_ohlcv(ctx, "1H"), "get_pool_ohlcv (1H)")
    if "pool_ohlcv_24h" in wanted:
        jobs["pool_ohlcv_24h"] = _inv_tool(_tool_pool_ohlcv(ctx, "24H"), "get_pool_ohlcv (24H)")
    done = await asyncio.gather(*jobs.values()) if jobs else []
    results = dict(zip(jobs.keys(), done))
    for st, _res in done:
        ctx["steps"].append(st)
    activity, raw = None, {}
    if "pool_activity" in wanted and ctx.get("top_pool"):
        # related pool activity from the token's pools already fetched by the overview - no extra API call
        activity, raw = _ev_pool_activity(ctx["top_pool"], {"pools": ctx.get("pools") or []})
        ctx["steps"].append({"tool": "get_new_pool_activity (token pools)", "status": "sample" if ctx["mode"] == "sample" else "ok",
                             "detail": "Related pool activity from the token's pools fetched by get_token_overview (no extra API call)"})
    await _tool_risk_signals(ctx)
    ctx["steps"].append({"tool": "calculate_risk_signals", "status": "ok", "detail": "Python risk engine - the model never computes scores"})
    hb = _holder_breakdown(ctx["holders"], ctx.get("pools")) if results.get("top_holders") and ctx.get("holders") else None
    ctx["_inv_hb"] = hb
    evidence = _investigation_evidence(ctx, results, activity, hb)
    sample = ctx["mode"] == "sample"
    signals = ctx.get("signals") or {}
    facts = {
        "token": {"name": token.get("name") or _memo_value(ctx["memo"], "name"), "symbol": token.get("symbol") or _memo_value(ctx["memo"], "symbol")},
        "data_mode": "SAMPLE" if sample else "LIVE",
        # timestamps are kept out of the facts on purpose: their digits would widen the
        # grounding check, and the observation timestamp is set by Python, never by Gemini
        "alert": {"data_mode": alert_mode.upper(), "events": events},
        "fresh_data": [{"label": it["label"], "display": it["display"], "endpoint": it["endpoint"]} for it in evidence],
        "holder_concentration": _holder_facts(hb),
        "risk_engine": {"risk_signals": signals.get("risk") or [], "positive_signals": signals.get("positive") or []},
        "possible_explanations": _investigation_explanations(events, ctx, results, activity, raw, hb),
        "unknowns": _investigation_unknowns(events, ctx, alert_mode),
        "thresholds": _sentinel_facts({}, alert_mode, [])["thresholds"],
    }
    rules_sections = _rules_investigation_sections(facts, observed_at)
    text, model, note = None, None, None
    sections = None
    if not os.environ.get("GEMINI_API_KEY"):
        note = "Gemini unavailable (GEMINI_API_KEY not set)"
    else:
        budget = deadline - time.monotonic() - 2
        if budget < 3:
            note = "Gemini skipped to respect the investigation time budget"
        else:
            try:
                with _gemini_budget(min(20.0, budget)):
                    text, model = await asyncio.wait_for(_gemini_investigation(facts), timeout=min(20.0, budget))
            except asyncio.TimeoutError:
                text, model = None, "timed out inside the request deadline"
            if text:
                sections, note = _investigation_check_draft(text, facts)
            else:
                note = f"Gemini unavailable ({model})"
    if sections is not None and note is None:
        source, summary_mode = "gemini", "gemini"
        sections = dict(sections, observed_at=observed_at)
        label = "AI investigation by Google Gemini - checked against the tool data" + (" (SAMPLE data)" if sample else "")
        ctx["steps"].append({"tool": "write_investigation (Gemini)", "status": "ok", "detail": f"Google Gemini ({model}); draft passed grounding and wording checks"})
    else:
        source, summary_mode, model = "rules", "rule-based", None
        sections = rules_sections
        label = "Rule-based investigation summary" + (" (SAMPLE data)" if sample else "")
        ctx["steps"].append({"tool": "write_investigation (rule-based)", "status": "fallback" if text else "ok",
                             "detail": (note or "rule-based") + " - rule-based report from the same evidence"})
    return {
        "token_address": address,
        "token": facts["token"],
        "trigger": trigger,
        "mode": ctx["mode"],
        "data_label": "SAMPLE" if sample else "LIVE",
        "alert_mode": alert_mode,
        "alert_checked_at": alert_checked_at,
        "label": label,
        "source": source,
        "summary_mode": summary_mode,
        "model": model,
        "note": note,
        "sections": {k: sections.get(k) for k in SENTINEL_INVESTIGATE_SECTIONS},
        "evidence": evidence,
        "holder_concentration": hb,
        "steps": ctx["steps"],
        "facts": facts,
        "observed_at": observed_at,
        "generated_at": _now_iso(),
    }


@app.post("/api/sentinel/investigate")
async def api_sentinel_investigate(payload: dict, request: Request):
    """P1: run the Research Agent's tools for one Sentinel alert and return an
    evidence-based investigation report (Gemini-written and verified, or a
    labelled rule-based report). ``trigger`` is "auto" (warning / critical
    alerts only, 30-minute cooldown per token + rule) or "manual"."""
    if not isinstance(payload, dict):
        return JSONResponse({"error": "Invalid request payload"}, status_code=400)
    tok_in = payload.get("token") if isinstance(payload.get("token"), dict) else {}
    address = str(tok_in.get("address") or "").strip()
    if not address or not _addr_ok(address):
        return _bad_addr()
    events = _sentinel_clean_events(payload.get("events"))
    if events is None:
        return JSONResponse({"error": "events must be a non-empty list of Sentinel events"}, status_code=400)
    trigger = payload.get("trigger", "manual")
    if trigger not in ("auto", "manual"):
        return JSONResponse({"error": "trigger must be 'auto' or 'manual'"}, status_code=400)
    alert_mode = "sample" if payload.get("mode") == "sample" else "live"
    checked = payload.get("alert_checked_at")
    alert_checked_at = checked if isinstance(checked, str) and len(checked) <= 40 and _sn_time(checked) is not None else None
    token = {"name": str(tok_in.get("name") or "")[:60] or None, "symbol": str(tok_in.get("symbol") or "")[:20] or None}
    now = time.monotonic()
    auto_rules = sentinel_auto_investigate_rules(events)
    if trigger == "auto":
        if not auto_rules:
            return JSONResponse({"error": "Info-level alerts are not investigated automatically - use the Investigate button.",
                                 "reason": "info_manual_only"}, status_code=400)
        _investigate_cooldown_prune(now)
        if all(_investigate_cooling(address, r, now) > 0 for r in auto_rules):
            left = max(_investigate_cooling(address, r, now) for r in auto_rules)
            return JSONResponse({
                "status": "skipped", "reason": "cooldown", "retry_after_s": int(math.ceil(left)),
                "note": "Auto-investigation skipped: this token and rule were investigated automatically less than 30 minutes ago. "
                        "Use Re-run investigation to run it now.",
                "generated_at": _now_iso(),
            })
    limited = _ai_rate_check(request)  # shared with the other AI endpoints
    if limited is not None:
        return limited
    if trigger == "auto":
        for r in auto_rules:  # at most one automatic run per token + rule per cooldown window
            _SENTINEL_INVESTIGATE_COOLDOWN[(address, r)] = now
    started = time.monotonic()
    deadline = started + _SENTINEL_INVESTIGATE_DEADLINE_S
    try:
        report = await asyncio.wait_for(
            _sentinel_investigation(address, token, alert_mode, events, alert_checked_at, trigger, deadline),
            timeout=_SENTINEL_INVESTIGATE_DEADLINE_S,
        )
    except _AgentNotFound:
        return JSONResponse({"error": "Token not found on CoinGecko and not a built-in SAMPLE token - nothing to investigate."}, status_code=404)
    except _AgentUpstream as exc:
        return _cg_upstream_error(exc.exc) or JSONResponse({"error": "CoinGecko is temporarily unavailable - please retry the investigation."}, status_code=502)
    except asyncio.TimeoutError:
        return JSONResponse({"error": f"The investigation hit its {_SENTINEL_INVESTIGATE_DEADLINE_S:g}s time budget - please retry."}, status_code=504)
    except Exception as exc:  # noqa: BLE001 - never a bare 500; the alert itself is untouched
        return JSONResponse({"error": f"Investigation failed ({type(exc).__name__})"}, status_code=500)
    return JSONResponse({"status": "ok", "investigation": report, "generated_at": report["generated_at"]})

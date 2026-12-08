"""
PoolScout — Solana new-pool risk scout + token due-diligence agent powered by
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
import json
import os
import time

import httpx

from app.solana import SolanaRPCError, fetch_mint_info_rpc

from app.coingecko import (
    RANGE_PARAMS,
    CoinGeckoError,
    fetch_pool_ohlcv_live,
    fetch_pools_live,
    fetch_token_diligence_live,
    fetch_top_holders_live,
    get_sample_ohlcv,
    get_sample_pools,
    get_sample_pools_for_token,
    get_sample_token,
    list_sample_token_addresses,
)
from app.scoring import score_pool

app = FastAPI(title="PoolScout")

# ---------------------------------------------------------------------------
# Frontend — single-page app, light UI, five tabs (Scout / Diligence / Trends / Share / Summary).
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
button:active, button:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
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
<span class="word-pool">Pool</span><span class="word-scout">Scout</span>
</span>
<svg class="underline-stroke" viewBox="0 0 440 34" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<path d="M4,18 C70,30 150,6 220,16 C290,26 370,6 436,18" fill="none" stroke="#e8b23d" stroke-width="8" stroke-linecap="round" fill-opacity="0"/>
</svg>
</h1>
<p class="hero-tagline">Solana new-pool risk scout &amp; token due-diligence agent.</p>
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
<nav class="tabs">
<button id="tab-btn-scout" class="active" onclick="showTab('scout')">Scout</button>
<button id="tab-btn-diligence" onclick="showTab('diligence')">Diligence</button>
<button id="tab-btn-trends" onclick="showTab('trends')">Trends</button>
<button id="tab-btn-share" onclick="showTab('share')">Share</button>
<button id="tab-btn-summary" onclick="showTab('summary')">Summary</button>
</nav>
<main>
<div class="page" style="padding:0;">
<section id="tab-scout" class="tab-content active">
<div class="toolbar">
<button class="primary" onclick="loadScout()">Refresh daily brief</button>
<span class="muted" id="scout-status">Loading…</span>
<div class="filter-group" id="scout-filter-group">
<button class="active" data-filter="all" onclick="setVerdictFilter('all', this)">All</button>
<button data-filter="worth" onclick="setVerdictFilter('worth', this)">Lower risk signals</button>
<button data-filter="speculative" onclick="setVerdictFilter('speculative', this)">Mixed risk signals</button>
<button data-filter="avoid" onclick="setVerdictFilter('avoid', this)">Higher risk signals</button>
</div>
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
<div class="discover-bar">
<input type="text" id="scout-search" placeholder="Search by coin name or symbol..." oninput="onScoutSearch(this.value)">
<div class="filter-group" id="scout-source-filter">
<button class="active" data-src="all" onclick="setSourceFilter('all', this)">All coins</button>
<button data-src="imported" onclick="setSourceFilter('imported', this)">Imported</button>
<button data-src="liked" onclick="setSourceFilter('liked', this)">Liked</button>
</div>
<label class="muted">Sort <select id="scout-sort-select" class="trends-select" onchange="onScoutSortSelect(this.value)">
<option value="">Default</option>
<option value="score">Score</option>
<option value="liquidity">Liquidity</option>
<option value="volume">24h Volume</option>
<option value="age">Age</option>
<option value="price">Price</option>
</select></label>
</div>
<div class="import-panel" id="import-panel">
<input type="text" id="import-address" placeholder="Paste a Solana token address (contract address) to import any coin">
<button class="ai-run-btn" type="button" onclick="importCoin()">Import</button>
<span class="muted" id="import-status">Imported coins are marked in violet and stay saved in this browser.</span>
</div>
<div class="table-wrap reveal">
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
<div class="picker-controls">
<div class="filter-group" id="trends-source-filter">
<button class="active" data-src="all" onclick="setTrendsSourceFilter('all', this)">All</button>
<button data-src="imported" onclick="setTrendsSourceFilter('imported', this)">Imported</button>
<button data-src="liked" onclick="setTrendsSourceFilter('liked', this)">Liked</button>
</div>
<label class="muted">Sort <select id="trends-sort-select" class="trends-select" onchange="onTrendsSortSelect(this.value)">
<option value="default">Default</option>
<option value="price">Price</option>
<option value="score">Score</option>
</select></label>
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
<button class="ai-run-btn" type="button" onclick="renderShare()">Compare</button>
<button class="ai-run-btn" type="button" id="share-ai-btn" onclick="runShareAI()">Run AI investigation</button>
<span class="muted glass-note" id="share-status">Pick coins below — the same selection as Trends.</span>
</div>
<div class="table-wrap trends-pool-picker reveal">
<div class="trends-pool-picker-header">
<span class="label glass-note">Select coins (max 8, shared with Trends)</span>
</div>
<div class="picker-controls">
<div class="filter-group" id="share-source-filter">
<button class="active" data-src="all" onclick="setShareSourceFilter('all', this)">All</button>
<button data-src="imported" onclick="setShareSourceFilter('imported', this)">Imported</button>
<button data-src="liked" onclick="setShareSourceFilter('liked', this)">Liked</button>
</div>
<label class="muted">Sort <select id="share-sort-select" class="trends-select" onchange="onShareSortSelect(this.value)">
<option value="default">Default</option>
<option value="price">Price</option>
<option value="score">Score</option>
</select></label>
</div>
<div id="share-pool-list" class="muted">Load the Scout tab first to populate coins.</div>
</div>
<div class="share-grid">
<div class="table-wrap reveal share-chart-card">
<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;">
<div class="label glass-note">Share pie — each slice is that coin's share of the selected pools' total; thick black dashed lines mark the equal-share average</div>
<button type="button" id="share-avg-btn" class="avg-on" onclick="toggleShareAverage()">Market average: On</button>
</div>
<svg id="share-pie" width="100%" height="280" viewBox="0 0 280 280"></svg>
<div id="share-pie-legend"></div>
<div class="trends-tooltip" id="share-pie-tooltip" style="display:none;"></div>
</div>
<div class="table-wrap reveal share-chart-card">
<div class="label glass-note">Multiples — smallest selected coin counts as 100%</div>
<div id="share-bars"></div>
<div class="trends-tooltip" id="share-tooltip" style="display:none;"></div>
</div>
</div>
<div class="memo-card wide reveal" id="share-ai-card" style="display:none">
<div class="label">AI investigation <span class="muted" id="share-ai-source"></span></div>
<div id="share-ai-output"></div>
</div>
</section>
<section id="tab-summary" class="tab-content">
<div class="toolbar">
<span class="label" style="font-size:15px;color:var(--text);text-transform:none;letter-spacing:0;">AI Summary</span>
<div class="filter-group" id="summary-mode-group">
<button class="active" data-smode="auto" onclick="setSummaryMode('auto', this)">Top 10 outstanding</button>
<button data-smode="custom" onclick="setSummaryMode('custom', this)">My picks</button>
</div>
<button class="ai-run-btn" id="summary-ai-btn" type="button" onclick="generateSummary()">Generate AI summary</button>
<span class="muted" id="summary-status">Stats for the 10 most outstanding coins in the current feed.</span>
</div>
<div class="table-wrap trends-pool-picker reveal" id="summary-picker-wrap" style="display:none">
<div class="trends-pool-picker-header">
<span class="label">Select coins (max 10)</span>
</div>
<div class="picker-controls">
<div class="filter-group" id="summary-source-filter">
<button class="active" data-src="all" onclick="setSummarySourceFilter('all', this)">All</button>
<button data-src="imported" onclick="setSummarySourceFilter('imported', this)">Imported</button>
<button data-src="liked" onclick="setSummarySourceFilter('liked', this)">Liked</button>
</div>
<label class="muted">Sort <select id="summary-sort-select" class="trends-select" onchange="onSummarySortSelect(this.value)">
<option value="default">Default</option>
<option value="price">Price</option>
<option value="score">Score</option>
</select></label>
</div>
<div id="summary-pool-list" class="muted">Load the Scout tab first to populate coins.</div>
</div>
<div id="summary-stats"></div>
<div class="memo-card wide reveal" id="summary-ai-card" style="display:none">
<div class="label">AI summary <span class="muted" id="summary-ai-source"></span></div>
<div id="summary-ai-output"></div>
</div>
<p class="muted" id="summary-notes" style="white-space:pre-line;"></p>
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
<tr><th>Pool</th><th>Liquidity</th><th>24h Volume</th><th>Price</th><th>Age</th></tr>
</thead>
<tbody id="detail-pools-body"></tbody>
</table>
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
function verdictMatchesFilter(verdict) {
if (scoutFilter === 'all') return true;
if (scoutFilter === 'worth') return verdict === 'Lower risk signals';
if (scoutFilter === 'speculative') return verdict === 'Mixed risk signals';
if (scoutFilter === 'avoid') return verdict !== 'Lower risk signals' && verdict !== 'Mixed risk signals';
return true;
}
function setVerdictFilter(filter, btnEl) {
scoutFilter = filter;
document.querySelectorAll('#scout-filter-group button').forEach(b => b.classList.remove('active'));
if (btnEl) btnEl.classList.add('active');
renderScoutTable();
}
function getSortValue(pool, field) {
if (field === 'score') return rescore(pool).score;
if (field === 'liquidity') return Number(pool.liquidity_usd) || 0;
if (field === 'age') return Number(pool.age_hours) || 0;
if (field === 'volume') return Number(pool.volume_24h_usd) || 0;
if (field === 'price') return Number(pool.price_usd) || 0;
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
// reloads on the same device/browser. Search + source filter + unified sort
// live in the discover bar; Trends and Share pickers share the same helpers.
// ---------------------------------------------------------------------------
const LS_IMPORTS_KEY = 'poolscout_imports_v1';
const LS_LIKES_KEY = 'poolscout_likes_v1';
let importedPools = [];
let likedKeys = new Set();
let persistedLoaded = false;
let scoutSearchQuery = '';
let scoutSourceFilter = 'all';
let trendsSourceFilter = 'all';
let trendsSortMode = 'default';

function coinKey(p) { return (p && (p.token_address || p.address)) || ''; }
function loadPersisted() {
if (persistedLoaded) return;
persistedLoaded = true;
try { importedPools = JSON.parse(localStorage.getItem(LS_IMPORTS_KEY) || '[]'); } catch (e) { importedPools = []; }
try { likedKeys = new Set(JSON.parse(localStorage.getItem(LS_LIKES_KEY) || '[]')); } catch (e) { likedKeys = new Set(); }
}
function saveImports() { try { localStorage.setItem(LS_IMPORTS_KEY, JSON.stringify(importedPools)); } catch (e) {} }
function saveLikes() { try { localStorage.setItem(LS_LIKES_KEY, JSON.stringify(Array.from(likedKeys))); } catch (e) {} }
function poolIsImported(p) { return !!p.imported || importedPools.some(x => coinKey(x) === coinKey(p)); }
function isLiked(p) { return likedKeys.has(coinKey(p)); }
function findPoolByAddress(addr) {
return scoutData.find(p => p.address === addr) || (trendsExtraPools.get(addr) || null) || importedPools.find(p => p.address === addr) || null;
}
function toggleLike(addr, ev) {
if (ev) ev.stopPropagation();
const pool = findPoolByAddress(addr);
if (!pool) return;
const key = coinKey(pool);
if (likedKeys.has(key)) likedKeys.delete(key); else likedKeys.add(key);
saveLikes();
renderScoutTable();
renderTrendsPoolPicker();
if (typeof renderSharePicker === 'function') renderSharePicker();
}
function removeImport(addr) {
const pool = findPoolByAddress(addr);
importedPools = importedPools.filter(p => p.address !== addr);
saveImports();
scoutData = scoutData.filter(p => p.address !== addr);
if (pool) trendsSelectedPools.delete(addr);
renderScoutTable();
renderTrendsPoolPicker();
if (typeof renderSharePicker === 'function') renderSharePicker();
}
function onScoutSearch(value) { scoutSearchQuery = (value || '').trim().toLowerCase(); renderScoutTable(); }
function setSourceFilter(mode, btn) {
scoutSourceFilter = mode;
document.querySelectorAll('#scout-source-filter button').forEach(b => b.classList.toggle('active', b === btn));
renderScoutTable();
}
function onScoutSortSelect(field) {
if (!field) { scoutSort.field = null; }
else { scoutSort.field = field; scoutSort.dir = -1; }
updateSortIndicators();
renderScoutTable();
}
function toggleImportPanel() {
const panel = document.getElementById('import-panel');
panel.style.display = panel.style.display === 'none' ? '' : 'none';
if (panel.style.display === '') document.getElementById('import-address').focus();
}
async function importCoin() {
const input = document.getElementById('import-address');
const status = document.getElementById('import-status');
const addr = (input.value || '').trim();
if (!addr) { status.textContent = 'Paste a token address first.'; return; }
status.textContent = 'Importing...';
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
status.textContent = 'Imported ' + pool.name + ' — it will stay here on your next visit.';
input.value = '';
renderScoutTable();
renderTrendsPoolPicker();
if (typeof renderSharePicker === 'function') renderSharePicker();
} catch (err) {
status.textContent = 'Could not import that address: ' + err.message;
}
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
function applyPickerView(list, filter, sortMode) {
let out = list.slice();
if (filter === 'imported') out = out.filter(p => poolIsImported(p));
if (filter === 'liked') out = out.filter(p => isLiked(p));
if (sortMode === 'price') out.sort((a, b) => (Number(b.price_usd) || 0) - (Number(a.price_usd) || 0));
if (sortMode === 'score') out.sort((a, b) => rescore(b).score - rescore(a).score);
return out;
}

function renderScoutTable() {
const body = document.getElementById('scout-body');
body.innerHTML = '';
if (scoutData.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="8" class="empty-state"><span class="big-icon">🔍</span>No pools returned right now — try refreshing in a moment.</td></tr>';
return;
}
let rows = scoutData.filter(p => verdictMatchesFilter(rescore(p).verdict));
if (scoutSourceFilter === 'imported') rows = rows.filter(p => poolIsImported(p));
if (scoutSourceFilter === 'liked') rows = rows.filter(p => isLiked(p));
if (scoutSearchQuery) {
rows = rows.filter(p => (p.name || '').toLowerCase().includes(scoutSearchQuery) || (p.token_symbol || '').toLowerCase().includes(scoutSearchQuery) || (p.token_name || '').toLowerCase().includes(scoutSearchQuery));
}
if (scoutSort.field) {
rows = rows.slice().sort((a, b) => (getSortValue(a, scoutSort.field) - getSortValue(b, scoutSort.field)) * scoutSort.dir);
}
if (rows.length === 0) {
body.innerHTML = '<tr class="empty-row"><td colspan="8" class="empty-state"><span class="big-icon">🗂️</span>No pools match this filter.</td></tr>';
return;
}
rows.forEach(pool => {
const tr = document.createElement('tr');
if (poolIsImported(pool)) tr.classList.add('imported-row');
const rs = rescore(pool);
const txns = pool.txns_24h || {};
tr.innerHTML = `
<td data-label="Pool"><strong class="pool-name-link" onclick="openTokenDetailFromScout('${addrParam(pool.address)}')">${escHtml(pool.name)}</strong>${poolIsImported(pool) ? '<span class="imported-badge">Imported</span>' : ''}<div class="addr-row"><span class="addr-text">${escHtml(pool.address)}</span><button class="copy-btn" type="button" data-copy="${pool.address}" onclick="copyAddress(this); event.stopPropagation();" title="Copy address">⧉</button></div><div class="pool-actions"><button class="action-pill" type="button" onclick="openTokenDetailFromScout('${addrParam(pool.address)}')">Diligence</button><button class="action-pill trends-pill" type="button" onclick="addToTrends('${addrParam(pool.address)}'); event.stopPropagation();">+ Trends</button><button class="like-btn${isLiked(pool) ? ' liked' : ''}" type="button" onclick="toggleLike('${addrParam(pool.address)}', event)" title="Like this coin" aria-label="Like this coin"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z"/></svg></button>${poolIsImported(pool) ? '<button class="action-pill" type="button" data-remove="' + pool.address + '">Remove</button>' : ''}</div></td>
<td data-label="Score"><span class="score">${fmtScore(rs.score)}</span>${breakdownChips(pool)}</td>
<td data-label="Verdict"><span class="verdict ${verdictClass(rs.verdict)}">${rs.verdict}</span>
<ul class="reasons">${rs.reasons.map(r => '<li>' + escHtml(r) + '</li>').join('')}</ul>
</td>
<td data-label="Liquidity">${fmtUsd(pool.liquidity_usd)}</td>
<td data-label="Age">${fmtHours(pool.age_hours)}</td>
<td data-label="24h Volume">${fmtUsd(pool.volume_24h_usd)}</td>
<td data-label="24h Txns">${(txns.buys ?? 'n/a')} buys / ${(txns.sells ?? 'n/a')} sells</td>
<td data-label="Source" class="muted">${escHtml(pool.source)}</td>
`;
const removeBtn = tr.querySelector('[data-remove]');
if (removeBtn) removeBtn.addEventListener('click', (e) => { e.stopPropagation(); removeImport(pool.address); });
tr.addEventListener('click', () => openTokenDetailFromScout(pool.address));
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
const __now = new Date();
const __ts = String(__now.getHours()).padStart(2, '0') + ':' + String(__now.getMinutes()).padStart(2, '0') + ':' + String(__now.getSeconds()).padStart(2, '0');
status.textContent = (data.mode === 'live' ? 'Live from CoinGecko' : 'SAMPLE data') + ' · ' + data.pools.length + ' pools · updated ' + __ts;
scoutData = data.pools;
mergeImportedIntoScout();
updateHeroStats(data);
renderScoutTable();
renderTrendsPoolPicker();
if (typeof renderSummaryPicker === 'function') renderSummaryPicker();
} catch (err) {
status.textContent = 'Failed to load scout data.';
body.innerHTML = '<tr class="empty-row"><td colspan="8" class="empty-state"><span class="big-icon">⚠️</span>Could not reach the PoolScout backend. ' + err + '</td></tr>';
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
const pool = scoutData.find(p => p.address === address);
const target = (pool && pool.token_address) || address;
document.getElementById('token-address').value = target;
showTab('diligence');
loadDiligence();
}

function addToTrends(address) {
const pool = scoutData.find(p => p.address === address);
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
Object.entries(memoFields).forEach(([key, field]) => {
const card = document.createElement('div');
card.className = 'memo-card';
const label = key.replace(/_/g, ' ');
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
// (trendsSelectedPools). Pie compares shares (dashed overlay = market
// average, i.e. equal shares); bars show multiples of the smallest selected
// coin (= 100%). Metric switch: market share (liquidity) or value (price).
// ---------------------------------------------------------------------------
let shareMetric = 'share';
let showShareAverage = true;
let shareSourceFilter = 'all';
let shareSortMode = 'default';

function initShare() {
loadPersisted(); renderSharePicker(); renderShare();
requestAnimationFrame(moveShareThumb);
setTimeout(moveShareThumb, 300);
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => moveShareThumb());
}
window.addEventListener('resize', () => moveShareThumb());
function moveShareThumb() {
const active = document.querySelector('.glass-switch button.active');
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
function setShareSourceFilter(mode, btn) {
shareSourceFilter = mode;
document.querySelectorAll('#share-source-filter button').forEach(b => b.classList.toggle('active', b === btn));
renderSharePicker();
}
function onShareSortSelect(mode) { shareSortMode = mode; renderSharePicker(); }
function renderSharePicker() {
const container = document.getElementById('share-pool-list');
if (!container) return;
const all = pickerPools();
if (all.length === 0) { container.innerHTML = '<span class="muted">Load the Scout tab first to populate coins.</span>'; return; }
const view = applyPickerView(all, shareSourceFilter, shareSortMode);
if (view.length === 0) { container.innerHTML = '<span class="muted">No coins match this filter.</span>'; return; }
container.innerHTML = view.map(pool => {
const checked = trendsSelectedPools.has(pool.address) ? 'checked' : '';
const tag = poolIsImported(pool) ? ' <span class="imported-badge">Imported</span>' : '';
return '<label class="trends-pool-label"><input type="checkbox" value="' + escHtml(pool.address) + '" ' + checked + ' onchange="onTrendsPoolToggle(this)">' + escHtml(pool.name) + tag + '</label>';
}).join('');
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
function renderShare() {
const pieSvg = document.getElementById('share-pie');
if (!pieSvg) return;
const legend = document.getElementById('share-pie-legend');
const bars = document.getElementById('share-bars');
const status = document.getElementById('share-status');
const pools = selectedSharePools();
if (pools.length === 0) {
pieSvg.innerHTML = '';
legend.innerHTML = '<span class="muted">Select at least one coin above.</span>';
bars.innerHTML = '<span class="muted">Select at least one coin above.</span>';
status.textContent = 'Pick coins below — the same selection as Trends.';
return;
}
const entries = pools.map(pool => ({ pool: pool, value: shareValueOf(pool) }));
const total = entries.reduce((a, x) => a + x.value, 0);
let slices;
if (entries.length === 1) {
const marketTotal = pickerPools().reduce((a, p) => a + shareValueOf(p), 0);
const rest = Math.max(marketTotal - entries[0].value, 0);
slices = [
{ label: entries[0].pool.name, value: entries[0].value, color: TRENDS_COLORS[0] },
{ label: 'Rest of market', value: rest, color: 'rgba(120, 120, 140, 0.35)' }
];
} else {
slices = entries.map((x, i) => ({ label: x.pool.name, value: x.value, color: TRENDS_COLORS[i % TRENDS_COLORS.length] }));
}
const sliceTotal = slices.reduce((a, x) => a + x.value, 0) || 1;
const cx = 140, cy = 140;
let svg = '';
let angle = 0;
slices.forEach(sl => {
const sweep = sl.value / sliceTotal * 360;
const pctTxt = (sl.value / sliceTotal * 100).toFixed(2);
const valTxt = shareMetric === 'share' ? fmtUsd(sl.value) + ' liquidity' : 'price ' + fmtPrice(sl.value);
const tip = escHtml(sl.label + ' — ' + pctTxt + '% · ' + valTxt);
const d = pieWedgePath(cx, cy, 102, angle, angle + sweep);
svg += d ? '<path data-tip="' + tip + '" d="' + d + '" fill="' + sl.color + '" fill-opacity="0.85" stroke="rgba(255, 255, 255, 0.8)" stroke-width="1.5"></path>'
: '<circle data-tip="' + tip + '" cx="' + cx + '" cy="' + cy + '" r="102" fill="' + sl.color + '" fill-opacity="0.85"></circle>';
angle += sweep;
});
if (showShareAverage && slices.length > 1) {
const n = slices.length;
for (let i = 0; i < n; i++) {
const a = (i * 360 / n - 90) * Math.PI / 180;
const x = cx + 102 * Math.cos(a), y = cy + 102 * Math.sin(a);
svg += '<line x1="' + cx + '" y1="' + cy + '" x2="' + x.toFixed(2) + '" y2="' + y.toFixed(2) + '" stroke="#14141c" stroke-width="2.6" stroke-dasharray="7 5"></line>';
}
}
svg += '<defs><radialGradient id="pieGlass" cx="35%" cy="28%" r="80%"><stop offset="0%" stop-color="rgba(255, 255, 255, 0.5)"></stop><stop offset="45%" stop-color="rgba(255, 255, 255, 0.12)"></stop><stop offset="100%" stop-color="rgba(255, 255, 255, 0)"></stop></radialGradient></defs><circle cx="' + cx + '" cy="' + cy + '" r="102" fill="url(#pieGlass)" pointer-events="none"></circle>';
pieSvg.innerHTML = svg;
const pieTip = document.getElementById('share-pie-tooltip');
if (pieTip) {
pieSvg.querySelectorAll('[data-tip]').forEach(el => {
el.addEventListener('mousemove', e => {
pieTip.style.display = '';
pieTip.textContent = el.getAttribute('data-tip');
const host = pieTip.parentElement.getBoundingClientRect();
pieTip.style.left = (e.clientX - host.left + 12) + 'px';
pieTip.style.top = (e.clientY - host.top + 12) + 'px';
});
el.addEventListener('mouseleave', () => { pieTip.style.display = 'none'; });
});
}
legend.innerHTML = slices.map(sl => {
const pct = (sl.value / sliceTotal * 100).toFixed(2);
const valLabel = shareMetric === 'share' ? fmtUsd(sl.value) + ' liquidity' : 'price ' + fmtPrice(sl.value);
return '<div style="margin:4px 0;font-size:12.5px;"><span style="display:inline-block;width:10px;height:10px;border-radius:3px;background:' + sl.color + ';margin-right:7px;"></span>' + escHtml(sl.label) + ' — <strong>' + pct + '%</strong> <span class="muted">(' + valLabel + ')</span></div>';
}).join('');
const positives = entries.map(x => x.value).filter(v => v > 0);
const base = positives.length ? Math.min.apply(null, positives) : 0;
const max = positives.length ? Math.max.apply(null, positives) : 0;
const avg = entries.length ? total / entries.length : 0;
const avgPct = max > 0 ? (avg / max * 100) : 0;
bars.innerHTML = entries.map((x, i) => {
const color = TRENDS_COLORS[i % TRENDS_COLORS.length];
const widthPct = max > 0 ? (x.value / max * 100) : 0;
const mult = base > 0 ? (x.value / base) : 0;
const sharePct = total > 0 ? (x.value / total * 100) : 0;
const tip = shareMetric === 'share'
? x.pool.name + ' — liquidity ' + fmtUsd(x.pool.liquidity_usd) + ' · ' + sharePct.toFixed(2) + '% of selected · ' + mult.toFixed(2) + 'x the smallest'
: x.pool.name + ' — price ' + fmtPrice(x.pool.price_usd) + ' · ' + mult.toFixed(2) + 'x the smallest';
const avgLine = showShareAverage ? '<span class="share-avg-line" style="left:' + avgPct + '%;"></span>' + (i === entries.length - 1 ? '<span class="share-avg-tag" style="left:' + avgPct + '%;">avg · ' + (base > 0 ? (avg / base).toFixed(2) : '0') + 'x</span>' : '') : '';
return '<div class="share-bar-row"><span>' + escHtml(x.pool.name) + '</span><div class="share-bar-track"><div class="share-bar-fill" data-tip="' + escHtml(tip) + '" style="width:' + widthPct + '%;background-color:' + color + ';"></div>' + avgLine + '</div><span>' + mult.toFixed(2) + 'x · ' + (base > 0 ? (x.value / base * 100).toFixed(0) : '0') + '%</span></div>';
}).join('');
const tooltip = document.getElementById('share-tooltip');
bars.querySelectorAll('.share-bar-fill').forEach(fill => {
fill.addEventListener('mousemove', e => {
tooltip.style.display = '';
tooltip.textContent = fill.getAttribute('data-tip');
const host = tooltip.parentElement.getBoundingClientRect();
tooltip.style.left = (e.clientX - host.left + 12) + 'px';
tooltip.style.top = (e.clientY - host.top + 12) + 'px';
});
fill.addEventListener('mouseleave', () => { tooltip.style.display = 'none'; });
});
status.textContent = entries.length + ' coin(s) selected · metric: ' + (shareMetric === 'share' ? 'liquidity share among selected pools' : 'unit price comparison') + (showShareAverage ? ' · equal-share average shown as dashed' : '');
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
src.textContent = data.source === 'gemini' ? '- written by Gemini from the share data' : '- rule-based summary (Gemini unavailable)';
out.innerHTML = data.text.split(String.fromCharCode(10)).filter(function(l) { return l.trim(); }).map(function(par) {
const esc = escHtml(par);
const bolded = esc.replace(/^(Comparison:|Watch-outs:)/, '<strong>$1</strong>');
return '<p style="margin:8px 0 0;">' + bolded + '</p>';
}).join('');
} catch (err) {
src.textContent = '';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">The investigation failed: ' + escHtml(err.message) + '</p>';
} finally {
btn.disabled = false;
btn.textContent = original;
}
}

function setTrendsSourceFilter(mode, btn) {
trendsSourceFilter = mode;
document.querySelectorAll('#trends-source-filter button').forEach(b => b.classList.toggle('active', b === btn));
renderTrendsPoolPicker();
}
function onTrendsSortSelect(mode) { trendsSortMode = mode; renderTrendsPoolPicker(); }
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
const viewPools = applyPickerView(pickerPools(), trendsSourceFilter, trendsSortMode);
if (viewPools.length === 0) {
container.innerHTML = '<span class="muted">No pools match this filter.</span>';
renderTrendsLiquidityStrip();
return;
}
container.innerHTML = viewPools.map(pool => {
const checked = trendsSelectedPools.has(pool.address) ? 'checked' : '';
const tag = poolIsImported(pool) ? ' <span class="imported-badge">Imported</span>' : (!scoutPools.some(p => p.address === pool.address) ? ' <span class="muted">(from token page)</span>' : '');
return '<label class="trends-pool-label"><input type="checkbox" value="' + escHtml(pool.address) + '" ' + checked + ' onchange="onTrendsPoolToggle(this)">' + escHtml(pool.name) + tag + '</label>';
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
if (typeof renderSharePicker === 'function') { renderSharePicker(); renderShare(); }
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
item.appendChild(document.createTextNode((s.name || s.address) + ' (' + (s.mode === 'sample' ? 'SAMPLE' : 'live') + ')'));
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
parts.push('<path id="' + sanitizeId(s.address) + '" data-address="' + s.address + '" d="' + d + '" fill="none" stroke="' + color + '" stroke-width="' + strokeWidth + '" opacity="' + opacity + '" style="transition: opacity 0.15s ease;" />');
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
? (s.insufficient_history ? 'n/a — insufficient history' : 'n/a')
: (s.pct_change >= 0 ? '+' : '') + s.pct_change.toFixed(2) + '%';
const sourceBadge = s.mode === 'sample' ? 'SAMPLE' : 'live';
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
btn.disabled = true;
const original = btn.textContent;
btn.textContent = 'Investigating...';
out.innerHTML = '<p class="muted" style="margin:8px 0 0;">The agent is reading the chart data...</p>';
try {
const res = await fetch('/api/trends/explain', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ addresses: addresses, metric: document.getElementById('trends-metric-select').value, range: trendsSelectedRange }) });
const data = await res.json();
if (data.error) throw new Error(data.error);
src.textContent = data.source === 'gemini' ? '- written by Gemini from the chart data' : '- rule-based summary (Gemini unavailable)';
out.innerHTML = data.text.split(String.fromCharCode(10)).filter(function(l) { return l.trim(); }).map(function(par) {
const esc = escHtml(par);
const bolded = esc.replace(/^(Comparison:|Watch-outs:)/, '<strong>$1</strong>');
return '<p style="margin:8px 0 0;">' + bolded + '</p>';
}).join('');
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
  ['liquidity_usd', 'Liquidity'],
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
  const pool = scoutData.find(p => p.address === poolAddress);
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
  document.getElementById('detail-pools-body').innerHTML = '<tr class="skeleton-row"><td colspan="5"><div class="skeleton-bar"></div></td></tr>';
  document.getElementById('detail-chart-status').textContent = 'Loading…';
  renderDetailChartEmpty();
  renderDetailStatSkeleton();
  try {
    const res = await fetch('/api/diligence/' + encodeURIComponent(tokenAddress));
    const data = await res.json();
    if (data.error) {
      document.getElementById('detail-error').textContent = data.error;
      document.getElementById('detail-stat-grid').innerHTML = '';
      document.getElementById('detail-pools-body').innerHTML = '<tr class="empty-row"><td colspan="5" class="empty-state">No pools found for this token.</td></tr>';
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
    card.innerHTML = `
<div class="label">${label}</div>
<div class="value" data-stat-key="${key}">${value}</div>
<div class="source">source: ${source}</div>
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

function renderDetailPoolsTable(pools) {
  (pools || []).forEach(p => { if (p && p.address) trendsExtraPools.set(p.address, { address: p.address, name: p.name, liquidity_usd: p.liquidity_usd }); });
  const mainPool = (pools || []).reduce((best, p) => (p && (best === null || (p.liquidity_usd || 0) > (best.liquidity_usd || 0)) ? p : best), null);
  detailMainPoolAddress = mainPool ? mainPool.address : null;
  const body = document.getElementById('detail-pools-body');
  if (!pools || pools.length === 0) {
    body.innerHTML = '<tr class="empty-row"><td colspan="5" class="empty-state">No pools found for this token.</td></tr>';
    return;
  }
  body.innerHTML = pools.map(p => `
<tr>
<td data-label="Pool"><strong>${escHtml(p.name)}</strong><div class="addr-row"><span class="addr-text">${escHtml(p.address)}</span><button class="copy-btn" type="button" data-copy="${escHtml(p.address)}" onclick="copyAddress(this)" title="Copy address">⧉</button></div></td>
<td data-label="Liquidity">${fmtUsd(p.liquidity_usd)}</td>
<td data-label="24h Volume">${fmtUsd(p.volume_24h_usd)}</td>
<td data-label="Price">${fmtMemoValue('price_usd', p.price_usd)}</td>
<td data-label="Age">${fmtHours(p.age_hours)}</td>
</tr>
`).join('');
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
  const limits = 'This is a single-point-in-time snapshot of public market data. PoolScout does not check holder concentration, mint or freeze authority, or contract code, so a high score cannot rule out those risks.';
  return '<div class="agent-notes"><div class="agent-notes-title">Agent notes</div>' +
    '<div><strong>Observation:</strong> ' + obs + '</div>' +
    '<div><strong>Interpretation:</strong> ' + interp + '</div>' +
    '<div><strong>Limits:</strong> ' + limits + '</div></div>';
}


function escHtml(t) {
  return String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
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
  } catch (e) {
    out.innerHTML = '<p class="agent-error">Agent request failed: ' + escHtml(e) + '</p>';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run AI investigation';
  }
}
function renderAgentReport(d) {
  const stepChips = (d.steps || []).map(st => {
    const mark = st.status === 'ok' ? '✓' : (st.status === 'sample' ? '◐' : '✗');
    return '<span class="agent-step agent-step-' + st.status + '">' + mark + ' ' + escHtml(st.tool) + '</span>';
  }).join('');
  const sigCol = (title, items, cls) => '<div class="sig-col"><h5 class="' + cls + '">' + title + '</h5>' + (items && items.length ? '<ul>' + items.map(i => '<li>' + escHtml(i) + '</li>').join('') + '</ul>' : '<p class="muted">None observed.</p>') + '</div>';
  const conf = d.data_confidence || {};
  const expl = String((d.explanation || {}).text || '').split('\\n').filter(l => l.trim()).map(l => {
    const m = l.match(/^(Observation|Interpretation|Risks|Limits):\\s*(.*)$/);
    return m ? '<p><strong>' + m[1] + ':</strong> ' + escHtml(m[2]) + '</p>' : '<p>' + escHtml(l) + '</p>';
  }).join('');
  return '<div class="agent-steps">' + stepChips + '</div>' +
    '<div class="agent-meta muted">Mode: ' + escHtml(d.mode) + ' · Data confidence: <strong>' + escHtml(conf.level || 'n/a') + '</strong> (' + (conf.present ?? 0) + '/' + (conf.total ?? 5) + ' core fields present)' + (d.price_change_24h_pct != null ? ' · Main pool 24h price change: ' + d.price_change_24h_pct + '%' : '') + (d.agent_mode === 'function-calling' ? ' · Planning: Gemini function calling (model-chosen tools)' : '') + '</div>' +
    '<div class="signals-grid">' + sigCol('Risk signals', (d.signals || {}).risk, 'sig-risk') + sigCol('Positive signals', (d.signals || {}).positive, 'sig-pos') + sigCol('Unknowns', (d.signals || {}).unknowns, 'sig-unk') + '</div>' +
    '<div class="agent-expl"><div class="agent-expl-head">Research summary · ' + ((d.explanation || {}).source === 'gemini' ? 'AI-generated by Google Gemini from the data above' : 'Rule-based summary (Gemini not configured)') + '</div>' + expl + '</div>';
}

function renderDetailScoutRisk(tokenAddress) {
  const card = document.getElementById('detail-scout-risk-card');
  const matches = (scoutData || []).filter(p => p.token_address === tokenAddress);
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
let summaryMode = 'auto';
let summarySelected = new Set();
let summarySourceFilter = 'all';
let summarySortMode = 'default';
let summaryStatsLoaded = false;
const SUMMARY_MAX_PICKS = 10;

function initSummary() {
renderSummaryPicker();
if (!summaryStatsLoaded) loadSummaryStats();
}
function setSummaryMode(mode, btn) {
summaryMode = mode;
document.querySelectorAll('#summary-mode-group button').forEach(b => b.classList.toggle('active', b === btn));
document.getElementById('summary-picker-wrap').style.display = mode === 'custom' ? '' : 'none';
document.getElementById('summary-ai-card').style.display = 'none';
if (mode === 'custom') { renderSummaryPicker(); loadSummaryStats(); }
else loadSummaryStats();
}
function setSummarySourceFilter(mode, btn) {
summarySourceFilter = mode;
document.querySelectorAll('#summary-source-filter button').forEach(b => b.classList.toggle('active', b === btn));
renderSummaryPicker();
}
function onSummarySortSelect(mode) { summarySortMode = mode; renderSummaryPicker(); }
function renderSummaryPicker() {
const container = document.getElementById('summary-pool-list');
if (!container) return;
const all = pickerPools();
if (all.length === 0) { container.innerHTML = '<span class="muted">Load the Scout tab first to populate coins.</span>'; return; }
const view = applyPickerView(all, summarySourceFilter, summarySortMode);
if (view.length === 0) { container.innerHTML = '<span class="muted">No coins match this filter.</span>'; return; }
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
loadSummaryStats();
}
function summaryPayload() {
if (summaryMode !== 'custom') return { selection: 'auto' };
const addresses = Array.from(summarySelected);
const pools = addresses.map(a => pickerPools().find(p => p.address === a)).filter(Boolean);
return { selection: 'custom', addresses: addresses, pools: pools };
}
function trendCell(t) {
if (!t || !t.direction || t.direction === 'unknown') return '<span class="muted">no history</span>';
const cls = t.direction === 'up' ? 'trend-up' : (t.direction === 'down' ? 'trend-down' : 'trend-flat');
const arrow = t.direction === 'up' ? '↑' : (t.direction === 'down' ? '↓' : '→');
return '<span class="' + cls + '">' + arrow + ' ' + escHtml(t.display || '') + '</span>';
}
function renderSummaryStats(pack) {
const wrap = document.getElementById('summary-stats');
if (!pack || !pack.coins || pack.coins.length === 0) {
wrap.innerHTML = '<div class="memo-card wide"><p class="muted" style="margin:0;">No coins to summarise right now.</p></div>';
document.getElementById('summary-notes').textContent = '';
return;
}
let html = '<div class="table-wrap"><table><thead><tr><th>Coin</th><th>Price</th><th>24h</th><th>24h Volume</th><th>Liquidity</th><th>Age</th><th>Score / Verdict</th><th>Trend 24H</th><th>Trend 7D</th></tr></thead><tbody>';
pack.coins.forEach(c => {
const chips = (c.picked_for || []).map(p => '<span class="pick-chip">' + escHtml(p.label) + '</span>').join('');
html += '<tr>' +
'<td data-label="Coin"><strong>' + escHtml(c.name) + '</strong><div>' + chips + '</div></td>' +
'<td data-label="Price">' + escHtml(c.display.price) + '</td>' +
'<td data-label="24h">' + escHtml(c.display.change_24h) + '</td>' +
'<td data-label="24h Volume">' + escHtml(c.display.volume_24h) + '</td>' +
'<td data-label="Liquidity">' + escHtml(c.display.liquidity) + '</td>' +
'<td data-label="Age">' + escHtml(c.display.age) + '</td>' +
'<td data-label="Score / Verdict"><span class="score">' + (c.score ?? 'n/a') + '</span> <span class="verdict ' + verdictClass(c.verdict || '') + '">' + escHtml(c.verdict || '') + '</span></td>' +
'<td data-label="Trend 24H">' + trendCell((c.trends || {})['24H']) + '</td>' +
'<td data-label="Trend 7D">' + trendCell((c.trends || {})['7D']) + '</td>' +
'</tr>';
});
html += '</tbody></table></div>';
wrap.innerHTML = html;
document.getElementById('summary-notes').textContent = (pack.notes || []).join('\\n');
const status = document.getElementById('summary-status');
status.textContent = (pack.mode === 'live' ? 'Live from CoinGecko' : 'SAMPLE data') + ' · ' + pack.coins.length + ' coins' + (pack.selection === 'custom' ? ' (your picks)' : ' (top 10 outstanding)') + (pack.cached ? ' · cached' : '');
}
async function summaryFetch(ai) {
const status = document.getElementById('summary-status');
if (summaryMode === 'custom' && summarySelected.size === 0) {
status.textContent = 'Tick at least one coin above, or switch to Top 10 outstanding.';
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
try {
status.textContent = 'Computing stats…';
const data = await summaryFetch(false);
if (!data) return;
summaryStatsLoaded = true;
renderSummaryStats(data.stats);
} catch (err) {
status.textContent = 'Summary stats failed: ' + err.message;
}
}
async function generateSummary() {
const btn = document.getElementById('summary-ai-btn');
const status = document.getElementById('summary-status');
btn.disabled = true;
try {
status.textContent = 'Computing stats, then writing the summary…';
const data = await summaryFetch(true);
if (!data) return;
summaryStatsLoaded = true;
renderSummaryStats(data.stats);
const s = data.summary;
const card = document.getElementById('summary-ai-card');
card.style.display = '';
document.getElementById('summary-ai-source').textContent = s.summary_mode === 'gemini'
? '· written by Google Gemini' + (s.model ? ' (' + s.model + ')' : '') + ' from the stats above'
: '· rule-based summary from the stats above' + (s.note ? ' — ' + s.note : '');
document.getElementById('summary-ai-output').innerHTML =
'<div class="summary-sections">' +
'<h4>Standouts</h4><p>' + escHtml(s.sections.standouts) + '</p>' +
'<h4>Trends</h4><p>' + escHtml(s.sections.trends) + '</p>' +
'<h4>Watch-outs</h4><p>' + escHtml(s.sections.watch_outs) + '</p>' +
'</div>';
status.textContent = 'Summary ready — every figure comes from the stats table above.';
} catch (err) {
status.textContent = 'Summary failed: ' + err.message;
} finally {
btn.disabled = false;
}
}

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


# Best-effort protection for the public AI endpoints (per server instance):
# a per-IP sliding window over the Gemini-backed routes, plus a short
# cache of successful agent reports per token.
_AI_RATE: dict[str, list[float]] = {}
_AI_RATE_MAX = 12
_AI_RATE_WINDOW = 300.0
_AGENT_CACHE: dict[str, tuple[float, dict]] = {}
_AGENT_CACHE_TTL = 120.0


def _ai_rate_check(request: Request) -> JSONResponse | None:
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = [t for t in _AI_RATE.get(ip, []) if now - t < _AI_RATE_WINDOW]
    if len(hits) >= _AI_RATE_MAX:
        return JSONResponse({"error": "Too many AI requests from this address - please wait a few minutes."}, status_code=429)
    hits.append(now)
    _AI_RATE[ip] = hits
    return None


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
    homepage can import coins that are not in the 40-pool Scout feed."""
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
        "You are the explanation step of PoolScout's Market Share & Compare page. Using ONLY the JSON facts below, "
        "write exactly two short paragraphs. Start the first with 'Comparison:' and compare the selected coins by the "
        "given metric (each coin's multiple is relative to the smallest selected coin, counted as 100%; share_pct is "
        "its share of the selected coins' total liquidity). Start the second with 'Watch-outs:' and note the main "
        "cautions the facts support. Use only numbers present in the facts; never invent figures. No investment "
        "advice, no buy/sell language, no price predictions.\n\nFACTS:\n"
        + json.dumps(facts)
    )
    return await _gemini_generate(prompt)


@app.post("/api/share/explain")
async def api_share_explain(payload: dict, request: Request):
    limited = _ai_rate_check(request)
    if limited is not None:
        return limited
    coins_in = payload.get("coins") or []
    metric = payload.get("metric") or "share"
    if metric not in ("share", "price"):
        return JSONResponse({"error": "metric must be share or price"}, status_code=400)
    coins = []
    for c in coins_in[:8]:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        coins.append({
            "name": c.get("name"),
            "liquidity_usd": c.get("liquidity_usd"),
            "price_usd": c.get("price_usd"),
            "share_pct": c.get("share_pct"),
            "multiple": c.get("multiple"),
        })
    if not coins:
        return JSONResponse({"error": "Select at least one coin"}, status_code=400)
    multiples = [c["multiple"] for c in coins if c.get("multiple") is not None]
    facts = {
        "metric": metric,
        "coins": coins,
        "average_multiple": round(sum(multiples) / len(multiples), 4) if multiples else None,
    }
    text, model = await _gemini_share_explain(facts)
    if text:
        return {"source": "gemini", "model": model, "text": text, "facts": facts}
    return {"source": "rules", "model": None, "text": _rules_share_explain(facts), "facts": facts}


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
        "You are the explanation step of PoolScout's Trends comparison. Using ONLY the JSON facts below, "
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
    addresses = [a for a in (payload.get("addresses") or []) if isinstance(a, str) and a][:8]
    metric = payload.get("metric") or "price"
    rng = payload.get("range") or "24H"
    if metric not in ("price", "volume"):
        return JSONResponse({"error": "metric must be price or volume"}, status_code=400)
    if rng not in RANGE_PARAMS:
        return JSONResponse({"error": "range must be one of 1H, 24H, 7D, 30D"}, status_code=400)
    if not addresses:
        return JSONResponse({"error": "Select at least one pool"}, status_code=400)
    mode = scout_mode()
    try:
        pools_all = await fetch_pools_live() if mode == "live" else get_sample_pools()
    except Exception:
        pools_all = get_sample_pools()
        mode = "sample"
    by_addr = {p.get("address"): p for p in pools_all}
    params = RANGE_PARAMS[rng]
    facts_pools = []
    for addr in addresses:
        try:
            if mode == "live":
                candles = await fetch_pool_ohlcv_live(addr, params["timeframe"], params["aggregate"], params["limit"])
            else:
                candles = get_sample_ohlcv(addr, rng)
        except Exception:
            candles = []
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
    facts = {"metric": metric, "range": rng, "mode": mode, "pools": facts_pools}
    text, model = await _gemini_trends_explain(facts)
    if text:
        return {"source": "gemini", "model": model, "text": text, "facts": facts}
    return {"source": "rules", "model": None, "text": _rules_trends_explain(facts), "facts": facts}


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
            positive.append(f"Liquidity ${liq:,.0f} - above the $50,000 low-liquidity threshold")
        if age is not None and age >= 24:
            positive.append(f"Pool has been trading for {age / 24:.1f} days")
        if buys and sells:
            positive.append(f"Two-sided trading in 24h ({buys} buys / {sells} sells)")
        if vol is not None and liq:
            ratio = vol / liq
            if 0.05 <= ratio <= 20:
                positive.append(f"Volume/liquidity ratio {ratio:.2f}x - inside the normal band")
        if liq is None:
            unknowns.append("Liquidity (reserve) - not reported by CoinGecko")
        if age is None:
            unknowns.append("Pool age - unknown")
        if buys is None or sells is None:
            unknowns.append("24h buy/sell counts - unavailable")
        if scored.get("price_usd") is None:
            unknowns.append("Price - not reported")
    gt = _memo_value(memo, "gt_score")
    if isinstance(gt, (int, float)) and gt >= 70:
        positive.append(f"GeckoTerminal score {gt}")
    share = holders_result.get("top10_share_pct") if holders_result else None
    if share is None:
        dist = extras.get("holders_distribution") or {}
        raw_top10 = dist.get("top_10") if isinstance(dist, dict) else None
        try:
            share = float(raw_top10) if raw_top10 is not None else None
        except (TypeError, ValueError):
            share = None
    if share is not None:
        if share >= 50:
            risk.append(f"Top 10 holders control {share}% of supply - concentrated")
        elif share >= 25:
            unknowns.append(f"Top 10 holders hold {share}% of supply - concentration observed; context required (top wallets may include LP or exchange wallets)")
        else:
            positive.append(f"Top 10 holders hold {share}% of supply - lower concentration observed (CoinGecko token info)")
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
    _txns = scored.get("txns_24h") or {}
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

    obs = (
        f"{name} ({symbol}) scores {facts.get('score')} ({facts.get('verdict')}) on its main pool "
        f"{facts.get('pool_name')}; price {_fmt_price(facts.get('price_usd'))}, liquidity {_fmt_money(facts.get('liquidity_usd'))}, "
        f"24h volume {_fmt_money(facts.get('volume_24h_usd'))}, 24h price change {facts.get('price_change_24h_pct')}%."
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
        + ". PoolScout does not audit contract code. This is research information, not investment advice."
    )
    return f"Observation: {obs}\nInterpretation: {interp}\nRisks: {risks}\nLimits: {limits}"


def _thinking_config(model: str) -> dict:
    """Gemini 3-series models ignore thinkingBudget and take a
    thinkingLevel instead; 2.x models take the budget. Sending the
    wrong one leaves Gemini 3 at its default (high) thinking level,
    which makes every call - and every function-calling round - slow."""
    if model.startswith("gemini-3") or model == "gemini-flash-latest":
        return {"thinkingLevel": "low"}
    return {"thinkingBudget": 512}


async def _gemini_explain(facts: dict) -> tuple[str | None, str | None]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None, "GEMINI_API_KEY not set"
    import json as _json

    prompt = (
        "You are PoolScout's research agent. Using ONLY the facts in the JSON below, write a short "
        "research summary with exactly four short paragraphs headed 'Observation:', 'Interpretation:', "
        "'Risks:' and 'Limits:'. Never invent numbers or facts that are not in the JSON. If something "
        "is listed under unknowns, state that it could not be verified. Do not give investment advice. "
        "The positive_signals, risk_signals and unknowns lists are Python's classifications: repeat them faithfully - never present a positive signal as a risk or invent a new risk category; if you add an observation of your own, make clear it is your interpretation.\n\nFacts: "
        + _json.dumps(facts, default=str)
    )
    return await _gemini_generate(prompt)


async def _gemini_generate(prompt: str) -> tuple[str | None, str | None]:
    """Shared Gemini caller: tries the current free-tier Flash models in
    order and returns (text, model) on success or (None, error) otherwise."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None, "GEMINI_API_KEY not set"
    # Model availability differs per account (e.g. gemini-2.5-flash is closed
    # to new users), so try the current free-tier Flash models in order.
    models = ["gemini-3-flash-preview", "gemini-3-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-flash-latest"]
    last_err = "no model attempted"
    deadline = time.monotonic() + 25
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            for model in models:
                if time.monotonic() > deadline:
                    break
                resp = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 3000, "thinkingConfig": _thinking_config(model)},
                    },
                )
                if resp.status_code != 200:
                    last_err = ("HTTP %s on %s: %s" % (resp.status_code, model, resp.text[:200])).replace(api_key, "***")
                    continue
                data = resp.json()
                parts = data["candidates"][0]["content"]["parts"]
                text = "".join(part.get("text", "") for part in parts).strip()
                if text:
                    return text, model
                last_err = f"empty response from {model}"
        return None, last_err
    except Exception as exc:
        return None, ("%s: %s" % (type(exc).__name__, str(exc)[:120])).replace(api_key, "***")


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
                _AGENT_CACHE[address] = (time.monotonic(), json.loads(bytes(resp.body)))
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
    except CoinGeckoError:
        sample_memo = get_sample_token(address)
        if sample_memo is None:
            raise _AgentNotFound(address)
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
            {"available": True, "top10_share_pct": holders.get("top10_share_pct"), "holders_returned": len(holders.get("holders") or [])},
        )
    except Exception:
        return (
            {"tool": "get_top_holders", "status": "unavailable", "detail": "Not available for this token or plan"},
            {"available": False, "reason": "endpoint unavailable for this token or plan; the overview holder distribution is used instead"},
        )


async def _tool_mint_authorities(ctx: dict):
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
        "volume_24h_usd": _memo_value(memo, "volume_24h_usd"),
        "gt_score": _memo_value(memo, "gt_score"),
        "price_change_24h_pct": ctx["change_pct"],
        "top10_share_pct": ctx["holders"].get("top10_share_pct") if ctx["holders"] else None,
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
            "explanation": {"source": source, "text": text},
            "agent_mode": agent_mode,
        }
    )


async def _agent_pipeline(ctx: dict) -> JSONResponse:
    """Deterministic pipeline: fixed order, but the independent data
    collectors (top holders, Solana RPC mint read, OHLCV) run in parallel
    via asyncio.gather instead of one after another."""
    step, _ = await _tool_overview(ctx)
    ctx["steps"].append(step)
    if ctx["top_pool"]:
        ctx["scored"] = score_pool(ctx["top_pool"])
        ctx["steps"].append({"tool": "score_pool (risk engine)", "status": "ok", "detail": f"Main pool {ctx['top_pool'].get('name')}"})
    batch = await asyncio.gather(_tool_top_holders(ctx), _tool_mint_authorities(ctx), _tool_pool_ohlcv(ctx, "24H"))
    for step, _result in batch:
        ctx["steps"].append(step)
    await _tool_risk_signals(ctx)
    facts = _agent_facts(ctx)
    if ctx.get("deadline") and time.monotonic() > ctx["deadline"] - 10:
        text, gemini_err = None, "skipped to respect the 52s request deadline"
    else:
        text, gemini_err = await _gemini_explain(facts)
    if text:
        source = "gemini"
        ctx["steps"].append({"tool": "generate_explanation (Gemini)", "status": "ok", "detail": f"Google Gemini ({gemini_err})"})
    else:
        text = _rules_explain(facts)
        source = "rules"
        ctx["steps"].append({"tool": "generate_explanation (rule-based)", "status": "ok", "detail": f"Gemini unavailable ({gemini_err}) - rule-based summary used"})
    return _agent_response(ctx, text, source, "pipeline")


_FC_TOOLS = [
    {
        "name": "get_token_overview",
        "description": "Fetch the token's CoinGecko overview: identity, price, market cap, total liquidity, 24h volume, GT score, holder count and holder distribution, CoinGecko-reported mint/freeze authority, and its pools with the largest pool summarised. Always call this first.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_top_holders",
        "description": "Fetch the token's top holders from CoinGecko and their combined share of supply. May be unavailable on this plan; the overview's holder distribution is the fallback.",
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
        "description": "Run PoolScout's Python risk engine over everything collected so far: score, verdict, per-factor breakdown, risk signals, positive signals, unknowns and data confidence. All scores are computed by Python only. Call this before writing the final summary.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]


async def _gemini_fc_call(contents: list):
    """One Gemini generateContent round with function declarations.
    Returns (content, model, None) or (None, None, error)."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None, None, "GEMINI_API_KEY not set"
    models = ["gemini-3-flash-preview", "gemini-3-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-flash-latest"]
    last_err = "no model attempted"
    deadline = time.monotonic() + 25
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            for model in models:
                if time.monotonic() > deadline:
                    break
                resp = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": api_key},
                    json={
                        "contents": contents,
                        "tools": [{"functionDeclarations": _FC_TOOLS}],
                        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 3000, "thinkingConfig": _thinking_config(model)},
                    },
                )
                if resp.status_code != 200:
                    last_err = ("HTTP %s on %s: %s" % (resp.status_code, model, resp.text[:200])).replace(api_key, "***")
                    continue
                data = resp.json()
                content = data["candidates"][0]["content"]
                return content, model, None
        return None, None, last_err
    except Exception as exc:
        return None, None, ("%s: %s" % (type(exc).__name__, str(exc)[:120])).replace(api_key, "***")


async def _agent_fc(ctx: dict) -> JSONResponse:
    """Gemini function-calling loop: the model plans the investigation,
    chooses and orders the tools, and writes the summary from the tool
    results. Python executes every tool and computes every number. Tool
    calls returned in the same turn run in dependency stages (overview,
    then data collection in parallel, then the risk calculation)."""
    address = ctx["address"]
    brief = (
        "You are PoolScout's research agent investigating the Solana token "
        + address
        + ". Plan your own investigation with the tools provided: call get_token_overview first, then decide which other tools are worth calling "
        "(holder concentration, a direct on-chain mint check and price history are all optional - use your judgement about what the evidence so far calls for). "
        "You may call several tools in one turn when they are independent. Call calculate_risk_signals before finishing. "
        "Then write the final research summary as plain text with exactly four short paragraphs headed 'Observation:', 'Interpretation:', 'Risks:' and 'Limits:'. "
        "Use ONLY numbers returned by the tools; never invent figures. If a tool reports something unavailable, say it could not be verified. Do not give investment advice. "
        "The signals returned by calculate_risk_signals are Python's classifications: repeat them faithfully - never present a positive signal as a risk or invent a new risk category; if you add an observation of your own, make clear it is your interpretation."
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
            responses.append({"functionResponse": {"name": call.get("name") or "", "response": {"result": result}}})
        contents.append({"role": "user", "parts": responses})
    if not final_text:
        raise _FCUnavailable("model did not produce a summary within the round limit")
    if ctx["signals"] is None:
        await _tool_risk_signals(ctx)
        ctx["steps"].append({"tool": "calculate_risk_signals", "status": "ok", "detail": "Python risk engine (run by the backend to complete the report)"})
    ctx["steps"].append({"tool": "generate_explanation (Gemini)", "status": "ok", "detail": f"Written by the model from its own tool results ({model_used})"})
    return _agent_response(ctx, final_text, "gemini", "function-calling")


async def _run_agent(payload: dict) -> JSONResponse:
    address = str((payload or {}).get("token_address") or "").strip()
    if not address:
        return JSONResponse({"error": "token_address is required"}, status_code=400)
    not_found = JSONResponse(
        {"error": "Token not found on CoinGecko and this address is not one of the built-in SAMPLE tokens."},
        status_code=404,
    )
    # One global deadline for the whole request (the Vercel function limit
    # is 60s): the FC loop gets at most 35s and always leaves room for the
    # pipeline, and the pipeline skips its Gemini call when the deadline is
    # close so the request can never overrun.
    started = time.monotonic()
    fc_error = None
    if os.environ.get("GEMINI_API_KEY"):
        try:
            return await asyncio.wait_for(_agent_fc(_agent_ctx(address)), timeout=35)
        except _AgentNotFound:
            return not_found
        except asyncio.TimeoutError:
            fc_error = "function-calling loop exceeded its 35s budget"
        except _FCUnavailable as exc:
            fc_error = str(exc)[:220]
    ctx = _agent_ctx(address)
    ctx["deadline"] = started + 52
    if fc_error:
        ctx["steps"].append(
            {"tool": "agent_planning (Gemini function calling)", "status": "unavailable", "detail": f"Loop unavailable ({fc_error}) - deterministic pipeline used"}
        )
    try:
        return await _agent_pipeline(ctx)
    except _AgentNotFound:
        return not_found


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

SUMMARY_MAX_COINS = 10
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
_SUMMARY_SECTION_RE = re.compile(r"^[#*>\-\s]*(standouts|trends|watch[\s-]?outs)\s*[:\-]\s*(.*)$", re.I)
_SUMMARY_NUM_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*([KMB])?", re.I)
_SUMMARY_ADVICE_RE = re.compile(
    r"\b(buy|sell|invest|investing|investment|recommend|price target|guaranteed|will (rise|fall|reach|moon|pump|dump))\b",
    re.I,
)
_SUMMARY_FEED_CACHE: dict = {}
_SUMMARY_OHLCV_CACHE: dict = {}
_SUMMARY_STATS_CACHE: dict = {}
_SUMMARY_TEXT_CACHE: dict = {}
_SUMMARY_STATS_RATE: dict = {}
_BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def _summary_stats_rate_check(request: Request) -> JSONResponse | None:
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = [t for t in _SUMMARY_STATS_RATE.get(ip, []) if now - t < _AI_RATE_WINDOW]
    if len(hits) >= _SUMMARY_STATS_RATE_MAX:
        return JSONResponse({"error": "Too many summary requests from this address - please wait a few minutes."}, status_code=429)
    hits.append(now)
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


def _summary_numbers(text: str) -> list[tuple[str, float]]:
    out = []
    for m in _SUMMARY_NUM_RE.finditer(text or ""):
        bare = float(m.group(1).replace(",", ""))
        mult = {"k": 1e3, "m": 1e6, "b": 1e9}.get((m.group(2) or "").lower(), 1.0)
        out.append((m.group(0).strip(), bare * mult))
    return out


def _summary_ungrounded(text: str, facts: dict) -> list[str]:
    allowed = {v for _, v in _summary_numbers(json.dumps(facts, ensure_ascii=False))}

    def ok(v):
        if v in allowed:
            return True
        for a in allowed:
            if v == a or abs(v - a) <= 0.025 * max(abs(a), abs(v)) or (abs(v) >= 1 and abs(v - a) <= 0.051):
                return True
        return False

    return [token for token, value in _summary_numbers(text) if not ok(value)]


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


async def _summary_feed() -> tuple[list[dict], str]:
    now = time.monotonic()
    hit = _SUMMARY_FEED_CACHE.get("feed")
    if hit and now - hit[0] < _SUMMARY_FEED_TTL:
        return hit[1], hit[2]
    try:
        raw = await fetch_pools_live()
        mode = "live"
    except CoinGeckoError:
        raw = get_sample_pools()
        mode = "sample"
    scored = [score_pool(pool) for pool in raw]
    _SUMMARY_FEED_CACHE["feed"] = (now, scored, mode)
    return scored, mode


async def _summary_candles(address: str, rng: str, mode: str, sem: asyncio.Semaphore, deadline: float) -> tuple[str, str, list[dict]]:
    key = (address, rng)
    hit = _SUMMARY_OHLCV_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < _SUMMARY_OHLCV_TTL:
        return address, rng, hit[1]
    if time.monotonic() > deadline:
        return address, rng, []
    candles: list[dict] = []
    async with sem:
        try:
            params = RANGE_PARAMS[rng]
            candles = await fetch_pool_ohlcv_live(address, params["timeframe"], params["aggregate"], params["limit"])
            if not candles:
                raise CoinGeckoError(f"No OHLCV candles for {address}")
        except CoinGeckoError:
            candles = get_sample_ohlcv(address, rng)
    _SUMMARY_OHLCV_CACHE[key] = (time.monotonic(), candles)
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
    }
    return {
        "name": pool.get("name") or "n/a",
        "address": pool.get("address"),
        "token_address": pool.get("token_address"),
        "price_usd": pool.get("price_usd"),
        "price_change_24h_pct": change,
        "volume_24h_usd": vol,
        "liquidity_usd": liq,
        "age_hours": age,
        "score": pool.get("score"),
        "verdict": pool.get("verdict"),
        "display": display,
        "trends": trends,
        "picked_for": picked_for,
        "data_origin": pool.get("data_origin") or ("SAMPLE" if pool.get("source") == "SAMPLE" else "Scout feed"),
        "risk_signals": risk,
    }


def _summary_rankings(feed: list[dict]) -> dict:
    def val(p, field):
        v = p.get(field)
        return v if isinstance(v, (int, float)) else None

    pools = list(feed)
    return {
        "gainer": sorted([p for p in pools if (val(p, "price_change_24h_pct") or 0) > 0], key=lambda p: -val(p, "price_change_24h_pct"))[:10],
        "decliner": sorted([p for p in pools if (val(p, "price_change_24h_pct") or 0) < 0], key=lambda p: val(p, "price_change_24h_pct"))[:10],
        "volume": sorted([p for p in pools if (val(p, "volume_24h_usd") or 0) > 0], key=lambda p: -val(p, "volume_24h_usd"))[:10],
        "liquidity": sorted([p for p in pools if (val(p, "liquidity_usd") or 0) > 0], key=lambda p: -val(p, "liquidity_usd"))[:10],
        "score": sorted([p for p in pools if val(p, "score") is not None], key=lambda p: -val(p, "score"))[:10],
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
    ranks = _summary_rankings(feed)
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


async def _summary_resolve_custom(addresses: list[str], snapshots, feed: list[dict], mode: str) -> tuple[list[tuple[dict, list[dict]]], list[str]]:
    by_addr = {p["address"]: p for p in feed}
    for snap in snapshots or []:
        if isinstance(snap, dict) and snap.get("address"):
            by_addr.setdefault(snap["address"], snap if snap.get("score") is not None else score_pool(snap))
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


async def _summary_stats_pack(selection: str, addresses: list[str], snapshots, started: float) -> dict:
    feed, mode = await _summary_feed()
    sem = asyncio.Semaphore(_SUMMARY_OHLCV_CONCURRENCY)
    deadline = started + _SUMMARY_STATS_BUDGET
    cache_key = selection + "|" + ",".join(sorted(addresses))
    hit = _SUMMARY_STATS_CACHE.get(cache_key)
    if hit and time.monotonic() - hit[0] < _SUMMARY_CACHE_TTL:
        return dict(hit[1], cached=True)

    if selection == "custom":
        picked, skipped = await _summary_resolve_custom(addresses, snapshots, feed, mode)
    else:
        # Ranking needs a 24h change per pool. Live pools carry CoinGecko's
        # price_change_percentage.h24; when no pool has one (sample mode),
        # derive it from 24H candles instead (cheap and deterministic there).
        if feed and all(p.get("price_change_24h_pct") is None for p in feed):
            results = await asyncio.gather(
                *(_summary_candles(p["address"], "24H", mode, sem, deadline) for p in feed)
            )
            by_addr = {addr: candles for addr, _, candles in results}
            for p in feed:
                p["price_change_24h_pct"] = _summary_trend(by_addr.get(p["address"], []))["change_pct"]
        picked, skipped = _summary_pick(feed, SUMMARY_MAX_COINS)

    trend_jobs = [
        _summary_candles(pool["address"], rng, mode, sem, deadline)
        for pool, _ in picked for rng in SUMMARY_TREND_RANGES
    ]
    trend_results = await asyncio.gather(*trend_jobs) if trend_jobs else []
    trends_by_addr: dict[str, dict] = {}
    for addr, rng, candles in trend_results:
        trends_by_addr.setdefault(addr, {})[rng] = _summary_trend(candles)
    coins = [
        _summary_coin(pool, reasons, trends_by_addr.get(pool["address"], {}), mode)
        for pool, reasons in picked
    ]
    for coin in coins:
        for rng in SUMMARY_TREND_RANGES:
            coin["trends"].setdefault(rng, _summary_trend([]))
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
        notes.insert(0, "Top 10 outstanding: round-robin over the biggest 24h gainers and decliners, highest 24h volume, highest liquidity and highest Scout score in the current feed.")
    if mode == "sample":
        notes.append("SAMPLE data - CoinGecko was unreachable, so built-in sample pools and synthetic OHLCV are shown.")

    pack = {
        "selection": selection,
        "mode": mode,
        "feed_size": len(feed),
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
    _SUMMARY_STATS_CACHE[cache_key] = (time.monotonic(), pack)
    return pack


def _summary_facts(pack: dict) -> dict:
    """The compact, display-formatted facts Gemini may use - nothing else."""
    s = pack.get("set") or {}
    d = pack.get("display") or {}

    def trend_text(t):
        if not t or t.get("direction") in (None, "unknown"):
            return "no OHLCV history"
        text = f"{t['direction']} {t['display']}"
        if t.get("volume_shift_pct") is not None:
            text += f", volume shift {t['volume_shift_pct']:+.0f}%"
        return text

    return {
        "data_mode": pack.get("mode"),
        "selection": "top 10 outstanding coins in the Scout feed" if pack.get("selection") == "auto" else "coins picked by the user",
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
            f"{_counted(tc7.get('unknown', 0), 'coin has', 'coins have')} no OHLCV history."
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


async def _gemini_summary(facts: dict) -> tuple:
    prompt = (
        "You are the PoolScout AI summary step. Summarise the selected coins using ONLY the figures "
        "in the JSON facts below. Write exactly three short paragraphs, each on its own line, starting with "
        "'Standouts:', 'Trends:' and 'Watch-outs:'.\n"
        "Rules: copy figures exactly as written in the facts (for example '+12.4%' or '$1.25M'); never calculate, "
        "re-round, estimate or invent a number, and leave out any figure that is not in the facts. Describe risk only "
        "in neutral research language, no predictions. Plain text only - no markdown, no bullet points.\n\nFACTS:\n"
        + json.dumps(facts, ensure_ascii=False)
    )
    return await _gemini_generate(prompt)


@app.post("/api/summary")
async def api_summary(payload: dict, request: Request):
    want_ai = bool(payload.get("ai"))
    limited = _ai_rate_check(request) if want_ai else _summary_stats_rate_check(request)
    if limited is not None:
        return limited
    selection = payload.get("selection") or "auto"
    if selection not in ("auto", "custom"):
        return JSONResponse({"error": "selection must be 'auto' or 'custom'."}, status_code=400)
    addresses: list[str] = []
    if selection == "custom":
        raw_addresses = payload.get("addresses")
        if not isinstance(raw_addresses, list) or not raw_addresses:
            return JSONResponse({"error": "Custom selection needs a non-empty 'addresses' list."}, status_code=400)
        addresses = [a for a in raw_addresses if isinstance(a, str)][
:SUMMARY_MAX_COINS]
    snapshots = payload.get("pools") if isinstance(payload.get("pools"), list) else []
    cache_key = selection + "|" + ",".join(sorted(addresses))

    if want_ai:
        hit = _SUMMARY_TEXT_CACHE.get(cache_key)
        if hit and time.monotonic() - hit[0] < _SUMMARY_CACHE_TTL:
            return JSONResponse(dict(hit[1]))

    started = time.monotonic()
    try:
        pack = await _summary_stats_pack(selection, addresses, snapshots, started)
    except Exception as exc:  # honest failure, never a fabricated pack
        return JSONResponse({"error": f"Summary stats failed: {type(exc).__name__}: {exc}"}, status_code=500)
    if not want_ai:
        return JSONResponse({"stats": pack, "summary": None})

    facts = _summary_facts(pack)
    sections, model, note = None, None, None
    if not pack["coins"]:
        note = "no coins to summarise"
    elif time.monotonic() - started > _SUMMARY_GEMINI_CUTOFF:
        note = "Gemini skipped to stay inside the request deadline"
    else:
        text, model_or_err = await _gemini_summary(facts)
        if text is None:
            note = f"Gemini unavailable ({model_or_err})"
        else:
            parsed = _summary_sections(text)
            if parsed is None:
                note = "Gemini's draft did not follow the Standouts / Trends / Watch-outs structure"
            else:
                ungrounded = _summary_ungrounded(text, facts)
                if ungrounded:
                    note = "Gemini's draft quoted figures not in the stats pack (" + ", ".join(ungrounded[:4]) + ")"
                elif _SUMMARY_ADVICE_RE.search(text):
                    note = "Gemini's draft used advice or prediction language"
                else:
                    sections, model = parsed, model_or_err
    source = "gemini" if sections else "rules"
    if not sections:
        sections = _rules_summary(pack)
    body = {
        "stats": pack,
        "summary": {
            "source": source,
            "summary_mode": "gemini" if source == "gemini" else "rule-based",
            "model": model,
            "note": note,
            "sections": sections,
            "text": _summary_text(sections),
            "facts": facts,
            "cached": False,
        },
    }
    _SUMMARY_TEXT_CACHE[cache_key] = (time.monotonic(), body)
    return JSONResponse(body)

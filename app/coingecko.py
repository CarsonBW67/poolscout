"""
CoinGecko onchain API client for TailLens (formerly PoolScout).
All endpoint paths used by this project are centralized in the ENDPOINTS
block below so they are easy to audit/fix against docs.coingecko.com.
Base URL / auth selection:
- COINGECKO_API_KEY set AND COINGECKO_API_PLAN == "pro"
  -> https://pro-api.coingecko.com/api/v3  with header x-cg-pro-api-key
- COINGECKO_API_KEY set AND COINGECKO_API_PLAN != "pro" (treated as "demo")
  -> https://api.coingecko.com/api/v3      with header x-cg-demo-api-key
- No COINGECKO_API_KEY
  -> https://api.coingecko.com/api/v3      with no auth header (public)
If a live call fails for any reason (network error, timeout, non-2xx status,
unexpected/empty response shape), callers fall back to the realistic
built-in SAMPLE data below and the API response is labelled mode="sample".
"""
from __future__ import annotations
import asyncio
import random
import weakref
from datetime import datetime, timezone, timedelta
from typing import Any, Optional
from urllib.parse import quote
import httpx

# ---------------------------------------------------------------------------
# CONFIG BLOCK — every CoinGecko onchain endpoint path TailLens calls.
# Network is hardcoded to "solana" per the hackathon brief. If CoinGecko
# changes a path, fix it here only.
# ---------------------------------------------------------------------------
NETWORK = "solana"
PRO_BASE_URL = "https://pro-api.coingecko.com/api/v3"
DEMO_BASE_URL = "https://api.coingecko.com/api/v3"
PRO_HEADER_NAME = "x-cg-pro-api-key"
DEMO_HEADER_NAME = "x-cg-demo-api-key"
ENDPOINTS = {
    "new_pools": f"/onchain/networks/{NETWORK}/new_pools",
    "trending_pools": f"/onchain/networks/{NETWORK}/trending_pools",
    "token_info": f"/onchain/networks/{NETWORK}/tokens/{{address}}/info",
    "token_data": f"/onchain/networks/{NETWORK}/tokens/{{address}}",
    "token_pools": f"/onchain/networks/{NETWORK}/tokens/{{address}}/pools",
    "pool_ohlcv": f"/onchain/networks/{NETWORK}/pools/{{pool_address}}/ohlcv/{{timeframe}}",
    "top_holders": f"/onchain/networks/{NETWORK}/tokens/{{address}}/top_holders",
    # v3 - Summary "why did it move" evidence (each optional; failures degrade to "unavailable")
    "onchain_categories": "/onchain/categories",
    "coin_insights": "/insights",
    # v4 - Sentinel monitoring (each optional; failures degrade to "unavailable")
    "pool_liquidity_events": f"/onchain/networks/{NETWORK}/pools/{{pool_address}}/liquidity_events",
    "token_trades": f"/onchain/networks/{NETWORK}/tokens/{{token_address}}/trades",
    "token_holders_chart": f"/onchain/networks/{NETWORK}/tokens/{{token_address}}/holders_chart",
    "token_price_simple": f"/onchain/simple/networks/{NETWORK}/token_price/{{addresses}}",
    "pool_state": f"/onchain/networks/{NETWORK}/pools/{{address}}",
}
# v3: the Scout feed targets this many pools after merging + de-duplicating
# new_pools and trending_pools pages (20 pools per CoinGecko page).
FEED_TARGET_POOLS = 50
# v5: the Scout tab can grow its feed on demand in blocks of FEED_BLOCK_SIZE
# (50 -> 100 -> 150 -> 200) up to FEED_MAX_POOLS loaded pools. The page
# budget per source scales with the target (see feed_page_budget) and is
# hard-capped at FEED_MAX_PAGES_PER_SOURCE.
FEED_POOLS_PER_PAGE = 20
FEED_BLOCK_SIZE = 50
FEED_MAX_POOLS = 200
FEED_MAX_PAGES_PER_SOURCE = 10


REQUEST_TIMEOUT_SECONDS = 10.0


def _q(value: Any) -> str:
    """FIX-5: percent-encode a caller-supplied path/query value so it can
    never add query parameters or cut the CoinGecko path short."""
    return quote(str(value), safe="")

# Trends tab: one (timeframe, aggregate, limit) triple per selectable UI
# range, chosen so aggregate * limit covers exactly the labelled span.
RANGE_PARAMS: dict[str, dict[str, Any]] = {
    "1H": {"timeframe": "minute", "aggregate": 1, "limit": 60},   # 60 x 1min = 1h
    "24H": {"timeframe": "hour", "aggregate": 1, "limit": 24},    # 24 x 1h   = 24h
    "7D": {"timeframe": "hour", "aggregate": 4, "limit": 42},     # 42 x 4h   = 7d
    "30D": {"timeframe": "day", "aggregate": 1, "limit": 30},     # 30 x 1d   = 30d
}


# ---------------------------------------------------------------------------
class CoinGeckoError(Exception):
    """Raised whenever a live CoinGecko call cannot be completed or parsed.

    ``status`` carries the upstream HTTP status when there is one (404 =
    genuinely not found, 429 = rate limited, 5xx = upstream unavailable);
    None means a network/parse failure. Callers must not treat upstream
    failures as "token not found"."""

    def __init__(self, message: str = "", status: int | None = None):
        super().__init__(message)
        self.status = status


def get_plan_config() -> dict[str, Any]:
    """Resolve base URL / headers / mode from environment variables."""
    import os
    api_key = os.getenv("COINGECKO_API_KEY", "").strip()
    plan = os.getenv("COINGECKO_API_PLAN", "demo").strip().lower()
    if api_key and plan == "pro":
        return {
            "base_url": PRO_BASE_URL,
            "headers": {PRO_HEADER_NAME: api_key},
            "has_key": True,
            "plan": "pro",
        }
    if api_key:
        return {
            "base_url": DEMO_BASE_URL,
            "headers": {DEMO_HEADER_NAME: api_key},
            "has_key": True,
            "plan": "demo",
        }
    return {
        "base_url": DEMO_BASE_URL,
        "headers": {},
        "has_key": False,
        "plan": "demo",
    }


_HTTP_CLIENTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = weakref.WeakKeyDictionary()


def _shared_client() -> httpx.AsyncClient:
    """Return a shared AsyncClient bound to the current running event loop."""
    loop = asyncio.get_running_loop()
    client = _HTTP_CLIENTS.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
        _HTTP_CLIENTS[loop] = client
    return client


async def _get(path: str) -> dict[str, Any]:
    config = get_plan_config()
    url = f"{config['base_url']}{path}"
    try:
        client = _shared_client()
        response = await client.get(url, headers=config["headers"])
        if response.status_code != 200:
            raise CoinGeckoError(
                f"CoinGecko returned HTTP {response.status_code} for {path}: {response.text[:200]}",
                status=response.status_code,
            )
        return response.json()
    except CoinGeckoError:
        raise
    except httpx.HTTPError as exc:
        raise CoinGeckoError(f"Network error calling CoinGecko {path}: {exc}") from exc
    except ValueError as exc:  # JSON decode error
        raise CoinGeckoError(f"Invalid JSON from CoinGecko {path}: {exc}") from exc
    except Exception as exc:  # any other client/setup failure -> treat as unavailable
        raise CoinGeckoError(f"CoinGecko call failed for {path}: {exc}") from exc


# ---------------------------------------------------------------------------
# Defensive JSON:API parsing helpers. CoinGecko's onchain endpoints return a
# {data, included} JSON:API-style shape; attributes may be missing entirely,
# so every lookup below degrades to None/"n/a" instead of raising.
# ---------------------------------------------------------------------------
def _attr(attributes: Optional[dict], key: str, default: Any = None) -> Any:
    value = attributes.get(key, default) if isinstance(attributes, dict) else default
    return value if value is not None else default


def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _age_hours_from_created_at(created_at: Optional[str]) -> Optional[float]:
    if not created_at:
        return None
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - created
        return round(delta.total_seconds() / 3600.0, 2)
    except (ValueError, AttributeError):
        return None


def _normalize_pool(pool_obj: dict, source_path: str) -> dict:
    """Turn one raw CoinGecko onchain pool object into TailLens's pool shape."""
    attributes = pool_obj.get("attributes", {}) if isinstance(pool_obj, dict) else {}
    volume_usd = _attr(attributes, "volume_usd", {}) or {}
    reserve_usd = _to_float(_attr(attributes, "reserve_in_usd"))
    transactions = _attr(attributes, "transactions", {}) or {}
    h24_txns = transactions.get("h24", {}) if isinstance(transactions, dict) else {}
    txns_24h = {
        "buys": h24_txns.get("buys") if isinstance(h24_txns, dict) else None,
        "sells": h24_txns.get("sells") if isinstance(h24_txns, dict) else None,
    }
    price_change = _attr(attributes, "price_change_percentage", {}) or {}
    name = _attr(attributes, "name", "n/a")
    address = _attr(attributes, "address", "n/a")
    relationships = pool_obj.get("relationships", {}) if isinstance(pool_obj, dict) else {}
    base_token = relationships.get("base_token", {}) if isinstance(relationships, dict) else {}
    base_data = base_token.get("data", {}) if isinstance(base_token, dict) else {}
    token_id = base_data.get("id") if isinstance(base_data, dict) else None
    token_address = token_id.split("_", 1)[1] if isinstance(token_id, str) and "_" in token_id else token_id
    return {
        "name": name if name else "n/a",
        "address": address if address else "n/a",
        "token_address": token_address,
        "liquidity_usd": reserve_usd,
        "age_hours": _age_hours_from_created_at(_attr(attributes, "pool_created_at")),
        "volume_24h_usd": _to_float(volume_usd.get("h24") if isinstance(volume_usd, dict) else None),
        "price_usd": _to_float(_attr(attributes, "base_token_price_usd")),
        "price_change_24h_pct": _to_float(price_change.get("h24") if isinstance(price_change, dict) else None),
        # v3: shorter price-change windows the pool payload also carries
        "price_change_1h_pct": _to_float(price_change.get("h1") if isinstance(price_change, dict) else None),
        "price_change_6h_pct": _to_float(price_change.get("h6") if isinstance(price_change, dict) else None),
        # v3: valuation fields for the Filters panel bands. CoinGecko returns
        # market_cap_usd = null for unverified tokens; it is kept as None.
        "market_cap_usd": _to_float(_attr(attributes, "market_cap_usd")),
        "fdv_usd": _to_float(_attr(attributes, "fdv_usd")),
        "volume_1h_usd": _to_float(volume_usd.get("h1") if isinstance(volume_usd, dict) else None),
        "volume_6h_usd": _to_float(volume_usd.get("h6") if isinstance(volume_usd, dict) else None),
        "txns_24h": txns_24h,
        "source": source_path,
    }


def merge_pool_pages(new_pages: list[list[dict]], trending_pages: list[list[dict]], target: int = FEED_TARGET_POOLS) -> list[dict]:
    """Pure merge step for the Scout feed: interleave new_pools and
    trending_pools (page order kept), drop duplicate pool addresses (first
    occurrence wins) and cap at ``target``. Interleaving keeps both sources
    represented when the cap cuts the list."""
    new_flat = [p for page in new_pages for p in page]
    trend_flat = [p for page in trending_pages for p in page]
    merged: dict[str, dict] = {}
    for i in range(max(len(new_flat), len(trend_flat))):
        for src in (new_flat, trend_flat):
            if i < len(src):
                pool = src[i]
                addr = pool.get("address")
                if addr and addr != "n/a" and addr not in merged:
                    merged[addr] = pool
    return list(merged.values())[:target]


async def _pool_page(key: str, page: int) -> list[dict]:
    path = ENDPOINTS[key] + (f"?page={page}" if page > 1 else "")
    payload = await _get(path)
    return [_normalize_pool(item, ENDPOINTS[key]) for item in (payload.get("data", []) or [])]


def feed_page_budget(target: int) -> int:
    """v5: pages to request per source for a feed of ``target`` pools:
    ceil(target / 20) + 1, hard-capped at FEED_MAX_PAGES_PER_SOURCE
    (50 -> 4, 100 -> 6, 150 -> 9, 200 -> 10)."""
    target = max(1, int(target))
    return min(FEED_MAX_PAGES_PER_SOURCE, -(-target // FEED_POOLS_PER_PAGE) + 1)


async def fetch_pools_feed_live(target: int = FEED_TARGET_POOLS, page_fetcher=None) -> tuple[list[dict], bool]:
    """Fetch + merge new_pools and trending_pools from CoinGecko, normalized,
    until ``target`` unique pools are collected. Returns (pools, exhausted).

    Pages are requested in parallel rounds: round 1 asks for enough pages of
    each source to cover the target (2 pages each for the default 50), later
    rounds one more page of each source still serving rows, up to
    feed_page_budget(target) pages per source. A failed trending page (or a
    failed later new_pools page) is tolerated; new_pools page 1 must succeed
    for a live response. Fetching stops early when the target is reached,
    when a round adds no new unique pools, or when both sources are out of
    pages. ``exhausted`` is True only when fewer than ``target`` unique pools
    were merged because BOTH sources ran out of pages (an empty or short
    page) - never because of a failed request or the page budget.
    ``page_fetcher(key, page)`` defaults to _pool_page (looked up at call time
    so tests can patch it); main.py passes a short-lived page cache."""
    fetch_page = page_fetcher or _pool_page
    budget = feed_page_budget(target)
    first_round = min(budget, max(2, -(-target // (2 * FEED_POOLS_PER_PAGE))))
    new_pages: list[list[dict]] = []
    trending_pages: list[list[dict]] = []
    done = {"new_pools": False, "trending_pools": False}
    unique = 0
    page = 1
    while page <= budget:
        pages = list(range(1, first_round + 1)) if page == 1 else [page]
        jobs = [(key, p) for key in ("new_pools", "trending_pools") if not done[key] for p in pages]
        results = await asyncio.gather(*(fetch_page(key, p) for key, p in jobs), return_exceptions=True)
        for (key, p), res in zip(jobs, results):
            if isinstance(res, Exception):
                if key == "new_pools" and p == 1:
                    raise res if isinstance(res, CoinGeckoError) else CoinGeckoError(str(res))
                continue
            (new_pages if key == "new_pools" else trending_pages).append(res)
            if len(res) < FEED_POOLS_PER_PAGE:
                done[key] = True  # an empty or short page is the source's last page
        page += len(pages)
        merged = len(merge_pool_pages(new_pages, trending_pages, target))
        if merged >= target:
            break
        if merged <= unique:
            break  # this round added nothing new
        unique = merged
        if all(done.values()):
            break  # both sources exhausted
    pools = merge_pool_pages(new_pages, trending_pages, target)
    if not pools:
        raise CoinGeckoError("CoinGecko returned no pools for solana new_pools/trending_pools")
    return pools, len(pools) < target and all(done.values())


async def fetch_pools_live(target: int = FEED_TARGET_POOLS) -> list[dict]:
    """Fetch + merge new_pools and trending_pools from CoinGecko, normalized,
    until ``target`` unique pools are collected (v3: 50 by default). See
    fetch_pools_feed_live for the paging rules; this wrapper drops the
    ``exhausted`` flag for callers that only need the pools."""
    pools, _exhausted = await fetch_pools_feed_live(target)
    return pools


async def fetch_pool_ohlcv_live(pool_address: str, timeframe: str, aggregate: int, limit: int) -> list[dict]:
    """Fetch one pool's OHLCV candles for the Trends tab.
    Returns oldest-first: [{"t": iso8601 UTC str, "o": float, "h": float,
    "l": float, "c": float, "v": float}, ...]. Raises CoinGeckoError if the
    call fails or the response shape is unexpected. An empty list (not an
    error) is a valid result for a pool with no OHLCV history yet.
    """
    path = ENDPOINTS["pool_ohlcv"].format(pool_address=_q(pool_address), timeframe=_q(timeframe))
    # FIX-8: by default CoinGecko omits no-trade intervals, so `limit` candles
    # could span far more than the labelled range on a quiet pool.
    path = f"{path}?aggregate={aggregate}&limit={limit}&currency=usd&include_empty_intervals=true"
    payload = await _get(path)
    data = payload.get("data")
    attributes = data.get("attributes", {}) if isinstance(data, dict) else {}
    ohlcv_list = attributes.get("ohlcv_list", []) if isinstance(attributes, dict) else []
    candles: list[dict] = []
    for row in ohlcv_list:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        raw_ts, o, h, l, c, v = row[0], row[1], row[2], row[3], row[4], row[5]
        try:
            ts_iso = datetime.fromtimestamp(float(raw_ts), tz=timezone.utc).isoformat()
        except (TypeError, ValueError, OSError):
            continue
        candles.append(
            {
                "t": ts_iso,
                "o": _to_float(o),
                "h": _to_float(h),
                "l": _to_float(l),
                "c": _to_float(c),
                "v": _to_float(v),
            }
        )
    # CoinGecko returns newest-first; the Trends tab wants oldest-first so the
    # chart and % change calculations read left-to-right in time order.
    candles.sort(key=lambda row: row["t"])
    return candles


async def fetch_token_diligence_live(address: str) -> dict:
    """Fetch token info + token data + token pools for one Solana token address."""
    info_path = ENDPOINTS["token_info"].format(address=_q(address))
    data_path = ENDPOINTS["token_data"].format(address=_q(address))
    pools_path = ENDPOINTS["token_pools"].format(address=_q(address))
    # The three reads are independent: run them in parallel instead of
    # waiting for each in turn. A pools failure still degrades to an
    # empty pool list; info/data failures propagate as before.
    info_payload, data_payload, pools_payload = await asyncio.gather(
        _get(info_path), _get(data_path), _get(pools_path), return_exceptions=True
    )
    if isinstance(info_payload, Exception):
        raise info_payload
    if isinstance(data_payload, Exception):
        raise data_payload
    if isinstance(pools_payload, Exception):
        pools_payload = {"data": []}
    info_data = info_payload.get("data")
    data_data = data_payload.get("data")
    info_attrs = info_data.get("attributes", {}) if isinstance(info_data, dict) else {}
    data_attrs = data_data.get("attributes", {}) if isinstance(data_data, dict) else {}
    if not info_attrs and not data_attrs:
        raise CoinGeckoError(f"No token found for address {address}", status=404)
    volume_usd = _attr(data_attrs, "volume_usd", {}) or {}
    pools_data = pools_payload.get("data", []) or []
    normalized_pools = [_normalize_pool(p, pools_path) for p in pools_data]
    oldest_pool_age = None
    best_pool_liquidity = None
    if pools_data:
        ages = [p["age_hours"] for p in normalized_pools if p["age_hours"] is not None]
        liquidities = [p["liquidity_usd"] for p in normalized_pools if p["liquidity_usd"] is not None]
        oldest_pool_age = max(ages) if ages else None
        best_pool_liquidity = max(liquidities) if liquidities else None

    def field(value: Any, source_path: str) -> dict:
        return {"value": value if value is not None else "n/a", "source": source_path}

    holders_obj = info_attrs.get("holders") if isinstance(info_attrs.get("holders"), dict) else None
    extras = {
        "holders_count": holders_obj.get("count") if holders_obj else None,
        "holders_distribution": holders_obj.get("distribution_percentage") if holders_obj else None,
        "mint_authority": info_attrs.get("mint_authority"),
        "freeze_authority": info_attrs.get("freeze_authority"),
    }

    return {
        "name": field(_attr(info_attrs, "name") or _attr(data_attrs, "name"), info_path),
        "symbol": field(_attr(info_attrs, "symbol") or _attr(data_attrs, "symbol"), info_path),
        "address": field(address, info_path),
        "price_usd": field(_to_float(_attr(data_attrs, "price_usd")), data_path),
        "market_cap_usd": field(_to_float(_attr(data_attrs, "market_cap_usd")), data_path),
        "fdv_usd": field(_to_float(_attr(data_attrs, "fdv_usd")), data_path),
        "liquidity_usd": (
            field(_to_float(_attr(data_attrs, "total_reserve_in_usd")), data_path)
            if _to_float(_attr(data_attrs, "total_reserve_in_usd")) is not None
            else field(best_pool_liquidity, pools_path)
        ),
        "volume_24h_usd": field(
            _to_float(volume_usd.get("h24") if isinstance(volume_usd, dict) else None), data_path
        ),
        "pool_age_hours": field(oldest_pool_age, pools_path),
        "gt_score": field(_attr(info_attrs, "gt_score"), info_path),
        "description": field(_attr(info_attrs, "description"), info_path),
        "websites": field(_attr(info_attrs, "websites"), info_path),
        "pools_found": field(len(pools_data), pools_path),
        "pools": normalized_pools,
        "extras": extras,
    }



async def fetch_top_holders_live(address: str) -> dict:
    """Fetch the top token holders for one Solana token address.

    Returns {"source", "holders": [{address, amount, percentage}...],
    "top10_share_pct"}. Raises CoinGeckoError when the endpoint is
    unavailable (plan, network support, or no holder data for the token).
    """
    path = ENDPOINTS["top_holders"].format(address=_q(address))
    payload = await _get(path)
    # FIX-1: the documented shape is {"data": {"attributes": {"holders": [...]}}}
    data = payload.get("data") if isinstance(payload, dict) else None
    attrs = data.get("attributes") if isinstance(data, dict) else None
    items = attrs.get("holders") if isinstance(attrs, dict) else None
    if not isinstance(items, list):
        raise CoinGeckoError(f"Unexpected top_holders response shape for {address}")
    holders: list[dict] = []
    for item in items[:10]:
        if not isinstance(item, dict):
            continue
        label = item.get("label")
        holders.append(
            {
                "address": item.get("address"),
                "amount": _to_float(item.get("amount")),
                "percentage": _to_float(item.get("percentage")),
                # P3: CoinGecko's own wallet label (often null or a generic
                # "Wallet 1"); only used when it names a pool/LP/staking wallet.
                "label": label.strip()[:60] if isinstance(label, str) and label.strip() else None,
            }
        )
    pcts = [h["percentage"] for h in holders if h["percentage"] is not None]
    return {
        "source": path,
        "holders": holders,
        "top10_share_pct": round(sum(pcts), 2) if pcts else None,
    }

async def fetch_token_move_context_live(address: str) -> dict:
    """v3 Summary evidence for one token: its CoinGecko/GeckoTerminal
    categories, CoinGecko coin id (for Coin Insights) and every pool that
    trades it (fresh-pool activity). Two parallel calls; raises
    CoinGeckoError when token info is unavailable."""
    info_path = ENDPOINTS["token_info"].format(address=_q(address))
    pools_path = ENDPOINTS["token_pools"].format(address=_q(address))
    info_payload, pools_payload = await asyncio.gather(_get(info_path), _get(pools_path), return_exceptions=True)
    if isinstance(info_payload, Exception):
        raise info_payload if isinstance(info_payload, CoinGeckoError) else CoinGeckoError(str(info_payload))
    info_data = info_payload.get("data")
    attrs = info_data.get("attributes", {}) if isinstance(info_data, dict) else {}
    pools = [] if isinstance(pools_payload, Exception) else [
        _normalize_pool(p, pools_path) for p in (pools_payload.get("data", []) or [])
    ]
    cats = attrs.get("categories") if isinstance(attrs.get("categories"), list) else []
    gt_ids = attrs.get("gt_category_ids") if isinstance(attrs.get("gt_category_ids"), list) else []
    return {
        "categories": [str(c) for c in cats][:6],
        "gt_category_ids": [str(c) for c in gt_ids][:6],
        "coingecko_coin_id": attrs.get("coingecko_coin_id") or None,
        "pools": pools,
        "pools_available": not isinstance(pools_payload, Exception),
        "source": info_path,
    }


async def fetch_onchain_categories_live() -> dict[str, dict]:
    """GeckoTerminal onchain categories (top 50 by 24h volume), keyed by id,
    with their volume-change percentages. May be plan-gated: raises
    CoinGeckoError when unavailable."""
    path = ENDPOINTS["onchain_categories"] + "?sort=h24_volume_usd_desc"
    payload = await _get(path)
    out: dict[str, dict] = {}
    for item in payload.get("data", []) or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        a = item.get("attributes", {}) or {}
        vc = a.get("volume_change_percentage") or {}
        out[item["id"]] = {
            "name": a.get("name") or item["id"],
            "volume_change_1h_pct": _to_float(vc.get("h1")),
            "volume_change_6h_pct": _to_float(vc.get("h6")),
            "volume_change_24h_pct": _to_float(vc.get("h24")),
            "h24_volume_usd": _to_float(a.get("h24_volume_usd")),
            "reserve_in_usd": _to_float(a.get("reserve_in_usd")),
            "h24_tx_count": a.get("h24_tx_count"),
            "source": path,
        }
    if not out:
        raise CoinGeckoError("No onchain categories returned")
    return out


async def fetch_coin_insights_live(coin_id: str, days: int = 7, limit: int = 3) -> list[dict]:
    """CoinGecko Coin Insights (AI-generated insight titles/descriptions) for
    one coin id, newest first, limited to the last ``days`` days. May be
    plan-gated: raises CoinGeckoError when unavailable."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    path = f"{ENDPOINTS['coin_insights']}?coin_id={_q(coin_id)}&per_page={int(limit)}&from={since}"
    payload = await _get(path)
    items = payload if isinstance(payload, list) else (payload.get("data") if isinstance(payload, dict) else None) or []
    out = []
    for it in items[:limit]:
        if isinstance(it, dict) and it.get("title"):
            out.append({
                "title": str(it.get("title"))[:200],
                "description": str(it.get("description") or "")[:400],
                "posted_at": it.get("posted_at"),
                "source": ENDPOINTS["coin_insights"],
            })
    return out

# ---------------------------------------------------------------------------
# v4 SENTINEL - live fetchers for the monitoring tab. Same contract as the
# fetchers above: each one calls the async _get, parses defensively and
# raises CoinGeckoError when the endpoint is unavailable or the shape is
# unexpected. It never fabricates data; main.py turns a failure into an
# "unavailable" section via sentinel_unavailable().
# ---------------------------------------------------------------------------
SENTINEL_EVENTS_LIMIT = 20
SENTINEL_TRADES_LIMIT = 20


def pool_ohlcv_path(pool_address: str, timeframe: str) -> str:
    """P1: the exact OHLCV endpoint path, used to label investigation evidence."""
    return ENDPOINTS["pool_ohlcv"].format(pool_address=_q(pool_address), timeframe=_q(timeframe))


def sentinel_paths(token_address: str, pool_address: Optional[str] = None) -> dict[str, Optional[str]]:
    """The exact CoinGecko path each Sentinel section is read from (used as
    the per-section source label, also when the section is unavailable)."""
    return {
        "token_pools": ENDPOINTS["token_pools"].format(address=_q(token_address)),
        "pool_state": ENDPOINTS["pool_state"].format(address=_q(pool_address)) if pool_address else None,
        "pool_liquidity_events": (
            ENDPOINTS["pool_liquidity_events"].format(pool_address=_q(pool_address)) if pool_address else None
        ),
        "token_trades": ENDPOINTS["token_trades"].format(token_address=_q(token_address)),
        "top_holders": ENDPOINTS["top_holders"].format(address=_q(token_address)),
        "token_holders_chart": ENDPOINTS["token_holders_chart"].format(token_address=_q(token_address)),
        "token_price_simple": ENDPOINTS["token_price_simple"].format(addresses=_q(token_address)),
    }


def sentinel_unavailable(endpoint: str, source: Optional[str], reason: str) -> dict:
    """The one shape every failed Sentinel section takes - no figures at all."""
    return {"available": False, "endpoint": endpoint, "source": source, "reason": reason}


def _iso_or_none(value: Any) -> Optional[str]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError):
        return None


async def fetch_token_pools_live(address: str) -> list[dict]:
    """Every pool that trades one token (existing token_pools endpoint),
    normalized. Raises CoinGeckoError on failure or when no pool is found."""
    path = ENDPOINTS["token_pools"].format(address=_q(address))
    payload = await _get(path)
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise CoinGeckoError(f"Unexpected token_pools response shape for {address}")
    pools = [_normalize_pool(p, path) for p in items if isinstance(p, dict)]
    if not pools:
        raise CoinGeckoError(f"No pools found for token {address}", status=404)
    return pools


async def fetch_pool_state_live(pool_address: str) -> dict:
    """Current state of one pool (reserve/liquidity, base-token price, ...)."""
    path = ENDPOINTS["pool_state"].format(address=_q(pool_address))
    payload = await _get(path)
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("attributes"), dict):
        raise CoinGeckoError(f"Unexpected pool response shape for {pool_address}")
    return {"source": path, "pool": _normalize_pool(data, path)}


async def fetch_pool_liquidity_events_live(pool_address: str, limit: int = SENTINEL_EVENTS_LIMIT) -> dict:
    """Recent add/remove liquidity events for one pool, newest first."""
    path = ENDPOINTS["pool_liquidity_events"].format(pool_address=_q(pool_address))
    payload = await _get(path)
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise CoinGeckoError(f"Unexpected liquidity_events response shape for {pool_address}")
    events: list[dict] = []
    for item in items:
        attrs = item.get("attributes") if isinstance(item, dict) else None
        if not isinstance(attrs, dict):
            continue
        kind = str(attrs.get("kind") or "").lower()
        if kind not in ("add", "remove"):
            continue
        events.append({
            "kind": kind,
            "volume_usd": _to_float(attrs.get("volume_in_usd")),
            "time": _iso_or_none(attrs.get("block_timestamp")),
            "tx_hash": attrs.get("tx_hash"),
        })
    events.sort(key=lambda e: e["time"] or "", reverse=True)
    return {"source": path, "events": events[:limit]}


async def fetch_token_trades_live(token_address: str, limit: int = SENTINEL_TRADES_LIMIT) -> dict:
    """Most recent trades of one token across all pools, newest first
    (CoinGecko excludes trades it flags as anomalous by default)."""
    path = ENDPOINTS["token_trades"].format(token_address=_q(token_address))
    payload = await _get(path)
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise CoinGeckoError(f"Unexpected token trades response shape for {token_address}")
    trades: list[dict] = []
    for item in items:
        attrs = item.get("attributes") if isinstance(item, dict) else None
        if not isinstance(attrs, dict) or attrs.get("is_anomalous") is True:
            continue
        kind = str(attrs.get("kind") or "").lower()
        if kind not in ("buy", "sell"):
            continue
        trades.append({
            "kind": kind,
            "volume_usd": _to_float(attrs.get("volume_in_usd")),
            "time": _iso_or_none(attrs.get("block_timestamp")),
        })
    trades.sort(key=lambda t: t["time"] or "", reverse=True)
    return {"source": path, "trades": trades[:limit]}


async def fetch_token_holders_chart_live(token_address: str) -> dict:
    """Historical holder count (CoinGecko beta). Oldest-first points plus
    the latest point. Raises CoinGeckoError when no point is returned."""
    path = ENDPOINTS["token_holders_chart"].format(token_address=_q(token_address))
    payload = await _get(path)
    data = payload.get("data") if isinstance(payload, dict) else None
    attrs = data.get("attributes") if isinstance(data, dict) else None
    rows = attrs.get("token_holders_list") if isinstance(attrs, dict) else None
    if not isinstance(rows, list):
        raise CoinGeckoError(f"Unexpected holders_chart response shape for {token_address}")
    points: list[dict] = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        t, count = _iso_or_none(row[0]), _to_float(row[1])
        if t is None or count is None:
            continue
        points.append({"t": t, "holders": int(count)})
    points.sort(key=lambda p: p["t"])
    if not points:
        raise CoinGeckoError(f"No holder history returned for {token_address}", status=404)
    return {"source": path, "points": points, "latest": points[-1]}


async def fetch_token_price_simple_live(addresses: list[str]) -> dict:
    """USD price for up to a few token addresses in one call. Addresses that
    GeckoTerminal does not know are simply absent (never invented)."""
    addrs = [a for a in addresses if a][:30]
    if not addrs:
        raise CoinGeckoError("No token address supplied for token_price")
    path = ENDPOINTS["token_price_simple"].format(addresses=",".join(_q(a) for a in addrs))
    payload = await _get(path)
    data = payload.get("data") if isinstance(payload, dict) else None
    attrs = data.get("attributes") if isinstance(data, dict) else None
    raw = attrs.get("token_prices") if isinstance(attrs, dict) else None
    if not isinstance(raw, dict):
        raise CoinGeckoError("Unexpected token_price response shape")
    lowered = {str(k).lower(): v for k, v in raw.items()}
    prices: dict[str, Optional[float]] = {}
    for a in addrs:
        value = raw.get(a, lowered.get(a.lower()))
        prices[a] = _to_float(value)
    if all(v is None for v in prices.values()):
        raise CoinGeckoError("token_price returned no price for the requested address(es)", status=404)
    return {"source": path, "prices": prices}

# ---------------------------------------------------------------------------
# SAMPLE DATA — realistic but clearly-labelled fallback used whenever live
# CoinGecko calls are unavailable or fail. Keep shapes identical to the
# normalized live data above so scoring.py never has to care which mode
# produced a pool.
# ---------------------------------------------------------------------------
SAMPLE_SOURCE_TAG = "SAMPLE"
SAMPLE_POOLS: list[dict] = [
    {
        "name": "WIF/SOL",
        "address": "SampLe1WifSoLPooLAddre55xxxxxxxxxxxxxxxxxx",
        "token_address": "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        "liquidity_usd": 182_450.0,
        "age_hours": 72.0,
        "volume_24h_usd": 410_200.0,
        "price_usd": 1.84,
        "market_cap_usd": 1_840_000_000.0, "fdv_usd": 1_840_000_000.0,
        "txns_24h": {"buys": 980, "sells": 860},
        "source": SAMPLE_SOURCE_TAG,
    },
    {
        "name": "BONK/SOL",
        "address": "SampLe2BonkSoLPooLAddre55xxxxxxxxxxxxxxxxx",
        "token_address": "SampLeTokenBonkxxxxxxxxxxxxxxxxxxxxxxxxxxx",
        "liquidity_usd": 64_300.0,
        "age_hours": 5.5,
        "volume_24h_usd": 320_100.0,
        "price_usd": 0.0000182,
        "market_cap_usd": 1_190_000_000.0, "fdv_usd": 1_210_000_000.0,
        "txns_24h": {"buys": 540, "sells": 610},
        "source": SAMPLE_SOURCE_TAG,
    },
    {
        "name": "NEWPUP/SOL",
        "address": "SampLe3NewPupSoLPooLAddre55xxxxxxxxxxxxxxx",
        "liquidity_usd": 8_200.0,
        "age_hours": 0.4,
        "volume_24h_usd": 55_000.0,
        "price_usd": 0.0041,
        "market_cap_usd": None,            "fdv_usd": 4_100_000.0,
        "txns_24h": {"buys": 410, "sells": 12},
        "source": SAMPLE_SOURCE_TAG,
    },
    {
        "name": "RUGZ/SOL",
        "address": "SampLe4RugzSoLPooLAddre55xxxxxxxxxxxxxxxxx",
        "liquidity_usd": 3_100.0,
        "age_hours": 0.1,
        "volume_24h_usd": 1_200.0,
        "price_usd": 0.0000007,
        "market_cap_usd": None,            "fdv_usd": 700_000.0,
        "txns_24h": {"buys": 0, "sells": 44},
        "source": SAMPLE_SOURCE_TAG,
    },
    {
        "name": "DEADCAT/SOL",
        "address": "SampLe5DeadCatSoLPooLAddre55xxxxxxxxxxxxxx",
        "liquidity_usd": 28_900.0,
        "age_hours": 340.0,
        "volume_24h_usd": 310.0,
        "price_usd": 0.00061,
        "market_cap_usd": 610_000.0,       "fdv_usd": 610_000.0,
        "txns_24h": {"buys": 3, "sells": 1},
        "source": SAMPLE_SOURCE_TAG,
    },
    {
        "name": "SOLID/SOL",
        "address": "SampLe6SolidSoLPooLAddre55xxxxxxxxxxxxxxxx",
        "liquidity_usd": 512_000.0,
        "age_hours": 1200.0,
        "volume_24h_usd": 890_000.0,
        "price_usd": 4.12,
        "market_cap_usd": 41_200_000.0,    "fdv_usd": 61_800_000.0,
        "txns_24h": {"buys": 2100, "sells": 1950},
        "source": SAMPLE_SOURCE_TAG,
    },
]
SAMPLE_TOKENS: dict[str, dict] = {
    "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx": {
        "name": {"value": "dogwifhat (SAMPLE)", "source": SAMPLE_SOURCE_TAG},
        "symbol": {"value": "WIF", "source": SAMPLE_SOURCE_TAG},
        "address": {"value": "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx", "source": SAMPLE_SOURCE_TAG},
        "price_usd": {"value": 1.84, "source": SAMPLE_SOURCE_TAG},
        "market_cap_usd": {"value": 1_840_000_000.0, "source": SAMPLE_SOURCE_TAG},
        "fdv_usd": {"value": 1_840_000_000.0, "source": SAMPLE_SOURCE_TAG},
        "liquidity_usd": {"value": 182_450.0, "source": SAMPLE_SOURCE_TAG},
        "volume_24h_usd": {"value": 410_200.0, "source": SAMPLE_SOURCE_TAG},
        "pool_age_hours": {"value": 72.0, "source": SAMPLE_SOURCE_TAG},
        "gt_score": {"value": 78.5, "source": SAMPLE_SOURCE_TAG},
        "description": {
            "value": "Sample memo for demo purposes — dogwifhat is a Solana meme token.",
            "source": SAMPLE_SOURCE_TAG,
        },
        "websites": {"value": ["https://example.com"], "source": SAMPLE_SOURCE_TAG},
        "pools_found": {"value": 3, "source": SAMPLE_SOURCE_TAG},
    },
    "SampLeTokenBonkxxxxxxxxxxxxxxxxxxxxxxxxxxx": {
        "name": {"value": "Bonk (SAMPLE)", "source": SAMPLE_SOURCE_TAG},
        "symbol": {"value": "BONK", "source": SAMPLE_SOURCE_TAG},
        "address": {"value": "SampLeTokenBonkxxxxxxxxxxxxxxxxxxxxxxxxxxx", "source": SAMPLE_SOURCE_TAG},
        "price_usd": {"value": 0.0000182, "source": SAMPLE_SOURCE_TAG},
        "market_cap_usd": {"value": 1_190_000_000.0, "source": SAMPLE_SOURCE_TAG},
        "fdv_usd": {"value": 1_210_000_000.0, "source": SAMPLE_SOURCE_TAG},
        "liquidity_usd": {"value": 64_300.0, "source": SAMPLE_SOURCE_TAG},
        "volume_24h_usd": {"value": 320_100.0, "source": SAMPLE_SOURCE_TAG},
        "pool_age_hours": {"value": 5.5, "source": SAMPLE_SOURCE_TAG},
        "gt_score": {"value": 65.0, "source": SAMPLE_SOURCE_TAG},
        "description": {
            "value": "Sample memo for demo purposes — Bonk is a Solana meme token.",
            "source": SAMPLE_SOURCE_TAG,
        },
        "websites": {"value": ["https://example.com"], "source": SAMPLE_SOURCE_TAG},
        "pools_found": {"value": 5, "source": SAMPLE_SOURCE_TAG},
    },
}


def get_sample_pools() -> list[dict]:
    return [dict(pool) for pool in SAMPLE_POOLS]


def get_sample_pools_for_token(token_address: str) -> list[dict]:
    return [dict(pool) for pool in SAMPLE_POOLS if pool.get("token_address") == token_address]


def get_sample_token(address: str) -> Optional[dict]:
    return SAMPLE_TOKENS.get(address)


def list_sample_token_addresses() -> list[str]:
    return list(SAMPLE_TOKENS.keys())


# ---------------------------------------------------------------------------
# SAMPLE OHLCV — deterministic synthetic candles for the Trends tab, used
# whenever a live OHLCV call fails or is unavailable. Shaped identically to
# fetch_pool_ohlcv_live's output so main.py's series builder treats live and
# sample candles the same way.
# ---------------------------------------------------------------------------
def _hours_per_candle(range_key: str) -> float:
    """Hours spanned by one candle for a Trends range, derived from
    RANGE_PARAMS so sample data lines up with the same limit as live calls.
    """
    params = RANGE_PARAMS[range_key]
    timeframe = params["timeframe"]
    aggregate = params["aggregate"]
    if timeframe == "minute":
        return aggregate / 60.0
    if timeframe == "hour":
        return float(aggregate)
    return aggregate * 24.0  # "day"


def get_sample_ohlcv(pool_address: str, range_key: str) -> list[dict]:
    """Deterministic synthetic OHLCV candles for one SAMPLE pool, seeded off
    (pool_address, range_key) so repeated calls are stable within a session.
    The synthetic price walk is anchored so its last close equals the pool's
    current sample price_usd (i.e. "now" = the end of the range). Volume per
    candle is derived from the pool's sample 24h volume, scaled down to the
    fraction of a day each candle actually spans — it is a per-interval
    figure, not a rolling 24h total, same as the live OHLCV volume field.
    """
    pool = next((p for p in SAMPLE_POOLS if p["address"] == pool_address), None)
    if pool is None or range_key not in RANGE_PARAMS:
        return []
    limit = RANGE_PARAMS[range_key]["limit"]
    hours_per_candle = _hours_per_candle(range_key)
    rng = random.Random(f"{pool_address}:{range_key}:ohlcv")

    current_price = pool.get("price_usd") or 0.0001
    current_volume_24h = pool.get("volume_24h_usd") or 0.0
    volume_per_candle_base = current_volume_24h * (hours_per_candle / 24.0)

    # Multiplicative random walk, rescaled so the LAST close lands exactly on
    # current_price (the pool's "now" value, matching what Scout shows).
    multipliers = [1.0]
    for _ in range(limit - 1):
        multipliers.append(multipliers[-1] * (1 + rng.uniform(-0.035, 0.04)))
    scale = (current_price / multipliers[-1]) if multipliers[-1] else current_price
    closes = [m * scale for m in multipliers]

    now = datetime.now(timezone.utc)
    candles: list[dict] = []
    for i in range(limit):
        close = closes[i]
        open_ = closes[i - 1] if i > 0 else close * rng.uniform(0.995, 1.005)
        high = max(open_, close) * rng.uniform(1.0, 1.02)
        low = min(open_, close) * rng.uniform(0.98, 1.0)
        volume = max(0.0, volume_per_candle_base * rng.uniform(0.3, 1.9))
        timestamp = now - timedelta(hours=hours_per_candle * (limit - 1 - i))
        candles.append(
            {
                "t": timestamp.isoformat(),
                "o": open_,
                "h": high,
                "l": low,
                "c": close,
                "v": volume,
            }
        )
    return candles

# ---------------------------------------------------------------------------
# v4 SAMPLE SENTINEL FIXTURES - deterministic, clearly labelled SAMPLE data
# for the two built-in sample tokens (WIF, BONK) and their sample pools, in
# exactly the shapes the live Sentinel fetchers return. Timestamps are
# relative to "now" like get_sample_ohlcv; every figure is seeded off the
# address so repeated checks return identical values (a SAMPLE watchlist
# therefore never fires alerts by itself).
# ---------------------------------------------------------------------------
SAMPLE_HOLDER_COUNTS: dict[str, int] = {
    "SampLeTokenWifxxxxxxxxxxxxxxxxxxxxxxxxxxxx": 186_420,
    "SampLeTokenBonkxxxxxxxxxxxxxxxxxxxxxxxxxxx": 912_300,
}


def _sample_pool_by_address(pool_address: str) -> Optional[dict]:
    return next((dict(p) for p in SAMPLE_POOLS if p["address"] == pool_address), None)


def _sample_now_hour() -> datetime:
    # Anchored to the current hour so two checks a few minutes apart see the
    # same SAMPLE events/trades (no phantom "new" events between checks).
    return datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)


def get_sample_pool_state(pool_address: str) -> Optional[dict]:
    pool = _sample_pool_by_address(pool_address)
    if pool is None:
        return None
    return {"source": SAMPLE_SOURCE_TAG, "pool": pool}


def get_sample_liquidity_events(pool_address: str) -> Optional[dict]:
    pool = _sample_pool_by_address(pool_address)
    if pool is None:
        return None
    rng = random.Random(f"{pool_address}:liquidity_events")
    liquidity = pool.get("liquidity_usd") or 10_000.0
    now = _sample_now_hour()
    events = []
    for i in range(6):
        kind = "add" if rng.random() < 0.55 else "remove"
        events.append({
            "kind": kind,
            "volume_usd": round(liquidity * rng.uniform(0.004, 0.04), 2),  # small: under every alert threshold
            "time": (now - timedelta(hours=2 + i * 3.5)).isoformat(),
            "tx_hash": None,
        })
    return {"source": SAMPLE_SOURCE_TAG, "events": events}


def get_sample_token_trades(token_address: str) -> Optional[dict]:
    pools = get_sample_pools_for_token(token_address)
    if not pools:
        return None
    txns = pools[0].get("txns_24h") or {}
    buys, sells = txns.get("buys") or 1, txns.get("sells") or 1
    sell_ratio = sells / float(buys + sells)
    rng = random.Random(f"{token_address}:trades")
    now = _sample_now_hour()
    trades = []
    for i in range(SENTINEL_TRADES_LIMIT):
        trades.append({
            "kind": "sell" if rng.random() < sell_ratio else "buy",
            "volume_usd": round(rng.uniform(40.0, 2_400.0), 2),
            "time": (now - timedelta(minutes=3 * i + 1)).isoformat(),
        })
    return {"source": SAMPLE_SOURCE_TAG, "trades": trades}


def get_sample_holders_chart(token_address: str) -> Optional[dict]:
    latest = SAMPLE_HOLDER_COUNTS.get(token_address)
    if latest is None:
        return None
    rng = random.Random(f"{token_address}:holders")
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    counts = [latest]
    for _ in range(6):
        counts.append(int(counts[-1] / (1 + rng.uniform(0.0005, 0.006))))
    counts.reverse()  # oldest first, ending exactly at `latest`
    points = [{"t": (today - timedelta(days=6 - i)).isoformat(), "holders": c} for i, c in enumerate(counts)]
    return {"source": SAMPLE_SOURCE_TAG, "points": points, "latest": points[-1]}


def get_sample_token_price(addresses: list[str]) -> Optional[dict]:
    prices = {}
    for a in addresses:
        token = SAMPLE_TOKENS.get(a)
        if token is not None:
            prices[a] = (token.get("price_usd") or {}).get("value")
    if not prices:
        return None
    return {"source": SAMPLE_SOURCE_TAG, "prices": prices}

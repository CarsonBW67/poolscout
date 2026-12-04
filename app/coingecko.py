"""
CoinGecko onchain API client for PoolScout.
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
from datetime import datetime, timezone
from typing import Any, Optional
import httpx

# ---------------------------------------------------------------------------
# CONFIG BLOCK — every CoinGecko onchain endpoint path PoolScout calls.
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
}
REQUEST_TIMEOUT_SECONDS = 10.0


# ---------------------------------------------------------------------------
class CoinGeckoError(Exception):
    """Raised whenever a live CoinGecko call cannot be completed or parsed."""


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


async def _get(path: str) -> dict[str, Any]:
    config = get_plan_config()
    url = f"{config['base_url']}{path}"
    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.get(url, headers=config["headers"])
            if response.status_code != 200:
                raise CoinGeckoError(
                    f"CoinGecko returned HTTP {response.status_code} for {path}: {response.text[:200]}"
                )
            return response.json()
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
    """Turn one raw CoinGecko onchain pool object into PoolScout's shape."""
    attributes = pool_obj.get("attributes", {}) if isinstance(pool_obj, dict) else {}
    volume_usd = _attr(attributes, "volume_usd", {}) or {}
    reserve_usd = _to_float(_attr(attributes, "reserve_in_usd"))
    transactions = _attr(attributes, "transactions", {}) or {}
    h24_txns = transactions.get("h24", {}) if isinstance(transactions, dict) else {}
    txns_24h = {
        "buys": h24_txns.get("buys") if isinstance(h24_txns, dict) else None,
        "sells": h24_txns.get("sells") if isinstance(h24_txns, dict) else None,
    }
    name = _attr(attributes, "name", "n/a")
    address = _attr(attributes, "address", "n/a")
    return {
        "name": name if name else "n/a",
        "address": address if address else "n/a",
        "liquidity_usd": reserve_usd,
        "age_hours": _age_hours_from_created_at(_attr(attributes, "pool_created_at")),
        "volume_24h_usd": _to_float(volume_usd.get("h24") if isinstance(volume_usd, dict) else None),
        "price_usd": _to_float(_attr(attributes, "base_token_price_usd")),
        "txns_24h": txns_24h,
        "source": source_path,
    }


async def fetch_pools_live() -> list[dict]:
    """Fetch + merge new_pools and trending_pools from CoinGecko, normalized."""
    pools: dict[str, dict] = {}
    new_payload = await _get(ENDPOINTS["new_pools"])
    for item in new_payload.get("data", []) or []:
        normalized = _normalize_pool(item, ENDPOINTS["new_pools"])
        pools[normalized["address"]] = normalized
    try:
        trending_payload = await _get(ENDPOINTS["trending_pools"])
        for item in trending_payload.get("data", []) or []:
            normalized = _normalize_pool(item, ENDPOINTS["trending_pools"])
            pools.setdefault(normalized["address"], normalized)
    except CoinGeckoError:
        # new_pools alone is already enough to serve a scout response.
        pass
    if not pools:
        raise CoinGeckoError("CoinGecko returned no pools for solana new_pools/trending_pools")
    return list(pools.values())


async def fetch_token_diligence_live(address: str) -> dict:
    """Fetch token info + token data + token pools for one Solana token address."""
    info_path = ENDPOINTS["token_info"].format(address=address)
    data_path = ENDPOINTS["token_data"].format(address=address)
    pools_path = ENDPOINTS["token_pools"].format(address=address)
    info_payload = await _get(info_path)
    data_payload = await _get(data_path)
    try:
        pools_payload = await _get(pools_path)
    except CoinGeckoError:
        pools_payload = {"data": []}
    info_data = info_payload.get("data")
    data_data = data_payload.get("data")
    info_attrs = info_data.get("attributes", {}) if isinstance(info_data, dict) else {}
    data_attrs = data_data.get("attributes", {}) if isinstance(data_data, dict) else {}
    if not info_attrs and not data_attrs:
        raise CoinGeckoError(f"No token found for address {address}")
    volume_usd = _attr(data_attrs, "volume_usd", {}) or {}
    pools_data = pools_payload.get("data", []) or []
    oldest_pool_age = None
    best_pool_liquidity = None
    if pools_data:
        normalized_pools = [_normalize_pool(p, pools_path) for p in pools_data]
        ages = [p["age_hours"] for p in normalized_pools if p["age_hours"] is not None]
        liquidities = [p["liquidity_usd"] for p in normalized_pools if p["liquidity_usd"] is not None]
        oldest_pool_age = max(ages) if ages else None
        best_pool_liquidity = max(liquidities) if liquidities else None

    def field(value: Any, source_path: str) -> dict:
        return {"value": value if value is not None else "n/a", "source": source_path}

    return {
        "name": field(_attr(info_attrs, "name") or _attr(data_attrs, "name"), info_path),
        "symbol": field(_attr(info_attrs, "symbol") or _attr(data_attrs, "symbol"), info_path),
        "address": field(address, info_path),
        "price_usd": field(_to_float(_attr(data_attrs, "price_usd")), data_path),
        "market_cap_usd": field(_to_float(_attr(data_attrs, "market_cap_usd")), data_path),
        "fdv_usd": field(_to_float(_attr(data_attrs, "fdv_usd")), data_path),
        "liquidity_usd": field(
            _to_float(_attr(data_attrs, "total_reserve_in_usd")) or best_pool_liquidity, data_path
        ),
        "volume_24h_usd": field(
            _to_float(volume_usd.get("h24") if isinstance(volume_usd, dict) else None), data_path
        ),
        "pool_age_hours": field(oldest_pool_age, pools_path),
        "gt_score": field(_attr(info_attrs, "gt_score"), info_path),
        "description": field(_attr(info_attrs, "description"), info_path),
        "websites": field(_attr(info_attrs, "websites"), info_path),
        "pools_found": field(len(pools_data), pools_path),
    }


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
        "liquidity_usd": 182_450.0,
        "age_hours": 72.0,
        "volume_24h_usd": 410_200.0,
        "price_usd": 1.84,
        "txns_24h": {"buys": 980, "sells": 860},
        "source": SAMPLE_SOURCE_TAG,
    },
    {
        "name": "BONK/SOL",
        "address": "SampLe2BonkSoLPooLAddre55xxxxxxxxxxxxxxxxx",
        "liquidity_usd": 64_300.0,
        "age_hours": 5.5,
        "volume_24h_usd": 320_100.0,
        "price_usd": 0.0000182,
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


def get_sample_token(address: str) -> Optional[dict]:
    return SAMPLE_TOKENS.get(address)


def list_sample_token_addresses() -> list[str]:
    return list(SAMPLE_TOKENS.keys())

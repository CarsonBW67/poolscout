"""Direct Solana JSON-RPC reads - PoolScout's native on-chain check.

PoolScout's market data comes from the CoinGecko onchain API. This module is
the one place that talks to Solana itself: it reads a token's mint account
via getAccountInfo and parses the SPL Token mint layout (the base field
offsets are identical for the classic Token program and Token-2022), so
mint / freeze authority and total supply can be verified on-chain instead
of only through an API. No API key is required; set SOLANA_RPC_URL to use
a different RPC endpoint.
"""
from __future__ import annotations

import base64
import os
import struct

import httpx

DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"
TOKEN_PROGRAMS = {
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA": "SPL Token",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb": "Token-2022",
}
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


class SolanaRPCError(Exception):
    """Raised when the direct RPC read cannot produce mint info."""


def _b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    out = ""
    while n > 0:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    pad = 0
    for b in raw:
        if b == 0:
            pad += 1
        else:
            break
    return "1" * pad + out


def parse_mint_account(data: bytes) -> dict:
    """Parse the base SPL mint layout (82 bytes).

    Offsets: mint authority COption (u32 + 32-byte pubkey) at 0..36,
    supply u64 at 36..44, decimals u8 at 44, is_initialized at 45,
    freeze authority COption at 46..82. Token-2022 keeps the same base
    layout and appends extensions after byte 82.
    """
    if len(data) < 82:
        raise SolanaRPCError("account data too short to be a token mint")
    mint_opt = struct.unpack("<I", data[0:4])[0]
    mint_authority = _b58encode(data[4:36]) if mint_opt == 1 else None
    supply_raw = struct.unpack("<Q", data[36:44])[0]
    decimals = data[44]
    freeze_opt = struct.unpack("<I", data[46:50])[0]
    freeze_authority = _b58encode(data[50:82]) if freeze_opt == 1 else None
    return {
        "mint_authority": mint_authority,
        "freeze_authority": freeze_authority,
        "supply_raw": supply_raw,
        "decimals": decimals,
        "supply": supply_raw / (10 ** decimals),
    }


async def fetch_mint_info_rpc(token_address: str) -> dict:
    rpc_url = os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC_URL)
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "getAccountInfo",
        "params": [token_address, {"encoding": "base64"}],
    }
    try:
        # trust_env=False: the RPC call must go direct - a stray proxy env
        # var on the host must not break or reroute this on-chain read.
        async with httpx.AsyncClient(timeout=20.0, trust_env=False) as client:
            resp = await client.post(rpc_url, json=payload)
            resp.raise_for_status()
            body = resp.json()
    except Exception as exc:
        # FIX-14: never echo the exception text - it can contain the RPC URL
        # (and a keyed provider's ?api-key=...).
        raise SolanaRPCError(f"Solana RPC request failed ({type(exc).__name__})") from exc
    if body.get("error"):
        raise SolanaRPCError(f"Solana RPC error: {body['error']}")
    value = (body.get("result") or {}).get("value")
    if not value:
        raise SolanaRPCError("account not found on Solana")
    owner = value.get("owner")
    if owner not in TOKEN_PROGRAMS:
        raise SolanaRPCError(f"account is not an SPL token mint (owner program {owner})")
    info = parse_mint_account(base64.b64decode(value["data"][0]))
    info["program"] = TOKEN_PROGRAMS[owner]
    try:
        rpc_host = httpx.URL(rpc_url).host or "custom RPC"
    except Exception:
        rpc_host = "custom RPC"
    info["source"] = f"Solana RPC getAccountInfo ({rpc_host})"  # FIX-14: host only, never the full URL
    return info

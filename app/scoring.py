"""
Transparent risk scoring rules for PoolScout.
Score starts at 100 and deducts points for each risk signal present on a
pool. Every deduction is also returned as a human-readable reason string so
the UI can show exactly why a pool received its score. These rules are
documented in README.md as well — keep the two in sync if you change them
here.
Rules (score starts at 100):
- Liquidity < $10,000                         -40
- $10,000 <= Liquidity < $50,000               -20
- Pool age < 1 hour (brand new)                -15
- 1 hour <= Pool age < 24 hours                -5
- 24h volume / liquidity ratio > 20            -15  (wash-trade smell)
- 24h volume / liquidity ratio < 0.05          -10  (dead pool)
- 24h buys == 0 or 24h sells == 0 (one-sided)  -10
- Reserve (liquidity) data missing             -10
- Price data missing                           -10
Verdicts:
- score >= 70            -> "Lower risk signals"
- 40 <= score < 70        -> "Mixed risk signals"
- score < 40              -> "Higher risk signals"
"""
from __future__ import annotations
from typing import Optional

LIQUIDITY_VERY_LOW_USD = 10_000
LIQUIDITY_LOW_USD = 50_000
AGE_BRAND_NEW_HOURS = 1
AGE_YOUNG_HOURS = 24
VOLUME_LIQUIDITY_WASH_RATIO = 20
VOLUME_LIQUIDITY_DEAD_RATIO = 0.05
WORTH_A_LOOK_THRESHOLD = 70
SPECULATIVE_THRESHOLD = 40


def score_pool(pool: dict) -> dict:
    """Return a new dict: the input pool plus score, verdict, and reasons."""
    score = 100
    reasons: list[str] = []
    reason_categories: list[str] = []
    breakdown = {"liquidity": 0, "age": 0, "volume": 0, "activity": 0, "data": 0}
    liquidity: Optional[float] = pool.get("liquidity_usd")
    age_hours: Optional[float] = pool.get("age_hours")
    volume_24h: Optional[float] = pool.get("volume_24h_usd")
    price: Optional[float] = pool.get("price_usd")
    txns_24h = pool.get("txns_24h") or {}
    buys = txns_24h.get("buys")
    sells = txns_24h.get("sells")
    # --- Liquidity ---
    if liquidity is None:
        score -= 10
        breakdown["liquidity"] -= 10
        reasons.append("Reserve (liquidity) data missing (-10)")
        reason_categories.append("liquidity")
    elif liquidity < LIQUIDITY_VERY_LOW_USD:
        score -= 40
        breakdown["liquidity"] -= 40
        reasons.append(f"Liquidity below ${LIQUIDITY_VERY_LOW_USD:,} (-40)")
        reason_categories.append("liquidity")
    elif liquidity < LIQUIDITY_LOW_USD:
        score -= 20
        breakdown["liquidity"] -= 20
        reasons.append(f"Liquidity below ${LIQUIDITY_LOW_USD:,} (-20)")
        reason_categories.append("liquidity")
    # --- Pool age ---
    if age_hours is None:
        reasons.append("Pool age unknown (no deduction)")
        reason_categories.append("age")
    elif age_hours < AGE_BRAND_NEW_HOURS:
        score -= 15
        breakdown["age"] -= 15
        reasons.append("Pool is brand new, under 1 hour old (-15)")
        reason_categories.append("age")
    elif age_hours < AGE_YOUNG_HOURS:
        score -= 5
        breakdown["age"] -= 5
        reasons.append("Pool is under 24 hours old (-5)")
        reason_categories.append("age")
    # --- 24h volume / liquidity ratio ---
    if volume_24h is not None and liquidity:
        ratio = volume_24h / liquidity
        if ratio > VOLUME_LIQUIDITY_WASH_RATIO:
            score -= 15
            breakdown["volume"] -= 15
            reasons.append(f"24h volume/liquidity ratio {ratio:.1f}x is unusually high (-15) - may indicate unusual trading activity; this metric alone cannot establish wash trading")
            reason_categories.append("volume")
        elif ratio < VOLUME_LIQUIDITY_DEAD_RATIO:
            score -= 10
            breakdown["volume"] -= 10
            reasons.append(f"24h volume/liquidity ratio {ratio:.3f}x is very low (-10) - little trading activity relative to liquidity; may also reflect a new or quiet market")
            reason_categories.append("volume")
    # --- Buy/sell extremes ---
    if buys is not None and sells is not None:
        if sells == 0 or buys == 0:
            score -= 10
            breakdown["activity"] -= 10
            reasons.append("24h buys or sells are zero (-10) - one-sided flow; on its own this does not prove manipulation")
            reason_categories.append("activity")
    else:
        reasons.append("Transaction counts unavailable (no deduction)")
        reason_categories.append("activity")
    # --- Missing price data ---
    if price is None:
        score -= 10
        breakdown["data"] -= 10
        reasons.append("Price data missing (-10)")
        reason_categories.append("data")
    score = max(0, min(100, score))
    if score >= WORTH_A_LOOK_THRESHOLD:
        verdict = "Lower risk signals"
    elif score >= SPECULATIVE_THRESHOLD:
        verdict = "Mixed risk signals"
    else:
        verdict = "Higher risk signals"
    if not reasons:
        reasons.append("No risk signals triggered")
        reason_categories.append("all")
    result = dict(pool)
    result["score"] = score
    result["verdict"] = verdict
    result["reasons"] = reasons
    result["breakdown"] = breakdown
    result["reason_categories"] = reason_categories
    return result

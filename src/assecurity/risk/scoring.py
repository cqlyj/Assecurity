"""Composite risk scoring — deterministic weighted aggregation of all risk signals."""

from __future__ import annotations

from assecurity.risk.types import RiskAssessment, RiskFactor, RiskLevel


def compute_composite_risk(
    token_address: str, results: dict[str, dict]
) -> RiskAssessment:
    factors: list[RiskFactor] = []
    score = 0.0
    weights_used = 0.0
    token_name = ""
    token_symbol = ""

    # ── DexScreener signals ──────────────────────────────────
    dex = results.get("dexscreener", {})
    if dex and "error" not in dex:
        token_name = dex.get("base_token", {}).get("name", token_name)
        token_symbol = dex.get("base_token", {}).get("symbol", token_symbol)

        liquidity = float(dex.get("liquidity_usd", 0) or 0)
        volume = float(dex.get("volume_24h", 0) or 0)
        fdv = float(dex.get("fdv", 0) or 0)
        price_change = float(dex.get("price_change_24h", 0) or 0)

        # Low liquidity
        if liquidity < 10_000:
            s = 1.0
            factors.append(
                RiskFactor(
                    source="dexscreener",
                    category="liquidity",
                    detail=f"Very low liquidity: ${liquidity:,.0f}",
                    severity=s,
                )
            )
        elif liquidity < 50_000:
            s = 0.6
            factors.append(
                RiskFactor(
                    source="dexscreener",
                    category="liquidity",
                    detail=f"Low liquidity: ${liquidity:,.0f}",
                    severity=s,
                )
            )
        else:
            s = 0.0
        score += s * 25
        weights_used += 25

        # Low volume
        if volume < 5_000:
            s = 0.8
            factors.append(
                RiskFactor(
                    source="dexscreener",
                    category="volume",
                    detail=f"Very low 24h volume: ${volume:,.0f}",
                    severity=s,
                )
            )
        elif volume < 50_000:
            s = 0.4
            factors.append(
                RiskFactor(
                    source="dexscreener",
                    category="volume",
                    detail=f"Low 24h volume: ${volume:,.0f}",
                    severity=s,
                )
            )
        else:
            s = 0.0
        score += s * 15
        weights_used += 15

        # Extreme price change
        if abs(price_change) > 50:
            s = 0.7
            factors.append(
                RiskFactor(
                    source="dexscreener",
                    category="volatility",
                    detail=f"Extreme 24h price change: {price_change:+.1f}%",
                    severity=s,
                )
            )
            score += s * 10
        weights_used += 10

        # Tiny market cap / FDV
        if 0 < fdv < 100_000:
            s = 0.9
            factors.append(
                RiskFactor(
                    source="dexscreener",
                    category="market_cap",
                    detail=f"Micro FDV: ${fdv:,.0f}",
                    severity=s,
                )
            )
            score += s * 10
            weights_used += 10

        # Young pair
        pair_created = dex.get("pair_created_at", "")
        if pair_created:
            import time

            try:
                age_hours = (time.time() * 1000 - int(pair_created)) / (3600 * 1000)
                if age_hours < 24:
                    s = 0.9
                    factors.append(
                        RiskFactor(
                            source="dexscreener",
                            category="age",
                            detail=f"Pair created {age_hours:.0f}h ago",
                            severity=s,
                        )
                    )
                    score += s * 15
                    weights_used += 15
                elif age_hours < 168:  # 1 week
                    s = 0.5
                    factors.append(
                        RiskFactor(
                            source="dexscreener",
                            category="age",
                            detail=f"Pair created {age_hours / 24:.0f}d ago",
                            severity=s,
                        )
                    )
                    score += s * 15
                    weights_used += 15
            except (ValueError, TypeError):
                pass

    # ── Honeypot.is signals ──────────────────────────────────
    hp = results.get("honeypot", {})
    if hp and "error" not in hp:
        token_name = hp.get("token_name", "") or token_name
        token_symbol = hp.get("token_symbol", "") or token_symbol

        if hp.get("is_honeypot"):
            factors.append(
                RiskFactor(
                    source="honeypot_is",
                    category="honeypot",
                    detail="Token is a HONEYPOT",
                    severity=1.0,
                )
            )
            score += 30
            weights_used += 30
        else:
            weights_used += 30

        buy_tax = float(hp.get("buy_tax", 0) or 0)
        sell_tax = float(hp.get("sell_tax", 0) or 0)
        if sell_tax > 10:
            s = min(sell_tax / 50, 1.0)
            factors.append(
                RiskFactor(
                    source="honeypot_is",
                    category="tax",
                    detail=f"High sell tax: {sell_tax:.1f}%",
                    severity=s,
                )
            )
            score += s * 15
            weights_used += 15
        if buy_tax > 10:
            s = min(buy_tax / 50, 1.0)
            factors.append(
                RiskFactor(
                    source="honeypot_is",
                    category="tax",
                    detail=f"High buy tax: {buy_tax:.1f}%",
                    severity=s,
                )
            )
            score += s * 10
            weights_used += 10

        risk_details = hp.get("risk_details", [])
        if isinstance(risk_details, list):
            for rd in risk_details[:5]:
                if isinstance(rd, str) and len(rd) > 3:
                    factors.append(
                        RiskFactor(
                            source="honeypot_is",
                            category="flag",
                            detail=rd,
                            severity=0.5,
                        )
                    )
                elif isinstance(rd, dict):
                    factors.append(
                        RiskFactor(
                            source="honeypot_is",
                            category="flag",
                            detail=str(rd.get("description", rd)),
                            severity=0.5,
                        )
                    )

    # ── ZARQ signals ─────────────────────────────────────────
    zarq_s = results.get("zarq_safety", {})
    if "error" not in zarq_s and zarq_s.get("source") == "zarq":
        passed = zarq_s.get("passed", zarq_s.get("pass", None))
        if passed is False:
            factors.append(
                RiskFactor(
                    source="zarq",
                    category="safety_check",
                    detail="ZARQ safety check FAILED",
                    severity=0.9,
                )
            )
            score += 20
        weights_used += 20

    zarq_r = results.get("zarq_rating", {})
    if "error" not in zarq_r and zarq_r.get("source") == "zarq":
        grade = zarq_r.get("rating", zarq_r.get("grade", ""))
        if grade:
            grade_scores = {
                "A+": 0,
                "A": 0.05,
                "A-": 0.1,
                "B+": 0.2,
                "B": 0.3,
                "B-": 0.4,
                "C+": 0.5,
                "C": 0.6,
                "C-": 0.7,
                "D": 0.85,
                "F": 1.0,
            }
            s = grade_scores.get(str(grade).upper(), 0.5)
            if s > 0.3:
                factors.append(
                    RiskFactor(
                        source="zarq",
                        category="trust_score",
                        detail=f"ZARQ trust rating: {grade}",
                        severity=s,
                    )
                )
            score += s * 20
            weights_used += 20

    # ── Normalize ────────────────────────────────────────────
    if weights_used > 0:
        normalized_score = (score / weights_used) * 100
    else:
        normalized_score = 50.0  # unknown = medium risk

    normalized_score = max(0.0, min(100.0, normalized_score))

    if normalized_score >= 65:
        level = RiskLevel.HIGH
    elif normalized_score >= 35:
        level = RiskLevel.MEDIUM
    else:
        level = RiskLevel.LOW

    return RiskAssessment(
        risk_level=level,
        risk_score=round(normalized_score, 1),
        factors=factors,
        token_name=token_name,
        token_symbol=token_symbol,
        raw_data=results,
    )

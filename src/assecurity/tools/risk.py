"""Risk assessment tools — all free, no signup required."""

from __future__ import annotations

import json

import httpx
from langchain_core.tools import tool

from assecurity.risk.scoring import compute_composite_risk
from assecurity.risk.types import RiskAssessment

_TIMEOUT = httpx.Timeout(15.0, connect=10.0)


# ── DexScreener (free, no auth, 300 req/min) ────────────────

@tool
async def dexscreener_token(address: str) -> dict:
    """Fetch real-time DEX pair data for a token: liquidity, volume, price change, market cap."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            r = await client.get(f"https://api.dexscreener.com/latest/dex/tokens/{address}")
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError as e:
        return {"error": f"dexscreener_http_error: {e}", "source": "dexscreener"}

    pairs = data.get("pairs") or []
    if not pairs:
        return {"error": "no_pairs_found", "source": "dexscreener", "address": address}

    best = max(pairs, key=lambda p: float(p.get("liquidity", {}).get("usd", 0) or 0))
    return {
        "source": "dexscreener",
        "pair_address": best.get("pairAddress", ""),
        "dex": best.get("dexId", ""),
        "chain": best.get("chainId", ""),
        "base_token": best.get("baseToken", {}),
        "price_usd": best.get("priceUsd", "0"),
        "price_change_24h": best.get("priceChange", {}).get("h24", 0),
        "volume_24h": best.get("volume", {}).get("h24", 0),
        "liquidity_usd": best.get("liquidity", {}).get("usd", 0),
        "fdv": best.get("fdv", 0),
        "market_cap": best.get("marketCap", 0),
        "txns_24h": best.get("txns", {}).get("h24", {}),
        "pair_created_at": best.get("pairCreatedAt", ""),
    }


# ── Honeypot.is (free, no key) ──────────────────────────────

@tool
async def honeypot_check(address: str, chain_id: int = 1) -> dict:
    """Check if a token is a honeypot. Returns scam indicators, buy/sell taxes, holder analysis."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            r = await client.get(
                "https://api.honeypot.is/v2/IsHoneypot",
                params={"address": address, "chainID": chain_id},
            )
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError as e:
        return {"error": f"honeypot_http_error: {e}", "source": "honeypot_is"}

    hp = data.get("honeypotResult", {})
    sim = data.get("simulationResult", {})
    token_info = data.get("token", {})
    flags = data.get("flags", [])
    summary = data.get("summary", {})

    return {
        "source": "honeypot_is",
        "is_honeypot": hp.get("isHoneypot", None),
        "honeypot_reason": hp.get("honeypotReason", ""),
        "buy_tax": sim.get("buyTax", 0),
        "sell_tax": sim.get("sellTax", 0),
        "transfer_tax": sim.get("transferTax", 0),
        "buy_gas": sim.get("buyGas", ""),
        "sell_gas": sim.get("sellGas", ""),
        "token_name": token_info.get("name", ""),
        "token_symbol": token_info.get("symbol", ""),
        "total_holders": token_info.get("totalHolders", 0),
        "flags": flags,
        "risk_level": summary.get("riskLevel", ""),
        "risk_details": summary.get("risk", []),
    }


# ── CoinGecko Public API (free, no key, 10-30 req/min) ──────

@tool
async def coingecko_token(coin_id: str) -> dict:
    """Fetch market data for an established token by CoinGecko ID: market cap, volume, age, community."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            r = await client.get(
                f"https://api.coingecko.com/api/v3/coins/{coin_id}",
                params={
                    "localization": "false",
                    "tickers": "false",
                    "market_data": "true",
                    "community_data": "true",
                    "developer_data": "false",
                    "sparkline": "false",
                },
            )
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError as e:
        return {"error": f"coingecko_http_error: {e}", "source": "coingecko"}

    md = data.get("market_data", {})
    return {
        "source": "coingecko",
        "id": data.get("id", ""),
        "name": data.get("name", ""),
        "symbol": data.get("symbol", ""),
        "market_cap_usd": md.get("market_cap", {}).get("usd", 0),
        "total_volume_usd": md.get("total_volume", {}).get("usd", 0),
        "price_change_24h_pct": md.get("price_change_percentage_24h", 0),
        "price_change_7d_pct": md.get("price_change_percentage_7d", 0),
        "price_change_30d_pct": md.get("price_change_percentage_30d", 0),
        "ath_change_pct": md.get("ath_change_percentage", {}).get("usd", 0),
        "genesis_date": data.get("genesis_date", ""),
        "sentiment_up": data.get("sentiment_votes_up_percentage", 0),
        "sentiment_down": data.get("sentiment_votes_down_percentage", 0),
        "watchlist_users": data.get("watchlist_portfolio_users", 0),
        "coingecko_score": data.get("coingecko_score", 0),
    }


# ── ZARQ MCP (free during Early Access, no auth) ────────────

@tool
async def zarq_safety_check(token: str) -> dict:
    """Pre-trade safety check via ZARQ. Returns pass/fail with risk flags. <100ms."""
    return await _zarq_call("crypto_safety_check", {"token": token})


@tool
async def zarq_rating(token: str) -> dict:
    """Get ZARQ Trust Score (A+ to F) with 5-pillar breakdown for a token."""
    return await _zarq_call("crypto_rating", {"token": token})


async def _zarq_call(tool_name: str, arguments: dict) -> dict:
    """Call a ZARQ MCP tool via their Streamable HTTP endpoint."""
    from assecurity.config import settings

    url = settings.zarq_mcp_url
    try:
        return await _zarq_call_inner(url, tool_name, arguments)
    except httpx.HTTPError as e:
        return {"error": f"zarq_http_error: {e}", "source": "zarq"}


async def _zarq_call_inner(url: str, tool_name: str, arguments: dict) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        # Initialize MCP session
        init_resp = await client.post(
            url,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"capabilities": {}}},
            headers={"Content-Type": "application/json"},
        )
        if init_resp.status_code != 200:
            return {"error": f"zarq_init_failed: {init_resp.status_code}", "source": "zarq"}

        # Call the tool
        call_resp = await client.post(
            url,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            },
            headers={"Content-Type": "application/json"},
        )
        if call_resp.status_code != 200:
            return {"error": f"zarq_call_failed: {call_resp.status_code}", "source": "zarq"}

        result = call_resp.json()
        content = result.get("result", {}).get("content", [])
        if content and isinstance(content, list):
            text = content[0].get("text", "")
            try:
                return {"source": "zarq", "tool": tool_name, **json.loads(text)}
            except json.JSONDecodeError:
                return {"source": "zarq", "tool": tool_name, "raw": text}
        return {"source": "zarq", "tool": tool_name, "result": result}


# ── Composite assessment ─────────────────────────────────────

async def assess_token_risk(token_address: str, chain_id: str = "1") -> RiskAssessment:
    """Run all available risk tools and compute composite score."""
    import asyncio

    chain_int = int(chain_id) if chain_id.isdigit() else 1

    results: dict[str, dict] = {}

    async def _safe(name: str, coro):
        try:
            results[name] = await coro
        except Exception as e:
            results[name] = {"error": str(e), "source": name}

    await asyncio.gather(
        _safe("dexscreener", dexscreener_token.ainvoke({"address": token_address})),
        _safe("honeypot", honeypot_check.ainvoke({"address": token_address, "chain_id": chain_int})),
        _safe("zarq_safety", zarq_safety_check.ainvoke({"token": token_address})),
        _safe("zarq_rating", zarq_rating.ainvoke({"token": token_address})),
    )

    return compute_composite_risk(token_address, results)

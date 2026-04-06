"""AgentKit integration — server-side verification middleware + client-side SIWE signing.

Server side: Verify that incoming API requests are from human-backed agents.
Client side: Sign SIWE messages so our agent can access x402-protected services.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from eth_account import Account
from eth_account.messages import encode_defunct

from assecurity.config import settings
from assecurity.db import (
    agentkit_get_usage,
    agentkit_has_nonce,
    agentkit_increment_usage,
    agentkit_record_nonce,
)

log = logging.getLogger(__name__)

AGENTBOOK_ABI = [
    {
        "inputs": [{"name": "agent", "type": "address"}],
        "name": "agentToHuman",
        "outputs": [{"name": "", "type": "bytes32"}],
        "stateMutability": "view",
        "type": "function",
    }
]


# ── Server-side: Verify incoming AgentKit headers ────────────


def parse_agentkit_header(header_value: str) -> dict[str, Any]:
    """Parse the base64-encoded agentkit header into a structured payload."""
    decoded = base64.b64decode(header_value)
    payload = json.loads(decoded)
    return payload


def validate_agentkit_message(
    payload: dict[str, Any],
    resource_uri: str,
    max_age_ms: int = 300_000,
) -> dict[str, Any]:
    """Validate message binding, freshness, and nonce replay."""
    errors: list[str] = []

    # Domain check — SIWE domains include the port (e.g. "localhost:8000")
    parsed_resource = urlparse(resource_uri)
    expected_host = parsed_resource.hostname or ""
    expected_port = parsed_resource.port
    expected_domain = (
        f"{expected_host}:{expected_port}" if expected_port else expected_host
    )
    if payload.get("domain") != expected_domain:
        errors.append(
            f"Domain mismatch: expected {expected_domain}, got {payload.get('domain')}"
        )

    # URI check — compare hostnames (without port) for flexibility
    payload_parsed = urlparse(payload.get("uri", ""))
    if payload_parsed.hostname != expected_host:
        errors.append(
            f"URI host mismatch: {payload_parsed.hostname} != {expected_host}"
        )

    # Freshness
    issued_at = payload.get("issuedAt")
    if issued_at:
        try:
            issued_dt = datetime.fromisoformat(issued_at.replace("Z", "+00:00"))
            now = datetime.now(timezone.utc)
            age_ms = (now - issued_dt).total_seconds() * 1000
            if age_ms < 0:
                errors.append("issuedAt is in the future")
            elif age_ms > max_age_ms:
                errors.append(f"Message too old: {age_ms:.0f}ms > {max_age_ms}ms")
        except (ValueError, TypeError) as e:
            errors.append(f"Invalid issuedAt: {e}")

    # Expiration
    expiration = payload.get("expirationTime")
    if expiration:
        try:
            exp_dt = datetime.fromisoformat(expiration.replace("Z", "+00:00"))
            if datetime.now(timezone.utc) > exp_dt:
                errors.append("Message has expired")
        except (ValueError, TypeError):
            pass

    # Nonce replay
    nonce = payload.get("nonce")
    if nonce and agentkit_has_nonce(nonce):
        errors.append("Nonce already used (replay detected)")

    if errors:
        return {"valid": False, "error": "; ".join(errors)}
    return {"valid": True}


def verify_agentkit_signature(payload: dict[str, Any]) -> dict[str, Any]:
    """Verify the SIWE signature and return the recovered address."""
    signature = payload.get("signature")
    if not signature:
        return {"valid": False, "error": "No signature in payload"}

    # Reconstruct the SIWE message for verification
    siwe_parts = [
        f"{payload.get('domain', '')} wants you to sign in with your Ethereum account:",
        payload.get("address", ""),
        "",
        payload.get("statement", ""),
        "",
        f"URI: {payload.get('uri', '')}",
        f"Version: {payload.get('version', '1')}",
        f"Chain ID: {payload.get('chainId', '1')}",
        f"Nonce: {payload.get('nonce', '')}",
        f"Issued At: {payload.get('issuedAt', '')}",
    ]
    if payload.get("expirationTime"):
        siwe_parts.append(f"Expiration Time: {payload['expirationTime']}")
    if payload.get("notBefore"):
        siwe_parts.append(f"Not Before: {payload['notBefore']}")

    message = "\n".join(siwe_parts)

    try:
        msg_hash = encode_defunct(text=message)
        recovered = Account.recover_message(msg_hash, signature=signature)
        expected = payload.get("address", "").lower()
        if recovered.lower() == expected:
            return {"valid": True, "address": recovered}
        return {
            "valid": False,
            "error": f"Address mismatch: recovered {recovered}, expected {expected}",
        }
    except Exception as e:
        return {"valid": False, "error": f"Signature verification failed: {e}"}


async def lookup_human_in_agentbook(address: str) -> str | None:
    """Look up a wallet address in the AgentBook contract on World Chain."""
    try:
        from web3 import Web3

        w3 = Web3(Web3.HTTPProvider(settings.world_chain_rpc_url))
        contract = w3.eth.contract(
            address=Web3.to_checksum_address(settings.agentbook_contract),
            abi=AGENTBOOK_ABI,
        )
        human_id = contract.functions.agentToHuman(
            Web3.to_checksum_address(address)
        ).call()

        # Zero bytes32 means not registered
        if human_id == b"\x00" * 32:
            return None
        return "0x" + human_id.hex()
    except Exception as e:
        log.warning("AgentBook lookup failed: %s", e)
        return None


async def verify_agentkit_request(
    header_value: str,
    resource_uri: str,
    endpoint: str,
    free_trial_uses: int = 3,
) -> dict[str, Any]:
    """Full verification pipeline for an incoming AgentKit-protected request."""
    # 1. Parse
    try:
        payload = parse_agentkit_header(header_value)
    except Exception as e:
        return {"allowed": False, "error": f"Invalid agentkit header: {e}"}

    # 2. Validate message
    validation = validate_agentkit_message(payload, resource_uri)
    if not validation["valid"]:
        return {"allowed": False, "error": validation["error"]}

    # 3. Verify signature
    verification = verify_agentkit_signature(payload)
    if not verification["valid"]:
        return {"allowed": False, "error": verification["error"]}

    address = verification["address"]

    # 4. Lookup in AgentBook
    human_id = await lookup_human_in_agentbook(address)
    if not human_id:
        return {"allowed": False, "error": "Agent not registered in AgentBook"}

    # 5. Record nonce
    nonce = payload.get("nonce")
    if nonce:
        agentkit_record_nonce(nonce)

    # 6. Check free-trial usage
    usage = agentkit_get_usage(endpoint, human_id)
    if usage >= free_trial_uses:
        return {
            "allowed": False,
            "error": f"Free trial exhausted ({usage}/{free_trial_uses} uses)",
            "human_id": human_id,
        }

    agentkit_increment_usage(endpoint, human_id)

    return {
        "allowed": True,
        "human_id": human_id,
        "address": address,
        "usage": usage + 1,
        "remaining": free_trial_uses - usage - 1,
    }


# ── Client-side: Sign requests for x402 services ────────────


def sign_agentkit_message(
    domain: str,
    uri: str,
    statement: str = "Verify your agent is backed by a real human",
    chain_id: int = 480,
) -> dict[str, str]:
    """Sign a SIWE message with our agent wallet for accessing x402 services."""
    private_key = settings.agent_wallet_private_key.get_secret_value()
    if not private_key:
        raise ValueError("AGENT_WALLET_PRIVATE_KEY not set")

    account = Account.from_key(private_key)
    nonce = str(int(time.time() * 1000))
    issued_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    message_parts = [
        f"{domain} wants you to sign in with your Ethereum account:",
        account.address,
        "",
        statement,
        "",
        f"URI: {uri}",
        f"Version: 1",
        f"Chain ID: {chain_id}",
        f"Nonce: {nonce}",
        f"Issued At: {issued_at}",
    ]
    message = "\n".join(message_parts)

    msg_hash = encode_defunct(text=message)
    signed = account.sign_message(msg_hash)

    payload = {
        "domain": domain,
        "address": account.address,
        "statement": statement,
        "uri": uri,
        "version": "1",
        "chainId": str(chain_id),
        "nonce": nonce,
        "issuedAt": issued_at,
        "signature": signed.signature.hex(),
    }

    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    return {"agentkit": encoded, "address": account.address}

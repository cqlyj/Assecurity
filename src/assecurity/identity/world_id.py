"""World ID 4.0 integration — session proofs, RP context signing, REST verification.

RP signature generation follows the spec at:
https://docs.world.org/world-id/idkit/signatures

This code uses Keccak-256 + EIP-191 personal sign (secp256k1 ECDSA), NOT HMAC.
"""

from __future__ import annotations

import os
import struct
import time

import httpx
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3

from assecurity.config import settings


def _hash_to_field(data: bytes) -> bytes:
    """Keccak-256 hash shifted right 8 bits — always starts with 0x00."""
    h = Web3.keccak(data)
    n = int.from_bytes(h, "big") >> 8
    return n.to_bytes(32, "big")


def _compute_rp_message(
    nonce_bytes: bytes,
    created_at: int,
    expires_at: int,
    action: str | None = None,
) -> bytes:
    """Build the binary RP signature message per the World ID spec."""
    has_action = action is not None
    size = 81 if has_action else 49
    msg = bytearray(size)
    msg[0] = 0x01  # version byte
    msg[1:33] = nonce_bytes
    msg[33:41] = struct.pack(">Q", created_at)
    msg[41:49] = struct.pack(">Q", expires_at)
    if has_action:
        msg[49:81] = _hash_to_field(action.encode("utf-8"))
    return bytes(msg)


def generate_rp_context(action: str = "guard-session", ttl: int = 300) -> dict:
    """Generate RP signature for IDKit 4.x."""
    signing_key = settings.world_rp_signing_key.get_secret_value()
    if not signing_key:
        return {"error": "WORLD_RP_SIGNING_KEY not configured"}

    # 1. Generate nonce (hash_to_field of random bytes)
    random_bytes = os.urandom(32)
    nonce_bytes = _hash_to_field(random_bytes)

    # 2. Timestamps
    created_at = int(time.time())
    expires_at = created_at + ttl

    # 3. Build binary message
    msg = _compute_rp_message(nonce_bytes, created_at, expires_at, action)

    # 4. EIP-191 personal sign with secp256k1
    signable = encode_defunct(primitive=msg)
    key = signing_key if signing_key.startswith("0x") else f"0x{signing_key}"
    signed = Account.sign_message(signable, private_key=key)

    # 5. Signature: r(32) || s(32) || v(1) — 65 bytes total
    sig_hex = "0x" + signed.signature.hex()

    return {
        "rp_id": settings.world_rp_id,
        "nonce": "0x" + nonce_bytes.hex(),
        "created_at": created_at,
        "expires_at": expires_at,
        "signature": sig_hex,
    }


def _extract_idkit_result(proof_payload: dict) -> dict:
    """Try to locate the inner IDKitResult payload inside SDK wrappers."""
    if not isinstance(proof_payload, dict):
        return proof_payload

    # Already looks like an IDKitResult
    if (
        proof_payload.get("protocol_version")
        and proof_payload.get("responses") is not None
    ):
        return proof_payload

    # Common wrapper keys used by different SDK surfaces
    for key in (
        "idkitResponse",
        "idkit_response",
        "result",
        "response",
        "data",
        "proof",
    ):
        inner = proof_payload.get(key)
        if (
            isinstance(inner, dict)
            and inner.get("protocol_version")
            and inner.get("responses") is not None
        ):
            return inner

    # Wrapper like { success: true, ... } with nested data
    if proof_payload.get("success") is True:
        for v in proof_payload.values():
            if (
                isinstance(v, dict)
                and v.get("protocol_version")
                and v.get("responses") is not None
            ):
                return v

    return proof_payload


async def verify_proof(proof_payload: dict) -> dict:
    """Verify a World ID 4.0 proof via the Developer Portal."""
    rp_id = settings.world_rp_id
    url = f"https://developer.world.org/api/v4/verify/{rp_id}"

    idkit_result = _extract_idkit_result(proof_payload)

    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
        resp = await client.post(
            url,
            json=idkit_result,
            headers={"Content-Type": "application/json"},
        )

    if resp.status_code == 200:
        data = resp.json()
        session_id = data.get("session_id") or idkit_result.get("session_id")
        responses = idkit_result.get("responses", [])
        nullifier = responses[0].get("nullifier") if responses else None

        return {
            "verified": True,
            "identity_trust": "VERIFIED_HUMAN",
            "world_session_id": session_id,
            "nullifier": nullifier,
            "protocol_version": idkit_result.get("protocol_version", "4.0"),
        }

    return {
        "verified": False,
        "identity_trust": "ANONYMOUS",
        "error": f"Verification failed: HTTP {resp.status_code}",
        "detail": resp.text[:1000],
    }

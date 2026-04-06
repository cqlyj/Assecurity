"""World ID 4.0 integration — session proofs, RP context signing, REST verification."""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid

import httpx

from assecurity.config import settings


def generate_rp_context(action: str = "guard-session") -> dict:
    """Generate RP signature for IDKit 4.x.

    The frontend needs this to create a session or prove an existing one.
    The signing key must never be exposed to the client.
    """
    signing_key = settings.world_rp_signing_key
    nonce = str(uuid.uuid4())
    created_at = int(time.time())
    expires_at = created_at + 300  # 5 min validity

    # Construct the message to sign: action + nonce + created_at + expires_at
    message = f"{action}:{nonce}:{created_at}:{expires_at}"
    sig = hmac.new(signing_key.encode(), message.encode(), hashlib.sha256).hexdigest()

    return {
        "rp_id": settings.world_rp_id,
        "nonce": nonce,
        "created_at": created_at,
        "expires_at": expires_at,
        "signature": sig,
    }


async def verify_proof(proof_payload: dict) -> dict:
    """Verify a World ID 4.0 proof via the Developer Portal.

    Forward the IDKit result payload as-is to POST /api/v4/verify/{rp_id}.
    Returns the verification result including session_id for session proofs.
    """
    rp_id = settings.world_rp_id
    url = f"https://developer.world.org/api/v4/verify/{rp_id}"

    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
        resp = await client.post(
            url,
            json=proof_payload,
            headers={"Content-Type": "application/json"},
        )

    if resp.status_code == 200:
        data = resp.json()
        # Extract session_id (stable human identifier in v4)
        session_id = data.get("session_id") or proof_payload.get("session_id")
        # Nullifier (one-time in v4, used for replay protection)
        responses = proof_payload.get("responses", [])
        nullifier = responses[0].get("nullifier") if responses else None

        return {
            "verified": True,
            "identity_trust": "VERIFIED_HUMAN",
            "world_session_id": session_id,
            "nullifier": nullifier,
            "protocol_version": proof_payload.get("protocol_version", "4.0"),
        }

    return {
        "verified": False,
        "identity_trust": "ANONYMOUS",
        "error": f"Verification failed: HTTP {resp.status_code}",
        "detail": resp.text[:500],
    }

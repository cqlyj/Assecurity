from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from assecurity.config import settings
from assecurity.db import init_db, load_session, save_session
from assecurity.middleware import AgentKitMiddleware

STATIC_DIR = Path(__file__).parent / "static"
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

app = FastAPI(
    title="Assecurity", description="Cognitive safety agent for financial actions"
)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)
app.add_middleware(AgentKitMiddleware)

init_db()


def _preload_voice_models():
    """Load heavy ML models in a background thread at startup."""
    import threading

    def _load():
        import logging

        log = logging.getLogger("assecurity.preload")
        try:
            log.info("Preloading faster-whisper model...")
            from assecurity.voice.transcribe import _get_model

            _get_model()
            log.info("faster-whisper ready.")
        except Exception as e:
            log.warning("Whisper preload failed: %s", e)
        try:
            log.info("Preloading SpeechBrain emotion model...")
            from assecurity.voice.emotion import _get_classifier

            _get_classifier()
            log.info("SpeechBrain emotion ready.")
        except Exception as e:
            log.warning("Emotion model preload failed: %s", e)

    threading.Thread(target=_load, daemon=True).start()


_preload_voice_models()


# ── Request / Response models ────────────────────────────────


class GuardStartRequest(BaseModel):
    token_address: str
    chain_id: str = "1"
    action_type: str = "swap"
    amount: float = 0.0
    user_wallet: str = ""


class IdentityProofRequest(BaseModel):
    proof_payload: dict[str, Any]


class ConfirmRequest(BaseModel):
    confirmed: bool = True


class SimulateVerifyRequest(BaseModel):
    """For local testing — simulates World ID 4.0 session proof verification."""

    world_session_id: str = ""


# ── Endpoints ────────────────────────────────────────────────


@app.get("/health")
async def health() -> dict:
    import httpx

    ollama_ok = False
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{settings.ollama_base_url}/api/tags")
            ollama_ok = r.status_code == 200
    except Exception:
        pass
    return {"status": "ok", "ollama": ollama_ok, "model": settings.ollama_model}


@app.post("/guard/start")
async def guard_start(req: GuardStartRequest) -> dict:
    from assecurity.agent.graph import run_guard_session

    session_id = str(uuid.uuid4())
    state = await run_guard_session(
        session_id=session_id,
        token_address=req.token_address,
        chain_id=req.chain_id,
        action_type=req.action_type,
        amount=req.amount,
        user_wallet=req.user_wallet,
    )
    save_session(session_id, state)
    return {"session_id": session_id, **state}


@app.post("/guard/{session_id}/audio")
async def guard_audio(session_id: str, audio: UploadFile = File(...)) -> dict:
    from assecurity.agent.graph import resume_with_audio

    session = load_session(session_id)
    if session is None:
        raise HTTPException(404, "session not found")

    wav_path = UPLOAD_DIR / f"{session_id}.wav"
    contents = await audio.read()
    wav_path.write_bytes(contents)

    state = await resume_with_audio(session, str(wav_path))
    save_session(session_id, state)
    return {"session_id": session_id, **state}


@app.post("/guard/{session_id}/identity")
async def guard_identity(session_id: str, req: IdentityProofRequest) -> dict:
    from assecurity.agent.graph import resume_with_identity

    session = load_session(session_id)
    if session is None:
        raise HTTPException(404, "session not found")

    state = await resume_with_identity(session, req.proof_payload)
    save_session(session_id, state)
    return {"session_id": session_id, **state}


@app.get("/guard/{session_id}")
async def guard_status(session_id: str) -> dict:
    session = load_session(session_id)
    if session is None:
        raise HTTPException(404, "session not found")
    return {"session_id": session_id, **session}


@app.post("/guard/{session_id}/confirm")
async def guard_confirm(session_id: str, req: ConfirmRequest) -> dict:
    from assecurity.agent.graph import resume_with_confirmation

    session = load_session(session_id)
    if session is None:
        raise HTTPException(404, "session not found")

    state = await resume_with_confirmation(session, req.confirmed)
    save_session(session_id, state)
    return {"session_id": session_id, **state}


@app.post("/identity/rp-context")
async def rp_context() -> dict:
    from assecurity.identity.world_id import generate_rp_context

    return generate_rp_context()


@app.post("/identity/verify")
async def verify_identity(req: IdentityProofRequest) -> dict:
    from assecurity.identity.world_id import verify_proof

    return await verify_proof(req.proof_payload)


@app.post("/guard/{session_id}/verify-simulate")
async def guard_verify_simulate(session_id: str, req: SimulateVerifyRequest) -> dict:
    """Simulate World ID 4.0 session proof — ONLY available when real credentials are not configured.

    When WORLD_RP_ID is set to a real value, this endpoint is disabled.
    This exists so you can test the full flow locally without the World App,
    but it is NOT a bypass — production deployments must configure real credentials.
    """
    if _has_real_world_id_credentials():
        raise HTTPException(
            403,
            "Simulation disabled — real World ID credentials are configured. "
            "Use the real verification flow via IDKit 4.x.",
        )

    from assecurity.identity.reputation import load_human_profile

    session = load_session(session_id)
    if session is None:
        raise HTTPException(404, "session not found")

    world_sid = req.world_session_id or f"sim_{uuid.uuid4().hex[:16]}"
    profile = load_human_profile(world_sid)

    session["identity_trust"] = "VERIFIED_HUMAN"
    session["world_session_id"] = world_sid
    session["reputation_score"] = profile.reputation_score
    session["risk_budget_remaining"] = profile.risk_budget_remaining

    from assecurity.db import append_audit

    append_audit(
        session_id,
        "world_id_simulated",
        {
            "world_session_id": world_sid,
            "reputation_score": profile.reputation_score,
            "risk_budget_remaining": profile.risk_budget_remaining,
            "protocol_version": "4.0",
            "simulated": True,
            "warning": "DEV MODE — not a real World ID proof",
        },
    )

    save_session(session_id, session)
    return {"session_id": session_id, "simulated": True, **session}


@app.get("/identity/mode")
async def identity_mode() -> dict:
    """Tell the frontend whether real World ID is configured or we're in dev mode."""
    real = _has_real_world_id_credentials()
    return {
        "mode": "production" if real else "dev",
        "simulate_available": not real,
        "rp_id": settings.world_rp_id if real else None,
        "app_id": settings.world_app_id if real else None,
    }


def _has_real_world_id_credentials() -> bool:
    rp_id = settings.world_rp_id
    signing_key = settings.world_rp_signing_key.get_secret_value()
    return bool(rp_id) and not rp_id.startswith("rp_staging") and bool(signing_key)


# ── AgentKit test endpoints (dev only) ────────────────────────


@app.post("/agentkit/test-sign")
async def agentkit_test_sign() -> dict:
    """Sign a SIWE message with the agent wallet — proves round-trip AgentKit signing."""
    from assecurity.identity.agentkit import sign_agentkit_message

    try:
        result = sign_agentkit_message(
            domain="localhost:8000",
            uri="http://localhost:8000/guard/start",
            chain_id=settings.chain_id,
        )
        return {"ok": True, **result}
    except ValueError as e:
        raise HTTPException(400, str(e))


class AgentKitVerifyRequest(BaseModel):
    agentkit: str


@app.post("/agentkit/test-verify")
async def agentkit_test_verify(req: AgentKitVerifyRequest) -> dict:
    """Verify an AgentKit-signed payload — proves signing round-trip works.

    Runs parse + validate + signature check (skips AgentBook lookup,
    which requires the agent to be registered on-chain).
    """
    from assecurity.identity.agentkit import (
        parse_agentkit_header,
        validate_agentkit_message,
        verify_agentkit_signature,
    )

    try:
        payload = parse_agentkit_header(req.agentkit)
    except Exception as e:
        raise HTTPException(400, f"Invalid agentkit payload: {e}")

    validation = validate_agentkit_message(payload, "http://localhost:8000/guard/start")
    if not validation["valid"]:
        return {"valid": False, "step": "validate", "error": validation["error"]}

    sig_check = verify_agentkit_signature(payload)
    if not sig_check["valid"]:
        return {"valid": False, "step": "signature", "error": sig_check["error"]}

    return {
        "valid": True,
        "address": sig_check["address"],
        "domain": payload.get("domain"),
        "nonce": payload.get("nonce"),
        "note": "AgentBook lookup skipped (local test — agent not registered on-chain)",
    }


# ── Transaction test endpoint (dev / Anvil only) ─────────────


class TxTestRequest(BaseModel):
    token_address: str
    to: str
    amount_wei: int


@app.post("/tx/test-sign")
async def tx_test_sign(req: TxTestRequest) -> dict:
    """Build and sign an ERC-20 transfer. Does NOT broadcast."""
    from assecurity.execution.builder import build_and_sign_transfer

    try:
        result = build_and_sign_transfer(
            to=req.to,
            amount_wei=req.amount_wei,
            token_address=req.token_address,
        )
        return {"ok": True, **result}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"Transaction build failed: {e}")


@app.post("/tx/test-broadcast")
async def tx_test_broadcast(req: TxTestRequest) -> dict:
    """Build, sign, AND broadcast to the connected chain (Anvil only)."""
    from assecurity.execution.builder import (
        broadcast_transaction,
        build_and_sign_transfer,
    )

    try:
        signed = build_and_sign_transfer(
            to=req.to,
            amount_wei=req.amount_wei,
            token_address=req.token_address,
        )
        receipt = broadcast_transaction(signed["signed_tx_hex"])
        return {"ok": True, "signed": signed, "receipt": receipt}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"Transaction failed: {e}")


# ── Static files & entry point ───────────────────────────────


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


def main() -> None:
    import uvicorn

    uvicorn.run("assecurity.server:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()

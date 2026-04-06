"""LangGraph node functions — each node processes one step of the guard flow."""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama

from assecurity.agent.prompts import (
    ANSWER_EVALUATION_SYSTEM,
    ANSWER_EVALUATION_USER,
    QUESTION_GENERATION_SYSTEM,
    QUESTION_GENERATION_USER,
)
from assecurity.agent.state import GuardState
from assecurity.config import settings
from assecurity.db import append_audit

log = logging.getLogger(__name__)


def _get_llm() -> ChatOllama:
    return ChatOllama(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        temperature=0.3,
        num_predict=1024,
        reasoning=False,
    )


def _parse_json_from_llm(text: str) -> Any:
    """Extract JSON from LLM response, handling markdown fences."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()
    # Try to find JSON array or object
    for start_char, end_char in [("[", "]"), ("{", "}")]:
        s = text.find(start_char)
        e = text.rfind(end_char)
        if s != -1 and e != -1 and e > s:
            try:
                return json.loads(text[s : e + 1])
            except json.JSONDecodeError:
                continue
    return json.loads(text)


# ── Node: Risk Assessment ────────────────────────────────────


async def risk_assessment_node(state: GuardState) -> dict:
    from assecurity.tools.risk import assess_token_risk

    assessment = await assess_token_risk(
        token_address=state["token_address"],
        chain_id=state.get("chain_id", "1"),
    )

    append_audit(
        state["session_id"],
        "risk_assessed",
        {
            "risk_level": assessment.risk_level.value,
            "risk_score": assessment.risk_score,
            "factors_count": len(assessment.factors),
        },
    )

    return {
        "risk_level": assessment.risk_level.value,
        "risk_score": assessment.risk_score,
        "risk_factors": [f.model_dump() for f in assessment.factors],
    }


# ── Node: Question Generation ────────────────────────────────


async def question_generation_node(state: GuardState) -> dict:
    llm = _get_llm()

    factors_text = (
        "\n".join(
            f"- [{f['category']}] {f['detail']} (severity: {f['severity']:.1f})"
            for f in state.get("risk_factors", [])
        )
        or "No specific factors identified."
    )

    user_msg = QUESTION_GENERATION_USER.format(
        risk_level=state.get("risk_level", "HIGH"),
        token_name=(
            state.get("risk_factors", [{}])[0].get("detail", "Unknown")
            if state.get("risk_factors")
            else "Unknown"
        ),
        token_symbol="",
        token_address=state.get("token_address", ""),
        action_type=state.get("action_type", "swap"),
        amount=state.get("amount", 0),
        chain_id=state.get("chain_id", "1"),
        risk_factors=factors_text,
    )

    response = await llm.ainvoke(
        [
            SystemMessage(content=QUESTION_GENERATION_SYSTEM),
            HumanMessage(content=user_msg),
        ]
    )

    try:
        questions = _parse_json_from_llm(response.content)
    except (json.JSONDecodeError, ValueError) as e:
        log.warning("Failed to parse questions from LLM: %s", e)
        questions = [
            {
                "id": 1,
                "category": "risk_aware",
                "text": "What are the specific risks you see with this token?",
            },
            {
                "id": 2,
                "category": "strategic",
                "text": "What is your exit strategy if the price drops significantly?",
            },
            {
                "id": 3,
                "category": "personal",
                "text": "What is the maximum amount you are prepared to lose entirely?",
            },
        ]

    append_audit(state["session_id"], "questions_generated", {"count": len(questions)})

    return {"questions": questions}


# ── Node: Voice Processing ───────────────────────────────────


async def voice_processing_node(state: GuardState) -> dict:
    from assecurity.tools.voice import get_voice_profile

    audio_path = state.get("audio_path", "")
    if not audio_path:
        return {"transcript": "", "voice_profile": {}}

    profile = get_voice_profile(audio_path)

    append_audit(
        state["session_id"],
        "voice_processed",
        {
            "duration": profile.duration_seconds,
            "emotion": profile.emotion_label,
            "filler_count": profile.filler_count,
        },
    )

    return {
        "transcript": profile.transcript,
        "voice_profile": profile.model_dump(),
    }


# ── Node: Answer Evaluation ─────────────────────────────────


async def answer_evaluation_node(state: GuardState) -> dict:
    llm = _get_llm()
    vp = state.get("voice_profile", {})

    questions_text = "\n".join(
        f"Q{q.get('id', i+1)} [{q.get('category', '')}]: {q.get('text', '')}"
        for i, q in enumerate(state.get("questions", []))
    )

    user_msg = ANSWER_EVALUATION_USER.format(
        questions=questions_text,
        transcript=state.get("transcript", "(no transcript)"),
        emotion_label=vp.get("emotion_label", "unknown"),
        emotion_probs=vp.get("emotion_probs", {}),
        pause_count=vp.get("pause_count", 0),
        pause_ratio=vp.get("pause_ratio", 0),
        speech_rate=vp.get("speech_rate", 0),
        rate_variability=vp.get("rate_variability", 0),
        pitch_mean=vp.get("pitch_mean", 0),
        pitch_std=vp.get("pitch_std", 0),
        filler_count=vp.get("filler_count", 0),
        duration_seconds=vp.get("duration_seconds", 0),
    )

    response = await llm.ainvoke(
        [
            SystemMessage(content=ANSWER_EVALUATION_SYSTEM),
            HumanMessage(content=user_msg),
        ]
    )

    try:
        evaluation = _parse_json_from_llm(response.content)
    except (json.JSONDecodeError, ValueError) as e:
        log.warning("Failed to parse evaluation from LLM: %s", e)
        evaluation = {
            "conceptual_clarity": 10,
            "risk_awareness": 10,
            "specificity": 10,
            "consistency": 10,
            "vocal_confidence": 10,
            "total_score": 50,
            "feedback": "Could not fully evaluate the response.",
            "bot_suspicion": 0.0,
        }

    total = evaluation.get(
        "total_score",
        sum(
            evaluation.get(d, 0)
            for d in [
                "conceptual_clarity",
                "risk_awareness",
                "specificity",
                "consistency",
                "vocal_confidence",
            ]
        ),
    )

    dimension_scores = {
        "conceptual_clarity": evaluation.get("conceptual_clarity", 0),
        "risk_awareness": evaluation.get("risk_awareness", 0),
        "specificity": evaluation.get("specificity", 0),
        "consistency": evaluation.get("consistency", 0),
        "vocal_confidence": evaluation.get("vocal_confidence", 0),
    }

    append_audit(
        state["session_id"],
        "answer_evaluated",
        {
            "understanding_score": total,
            "dimension_scores": dimension_scores,
            "bot_suspicion": evaluation.get("bot_suspicion", 0),
        },
    )

    return {
        "understanding_score": float(total),
        "dimension_scores": dimension_scores,
        "warnings": state.get("warnings", []),
    }


# ── Node: Decision ───────────────────────────────────────────


async def decision_node(state: GuardState) -> dict:
    from assecurity.decision.engine import compute_decision

    permission = compute_decision(
        risk_level=state.get("risk_level", "HIGH"),
        understanding_score=state.get("understanding_score", 0.0),
        identity_trust=state.get("identity_trust", "ANONYMOUS"),
        reputation_score=state.get("reputation_score", 50.0),
        risk_budget_remaining=state.get("risk_budget_remaining", 500.0),
        amount=state.get("amount", 0.0),
    )

    append_audit(
        state["session_id"],
        "decision_made",
        {
            "action": permission.action.value,
            "max_amount": permission.limits.max_amount,
            "warnings": permission.warnings,
        },
    )

    return {
        "decision": permission.action.value,
        "limits": permission.limits.model_dump(),
        "warnings": permission.warnings + state.get("warnings", []),
    }


# ── Node: Execution ──────────────────────────────────────────


async def execution_node(state: GuardState) -> dict:
    amount = state.get("amount", 0)
    limits = state.get("limits", {})
    max_amount = limits.get("max_amount")

    effective_amount = min(amount, max_amount) if max_amount is not None else amount

    # Update reputation if verified human
    world_session_id = state.get("world_session_id")
    if world_session_id:
        from assecurity.db import update_reputation, get_reputation

        rep = get_reputation(world_session_id)
        score_delta = 1.0 if state.get("understanding_score", 0) > 60 else -0.5
        new_score = max(0, min(100, rep["score"] + score_delta))
        new_budget_used = rep["risk_budget_used_today"] + effective_amount

        update_reputation(
            world_session_id,
            score=new_score,
            budget_used=new_budget_used,
            understanding_entry={
                "session_id": state["session_id"],
                "score": state.get("understanding_score", 0),
                "risk_level": state.get("risk_level", ""),
                "amount": effective_amount,
            },
        )

    # Build + sign a real transaction when wallet is configured
    signed_tx = None
    try:
        from assecurity.config import settings as _cfg

        if _cfg.agent_wallet_private_key.get_secret_value():
            from assecurity.execution.builder import build_and_sign_transfer

            token_address = state.get("token_address", "")
            user_wallet = state.get("user_wallet", "")
            if token_address and user_wallet:
                amount_wei = int(effective_amount * 10**18)
                signed_tx = build_and_sign_transfer(
                    to=user_wallet,
                    amount_wei=amount_wei,
                    token_address=token_address,
                )
                log.info("Signed tx %s (not broadcast)", signed_tx.get("tx_hash"))
    except Exception as e:
        log.warning("Transaction build/sign failed (non-fatal): %s", e)

    audit_payload: dict[str, Any] = {
        "effective_amount": effective_amount,
        "original_amount": amount,
        "capped": effective_amount < amount,
    }
    if signed_tx:
        audit_payload["signed_tx_hash"] = signed_tx.get("tx_hash")

    append_audit(state["session_id"], "execution_approved", audit_payload)

    result: dict[str, Any] = {
        "decision": "APPROVE",
        "limits": {**limits, "effective_amount": effective_amount},
    }
    if signed_tx:
        result["signed_tx"] = signed_tx

    return result

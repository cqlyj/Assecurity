"""Per-human reputation and risk budget management, keyed by World ID 4.0 session_id."""

from __future__ import annotations

from assecurity.db import get_reputation, update_reputation
from assecurity.identity.types import HumanProfile

DAILY_RISK_BUDGET = 500.0
DEFAULT_REPUTATION = 50.0


def load_human_profile(world_session_id: str | None) -> HumanProfile:
    """Load or create a human profile by World ID session_id."""
    if not world_session_id:
        return HumanProfile()

    rep = get_reputation(world_session_id)
    remaining = max(0, DAILY_RISK_BUDGET - rep["risk_budget_used_today"])

    return HumanProfile(
        identity_trust="VERIFIED_HUMAN",
        world_session_id=world_session_id,
        reputation_score=rep["score"],
        risk_budget_remaining=remaining,
        understanding_history=rep["understanding_history"],
    )


def update_after_session(
    world_session_id: str,
    understanding_score: float,
    risk_level: str,
    amount_used: float,
    session_id: str,
) -> HumanProfile:
    """Update reputation after a guard session completes."""
    rep = get_reputation(world_session_id)

    # Reputation adjustment
    if understanding_score >= 70:
        delta = 2.0
    elif understanding_score >= 40:
        delta = 0.5
    else:
        delta = -1.0

    # Bonus/penalty for risk level
    if risk_level == "HIGH" and understanding_score >= 70:
        delta += 1.0
    elif risk_level == "HIGH" and understanding_score < 40:
        delta -= 2.0

    new_score = max(0.0, min(100.0, rep["score"] + delta))
    new_budget_used = rep["risk_budget_used_today"] + amount_used

    update_reputation(
        world_session_id,
        score=new_score,
        budget_used=new_budget_used,
        understanding_entry={
            "session_id": session_id,
            "understanding_score": understanding_score,
            "risk_level": risk_level,
            "amount": amount_used,
        },
    )

    remaining = max(0, DAILY_RISK_BUDGET - new_budget_used)

    return HumanProfile(
        identity_trust="VERIFIED_HUMAN",
        world_session_id=world_session_id,
        reputation_score=new_score,
        risk_budget_remaining=remaining,
    )

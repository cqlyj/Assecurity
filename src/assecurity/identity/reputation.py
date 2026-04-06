"""Per-human reputation and risk budget management, keyed by World ID 4.0 session_id."""

from __future__ import annotations

from assecurity.db import get_reputation
from assecurity.identity.types import HumanProfile

DAILY_RISK_BUDGET = 500.0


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

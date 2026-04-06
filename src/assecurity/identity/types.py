from __future__ import annotations

from enum import Enum
from pydantic import BaseModel


class IdentityTrust(str, Enum):
    ANONYMOUS = "ANONYMOUS"
    VERIFIED_HUMAN = "VERIFIED_HUMAN"


class HumanProfile(BaseModel):
    identity_trust: IdentityTrust = IdentityTrust.ANONYMOUS
    world_session_id: str | None = None
    reputation_score: float = 50.0
    risk_budget_remaining: float = 500.0
    understanding_history: list[dict] = []

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel


class DecisionAction(str, Enum):
    APPROVE = "APPROVE"
    BLOCK = "BLOCK"
    REQUIRE_IDENTITY = "REQUIRE_IDENTITY"


class TransactionLimits(BaseModel):
    max_amount: float | None = None  # None means no limit
    cooldown_seconds: int = 0
    requires_confirmation: bool = False


class ActionPermission(BaseModel):
    action: DecisionAction
    limits: TransactionLimits = TransactionLimits()
    warnings: list[str] = []
    feedback: str = ""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class RiskFactor(BaseModel):
    source: str
    category: str
    detail: str
    severity: float  # 0-1


class RiskAssessment(BaseModel):
    risk_level: RiskLevel
    risk_score: float  # 0-100
    factors: list[RiskFactor]
    token_name: str = ""
    token_symbol: str = ""
    raw_data: dict = {}

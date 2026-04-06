from __future__ import annotations

from typing import Any, TypedDict

from langchain_core.messages import BaseMessage


class GuardState(TypedDict, total=False):
    session_id: str
    token_address: str
    chain_id: str
    action_type: str
    amount: float
    user_wallet: str

    # Risk
    risk_level: str
    risk_score: float
    risk_factors: list[dict[str, Any]]

    # Proof of Understanding
    questions: list[dict[str, Any]]
    audio_path: str
    transcript: str
    voice_profile: dict[str, Any]
    understanding_score: float
    dimension_scores: dict[str, float]

    # Identity (World ID 4.0)
    identity_trust: str
    world_session_id: str | None
    risk_budget_remaining: float
    reputation_score: float

    # Decision
    decision: str
    limits: dict[str, Any]
    warnings: list[str]

    # Audit
    audit_log: list[dict[str, Any]]
    messages: list[BaseMessage]

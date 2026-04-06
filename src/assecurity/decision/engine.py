"""Decision engine — computes ActionPermission from risk, understanding, identity, and reputation."""

from __future__ import annotations

from assecurity.decision.limits import compute_limits
from assecurity.decision.types import (
    ActionPermission,
    DecisionAction,
    TransactionLimits,
)


def compute_decision(
    risk_level: str,
    understanding_score: float,
    identity_trust: str,
    reputation_score: float = 50.0,
    risk_budget_remaining: float = 500.0,
    amount: float = 0.0,
) -> ActionPermission:
    """Core decision function: ActionPermission = f(Risk, Understanding, Identity, Reputation, Budget)."""

    warnings: list[str] = []
    is_verified = identity_trust == "VERIFIED_HUMAN"
    reputation_factor = reputation_score / 100.0  # 0-1

    # ── LOW risk ─────────────────────────────────────────────
    if risk_level == "LOW":
        return ActionPermission(
            action=DecisionAction.APPROVE,
            limits=TransactionLimits(),
            warnings=[],
            feedback="Low risk action — approved automatically.",
        )

    # ── MEDIUM risk ──────────────────────────────────────────
    if risk_level == "MEDIUM":
        if not is_verified:
            return ActionPermission(
                action=DecisionAction.REQUIRE_IDENTITY,
                limits=TransactionLimits(max_amount=0),
                warnings=[
                    "World ID 4.0 verification required for medium-risk actions.",
                    "This binds your risk budget and reputation to your human identity via session_id.",
                ],
                feedback="Verify with World ID 4.0 to proceed (session proof required).",
            )

        if understanding_score < 20:
            return ActionPermission(
                action=DecisionAction.BLOCK,
                limits=TransactionLimits(max_amount=0),
                warnings=[
                    "Your answer did not demonstrate understanding of this action's risks.",
                    "Please answer the questions clearly and specifically before proceeding.",
                ],
                feedback="Blocked — insufficient understanding for medium-risk action.",
            )

        if understanding_score < 50:
            limits = compute_limits(
                base_cap=200.0,
                reputation_factor=reputation_factor,
                is_verified=True,
            )
            limits.requires_confirmation = True
            warnings.append(
                "Moderate risk with limited understanding — strict limits applied."
            )
            if limits.max_amount is not None and amount > limits.max_amount:
                warnings.append(f"Amount capped to ${limits.max_amount:.0f}.")

            return ActionPermission(
                action=DecisionAction.APPROVE,
                limits=limits,
                warnings=warnings,
                feedback="Medium risk — approved with strict limits due to limited understanding.",
            )

        limits = compute_limits(
            base_cap=1000.0,
            reputation_factor=reputation_factor,
            is_verified=True,
        )
        warnings.append("This action carries moderate risk. Proceed with caution.")
        if limits.max_amount is not None and amount > limits.max_amount:
            warnings.append(
                f"Amount capped to ${limits.max_amount:.0f} based on your risk profile."
            )

        return ActionPermission(
            action=DecisionAction.APPROVE,
            limits=limits,
            warnings=warnings,
            feedback="Medium risk — good understanding, approved with soft limits.",
        )

    # ── HIGH risk ────────────────────────────────────────────

    if not is_verified:
        return ActionPermission(
            action=DecisionAction.REQUIRE_IDENTITY,
            limits=TransactionLimits(max_amount=0),
            warnings=[
                "World ID 4.0 verification is mandatory for high-risk actions.",
                "Your session_id ties per-human risk budgets and reputation to prevent sybil abuse.",
            ],
            feedback="Verify with World ID 4.0 to proceed (session proof required).",
        )

    # Budget check (per-human via session_id)
    if amount > risk_budget_remaining:
        warnings.append(
            f"Daily per-human risk budget: ${risk_budget_remaining:.0f} remaining."
        )
        if risk_budget_remaining <= 0:
            return ActionPermission(
                action=DecisionAction.BLOCK,
                limits=TransactionLimits(max_amount=0),
                warnings=warnings
                + [
                    "Daily risk budget exhausted (tracked via World ID session_id). Try again tomorrow."
                ],
                feedback="Blocked — daily per-human risk budget exhausted.",
            )

    if understanding_score < 40:
        return ActionPermission(
            action=DecisionAction.BLOCK,
            limits=TransactionLimits(max_amount=0),
            warnings=[
                "Your understanding of this action's risks is insufficient.",
                "As a verified human, you may retry with a new set of questions.",
                f"Your reputation score: {reputation_score:.0f}/100 (affects future limits).",
            ],
            feedback="Blocked — verified human, but understanding too low. Retry allowed.",
        )

    if understanding_score < 70:
        limits = compute_limits(
            base_cap=200.0, reputation_factor=reputation_factor, is_verified=True
        )
        warnings.append(
            "High-risk action with moderate understanding — limits adjusted for your reputation."
        )
    else:
        limits = compute_limits(
            base_cap=500.0, reputation_factor=reputation_factor, is_verified=True
        )
        warnings.append(
            f"Good understanding by verified human (reputation: {reputation_score:.0f}/100)."
        )

    # Cap to remaining budget for verified users
    if is_verified and limits.max_amount is not None:
        limits.max_amount = min(limits.max_amount, risk_budget_remaining)

    limits.requires_confirmation = True

    if limits.max_amount is not None and amount > limits.max_amount:
        warnings.append(
            f"Requested ${amount:.0f} exceeds limit of ${limits.max_amount:.0f}. Amount will be capped."
        )

    if limits.max_amount is not None:
        feedback = f"Approved with constraints (max ${limits.max_amount:.0f})."
    else:
        feedback = "Approved with constraints."

    return ActionPermission(
        action=DecisionAction.APPROVE,
        limits=limits,
        warnings=warnings,
        feedback=feedback,
    )

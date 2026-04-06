"""Transaction limit computation."""

from __future__ import annotations

from assecurity.decision.types import TransactionLimits


def compute_limits(
    base_cap: float,
    reputation_factor: float = 0.5,
    is_verified: bool = False,
) -> TransactionLimits:
    """Compute transaction limits adjusted by reputation and identity.

    reputation_factor: 0.0 (worst) to 1.0 (best)
    is_verified: World ID verified human
    """
    # Reputation multiplier: 0.5x to 2.0x
    rep_multiplier = 0.5 + (reputation_factor * 1.5)

    # Verified humans get 1.5x additional multiplier
    identity_multiplier = 1.5 if is_verified else 1.0

    max_amount = base_cap * rep_multiplier * identity_multiplier

    # Cooldown: higher risk profile = longer cooldown
    if base_cap <= 50:
        cooldown = 300  # 5 min for strict limits
    elif base_cap <= 200:
        cooldown = 120  # 2 min for moderate limits
    else:
        cooldown = 0

    return TransactionLimits(
        max_amount=round(max_amount, 2),
        cooldown_seconds=cooldown,
        requires_confirmation=base_cap <= 200,
    )

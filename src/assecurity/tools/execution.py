"""Transaction execution tool — the agent's final authority."""

from __future__ import annotations

from langchain_core.tools import tool


@tool
def execute_transaction(
    token_address: str,
    action_type: str,
    amount: float,
    max_amount: float,
    chain_id: str = "1",
) -> dict:
    """Execute (or simulate) a transaction within the approved limits.

    Off-chain MVP: returns what would happen without actually submitting on-chain.
    """
    effective_amount = min(amount, max_amount)
    capped = effective_amount < amount

    return {
        "status": "simulated",
        "token_address": token_address,
        "chain_id": chain_id,
        "action_type": action_type,
        "requested_amount": amount,
        "effective_amount": effective_amount,
        "capped": capped,
        "message": (
            f"Transaction simulated: {action_type} {effective_amount} on chain {chain_id}."
            + (f" (capped from {amount})" if capped else "")
        ),
    }

"""Identity tools for the agent."""

from __future__ import annotations

from langchain_core.tools import tool


@tool
async def verify_world_id(proof_payload: dict) -> dict:
    """Verify a World ID 4.0 proof and return identity trust level + session_id."""
    from assecurity.identity.world_id import verify_proof

    return await verify_proof(proof_payload)


@tool
async def check_agentbook(wallet_address: str) -> dict:
    """Look up a wallet address in the AgentBook contract on World Chain."""
    from assecurity.identity.agentkit import lookup_human_in_agentbook

    human_id = await lookup_human_in_agentbook(wallet_address)
    if human_id:
        return {"registered": True, "human_id": human_id}
    return {"registered": False, "human_id": None}


@tool
def load_reputation(world_session_id: str) -> dict:
    """Load the reputation profile for a verified human by their World ID session_id."""
    from assecurity.identity.reputation import load_human_profile

    profile = load_human_profile(world_session_id)
    return profile.model_dump()

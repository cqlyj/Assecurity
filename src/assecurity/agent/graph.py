"""LangGraph state machine — the Assecurity Cognitive Guard agent."""

from __future__ import annotations

import logging
from typing import Any

from langgraph.graph import END, StateGraph

from assecurity.agent.nodes import (
    answer_evaluation_node,
    decision_node,
    execution_node,
    identity_check_node,
    question_generation_node,
    risk_assessment_node,
    voice_processing_node,
)
from assecurity.agent.state import GuardState

log = logging.getLogger(__name__)


# ── Routing functions ────────────────────────────────────────

def route_after_risk(state: GuardState) -> str:
    level = state.get("risk_level", "HIGH")
    if level == "LOW":
        return "decision"
    return "question_generation"


def route_after_evaluation(state: GuardState) -> str:
    score = state.get("understanding_score", 0)
    risk = state.get("risk_level", "HIGH")
    identity = state.get("identity_trust", "ANONYMOUS")

    # If HIGH risk and low score and anonymous → identity check
    if risk == "HIGH" and score < 40 and identity == "ANONYMOUS":
        return "identity_check"

    return "decision"


def route_after_decision(state: GuardState) -> str:
    decision = state.get("decision", "BLOCK")
    if decision == "APPROVE":
        return "execution"
    return END


# ── Build the graph ──────────────────────────────────────────

def build_guard_graph() -> StateGraph:
    graph = StateGraph(GuardState)

    # Add nodes
    graph.add_node("risk_assessment", risk_assessment_node)
    graph.add_node("question_generation", question_generation_node)
    graph.add_node("voice_processing", voice_processing_node)
    graph.add_node("answer_evaluation", answer_evaluation_node)
    graph.add_node("identity_check", identity_check_node)
    graph.add_node("decision", decision_node)
    graph.add_node("execution", execution_node)

    # Entry
    graph.set_entry_point("risk_assessment")

    # Conditional: after risk -> LOW goes to decision, MEDIUM/HIGH goes to questions
    graph.add_conditional_edges("risk_assessment", route_after_risk, {
        "decision": "decision",
        "question_generation": "question_generation",
    })

    # Questions generated -> need to wait for voice (will be resumed externally)
    # For the initial run, we stop after question_generation
    graph.add_edge("question_generation", END)

    # Voice processing -> answer evaluation
    graph.add_edge("voice_processing", "answer_evaluation")

    # After evaluation -> conditional: identity check or decision
    graph.add_conditional_edges("answer_evaluation", route_after_evaluation, {
        "identity_check": "identity_check",
        "decision": "decision",
    })

    # Identity check -> decision
    graph.add_edge("identity_check", "decision")

    # After decision -> conditional: execute or end
    graph.add_conditional_edges("decision", route_after_decision, {
        "execution": "execution",
        END: END,
    })

    # Execution -> end
    graph.add_edge("execution", END)

    return graph


_compiled_graph = None


def _get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_guard_graph().compile()
    return _compiled_graph


# ── Public API for the server ────────────────────────────────

async def run_guard_session(
    session_id: str,
    token_address: str,
    chain_id: str = "1",
    action_type: str = "swap",
    amount: float = 0.0,
    user_wallet: str = "",
) -> dict[str, Any]:
    """Start a new guard session. Runs risk assessment and returns initial state.

    If LOW risk, goes all the way to decision/execution.
    If MEDIUM/HIGH risk, stops after generating questions (waiting for voice input).
    """
    graph = _get_graph()

    initial_state: GuardState = {
        "session_id": session_id,
        "token_address": token_address,
        "chain_id": chain_id,
        "action_type": action_type,
        "amount": amount,
        "user_wallet": user_wallet,
        "risk_level": "",
        "risk_score": 0.0,
        "risk_factors": [],
        "questions": [],
        "audio_path": "",
        "transcript": "",
        "voice_profile": {},
        "understanding_score": 0.0,
        "dimension_scores": {},
        "identity_trust": "ANONYMOUS",
        "world_session_id": None,
        "risk_budget_remaining": 500.0,
        "reputation_score": 50.0,
        "decision": "",
        "limits": {},
        "warnings": [],
        "audit_log": [],
        "messages": [],
    }

    result = await graph.ainvoke(initial_state)
    return _serialize_state(result)


async def resume_with_audio(session: dict[str, Any], audio_path: str) -> dict[str, Any]:
    """Resume a session after the user provides voice answers.

    Runs: voice_processing -> answer_evaluation -> (identity_check?) -> decision -> (execution?)
    """
    graph_builder = StateGraph(GuardState)
    graph_builder.add_node("voice_processing", voice_processing_node)
    graph_builder.add_node("answer_evaluation", answer_evaluation_node)
    graph_builder.add_node("identity_check", identity_check_node)
    graph_builder.add_node("decision", decision_node)
    graph_builder.add_node("execution", execution_node)

    graph_builder.set_entry_point("voice_processing")
    graph_builder.add_edge("voice_processing", "answer_evaluation")
    graph_builder.add_conditional_edges("answer_evaluation", route_after_evaluation, {
        "identity_check": "identity_check",
        "decision": "decision",
    })
    graph_builder.add_edge("identity_check", "decision")
    graph_builder.add_conditional_edges("decision", route_after_decision, {
        "execution": "execution",
        END: END,
    })
    graph_builder.add_edge("execution", END)

    resume_graph = graph_builder.compile()

    state: GuardState = {**session, "audio_path": audio_path}  # type: ignore
    result = await resume_graph.ainvoke(state)
    return _serialize_state(result)


async def resume_with_identity(session: dict[str, Any], proof_payload: dict) -> dict[str, Any]:
    """Resume a session after the user provides World ID proof.

    Verifies identity, loads reputation, then re-runs decision -> (execution?).
    """
    from assecurity.identity.world_id import verify_proof

    verification = await verify_proof(proof_payload)

    session["identity_trust"] = verification.get("identity_trust", "ANONYMOUS")
    session["world_session_id"] = verification.get("world_session_id")

    if verification.get("verified"):
        from assecurity.identity.reputation import load_human_profile

        profile = load_human_profile(session["world_session_id"])
        session["reputation_score"] = profile.reputation_score
        session["risk_budget_remaining"] = profile.risk_budget_remaining

    # Re-run decision with new identity info
    graph_builder = StateGraph(GuardState)
    graph_builder.add_node("decision", decision_node)
    graph_builder.add_node("execution", execution_node)

    graph_builder.set_entry_point("decision")
    graph_builder.add_conditional_edges("decision", route_after_decision, {
        "execution": "execution",
        END: END,
    })
    graph_builder.add_edge("execution", END)

    resume_graph = graph_builder.compile()
    result = await resume_graph.ainvoke(session)
    return _serialize_state(result)


async def resume_with_confirmation(session: dict[str, Any], confirmed: bool) -> dict[str, Any]:
    """Resume after user confirms (or cancels) a decision requiring confirmation."""
    if not confirmed:
        session["decision"] = "BLOCK"
        session["warnings"] = session.get("warnings", []) + ["User cancelled the action."]
        return _serialize_state(session)

    # If confirmed and decision was APPROVE, run execution
    if session.get("decision") == "APPROVE":
        graph_builder = StateGraph(GuardState)
        graph_builder.add_node("execution", execution_node)
        graph_builder.set_entry_point("execution")
        graph_builder.add_edge("execution", END)

        resume_graph = graph_builder.compile()
        result = await resume_graph.ainvoke(session)
        return _serialize_state(result)

    return _serialize_state(session)


def _serialize_state(state: dict) -> dict[str, Any]:
    """Convert state to JSON-safe dict."""
    safe = {}
    for k, v in state.items():
        if k == "messages":
            continue  # Skip LangChain message objects
        if hasattr(v, "model_dump"):
            safe[k] = v.model_dump()
        elif hasattr(v, "value"):
            safe[k] = v.value
        else:
            safe[k] = v
    return safe

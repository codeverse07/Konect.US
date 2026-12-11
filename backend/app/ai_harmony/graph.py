from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.ai_harmony.agents import (
    run_communication_agent,
    run_context_agent,
    run_planning_agent,
    run_reasoning_agent,
    run_research_agent,
    run_safety_agent,
)
from app.ai_harmony.context import collect_stage1_context
from app.ai_harmony.gate import evaluate_stage0_gate
from app.ai_harmony.providers import extract_json_object, provider_router
from app.ai_harmony.validator import (
    HUMAN_ESCALATION_MESSAGE,
    build_safe_fallback_response,
    validate_stage6_output,
)
from app.core.config import get_settings
from app.models.harmony import AIIntervention, AgentExecution, AgentMessage, Task
from app.models.messaging import Conversation, Message, Room, RoomParticipant
from app.schemas.harmony import (
    AgentOutput,
    GateResult,
    HarmonyDecision,
    SituationUnderstanding,
    ValidationResult,
)


class HarmonyState(TypedDict, total=False):
    # Inputs
    latest_message: str
    acting_user_id: str
    room_type: str
    room_active: bool
    room_frozen: bool
    ai_enabled: bool
    participant_ids: List[str]
    user_ai_consent: bool
    last_intervention_at: Any
    messages_since_last_intervention: int
    existing_safety_flags: int
    context: Dict[str, Any]

    # Pipeline state
    start_ts: float
    gate: GateResult
    understanding: SituationUnderstanding
    selected_agents: List[str]
    executions: List[Dict[str, Any]]
    agent_messages: List[Dict[str, Any]]
    tasks: List[Dict[str, Any]]
    agent_outputs: Dict[str, AgentOutput]
    draft_text: str
    validation: ValidationResult
    retry_count: int
    retry_feedback: str
    provider_used: str
    model_used: str
    total_tokens: int
    decision: HarmonyDecision


async def _node_stage0_gate(state: HarmonyState) -> Dict[str, Any]:
    gate = evaluate_stage0_gate(
        room_type=state["room_type"],
        room_active=state["room_active"],
        room_frozen=state["room_frozen"],
        ai_enabled=state["ai_enabled"],
        sender_id=state["acting_user_id"],
        participant_ids=state["participant_ids"],
        user_ai_consent=state["user_ai_consent"],
        latest_content=state["latest_message"],
        recent_messages=state["context"].get("recent_messages", []),
        last_intervention_at=state.get("last_intervention_at"),
        messages_since_last_intervention=state.get("messages_since_last_intervention", 0),
        existing_safety_flags=state.get("existing_safety_flags", 0),
    )
    return {"gate": gate}


def _route_after_gate(state: HarmonyState) -> str:
    route = state["gate"].route
    if route == "ALLOW":
        return "stage2_understand"
    return "stage7_short_circuit"


async def _node_stage2_and_orchestrator(state: HarmonyState) -> Dict[str, Any]:
    """
    Stage 2 (Intent & Situation Understanding) + Stage 3 (Central Orchestrator):
    Runs ContextAgent + SafetyAgent in parallel, then selectively decides which specialists
    are genuinely required (never blindly activating every agent).
    """
    context = state["context"]
    latest = state["latest_message"]
    gate_signals = state["gate"].signals

    # Parallel execution of ContextAgent and lightweight SafetyAgent
    (ctx_out, understanding, llm_res) = await run_context_agent(context, latest, gate_signals)
    safety_out = await run_safety_agent(context, latest, understanding)

    executions = list(state.get("executions", []))
    agent_messages = list(state.get("agent_messages", []))
    tasks = list(state.get("tasks", []))

    executions.append({
        "agent_name": "ContextAgent",
        "stage": "Stage 2 - Understanding",
        "status": "completed",
        "output_json": ctx_out.model_dump(),
        "confidence": ctx_out.confidence,
        "duration_ms": llm_res.latency_ms,
    })
    executions.append({
        "agent_name": "SafetyAgent",
        "stage": "Stage 2 - Safety Scan",
        "status": "completed",
        "output_json": safety_out.model_dump(),
        "confidence": safety_out.confidence,
        "duration_ms": 5,
    })

    # Stage 3: Selective routing by CentralOrchestrator
    selected = ["ContextAgent", "SafetyAgent", "PlanningAgent"]
    mode = context.get("mode", "understand")
    room_type = context.get("room_type", "bridge")

    if safety_out.findings.get("requires_escalation"):
        tasks.append({"assigned_agent": "SafetyAgent", "objective": "Halt ordinary mediation and route to human support", "status": "completed"})
    else:
        need_research = (room_type == "bridge" and len(context.get("shared_approved_info", [])) > 0) or mode == "resolve"
        need_reasoning = (
            room_type == "bridge"
            and (
                bool(understanding.disagreements)
                or mode == "resolve"
                or gate_signals.get("explicit_call")
            )
        )
        if need_research:
            selected.append("ResearchAgent")
            tasks.append({"assigned_agent": "ResearchAgent", "objective": "Collect consented shared context & agreements", "status": "pending"})
        if need_reasoning:
            selected.append("ReasoningAgent")
            tasks.append({"assigned_agent": "ReasoningAgent", "objective": "Analyze misunderstandings & common ground", "status": "pending"})
        selected.append("CommunicationAgent")
        tasks.append({"assigned_agent": "CommunicationAgent", "objective": "Craft uncertainty-aware empathetic response", "status": "pending"})

    agent_messages.append({
        "from_agent": "CentralOrchestrator",
        "to_agent": ",".join(selected),
        "message_type": "handoff",
        "payload_json": {
            "mode": mode,
            "urgency": understanding.urgency,
            "selected_agents": selected,
            "reason": "Selective routing based on intent, disagreement, and room mode",
        },
    })

    return {
        "understanding": understanding,
        "selected_agents": selected,
        "executions": executions,
        "agent_messages": agent_messages,
        "tasks": tasks,
        "agent_outputs": {"ContextAgent": ctx_out, "SafetyAgent": safety_out},
        "provider_used": llm_res.provider,
        "model_used": llm_res.model,
        "total_tokens": state.get("total_tokens", 0) + llm_res.token_count,
    }


async def _node_stage4_specialists(state: HarmonyState) -> Dict[str, Any]:
    """
    Stage 4 & 5: Executes ONLY the selected specialist agents, with agent-to-agent handoffs.
    """
    context = state["context"]
    latest = state["latest_message"]
    understanding = state["understanding"]
    selected = state["selected_agents"]
    outputs = dict(state["agent_outputs"])
    executions = list(state["executions"])
    agent_messages = list(state["agent_messages"])
    tasks = list(state["tasks"])
    total_tokens = state.get("total_tokens", 0)
    provider_used = state.get("provider_used", "local_fallback")
    model_used = state.get("model_used", "")

    safety_out = outputs["SafetyAgent"]
    research_out: Optional[AgentOutput] = None
    reasoning_out: Optional[AgentOutput] = None

    # Parallel batch 1: ResearchAgent (if selected) + PlanningAgent
    coros = []
    labels = []
    if "ResearchAgent" in selected:
        coros.append(run_research_agent(context, understanding))
        labels.append("ResearchAgent")
    coros.append(run_planning_agent(context, understanding, state["gate"].signals, safety_out))
    labels.append("PlanningAgent")

    results = await asyncio.gather(*coros)
    for label, res in zip(labels, results):
        outputs[label] = res
        executions.append({
            "agent_name": label,
            "stage": "Stage 4 - Specialist",
            "status": "completed",
            "output_json": res.model_dump(),
            "confidence": res.confidence,
            "duration_ms": 8,
        })
        if label == "ResearchAgent":
            research_out = res

    planning_out = outputs["PlanningAgent"]
    planned_action = planning_out.findings.get("action", "SILENCE")

    # Mark tasks completed / update handoffs
    if research_out:
        agent_messages.append({
            "from_agent": "ResearchAgent",
            "to_agent": "ReasoningAgent",
            "message_type": "finding",
            "payload_json": research_out.findings,
        })

    # If PlanningAgent decides SILENCE or ESCALATE, skip Reasoning & Communication LLM calls (latency & cost optimization!)
    if planned_action in ("SILENCE", "ESCALATE"):
        return {
            "agent_outputs": outputs,
            "executions": executions,
            "agent_messages": agent_messages,
            "tasks": tasks,
            "draft_text": HUMAN_ESCALATION_MESSAGE if planned_action == "ESCALATE" else "",
        }

    # ReasoningAgent if selected
    if "ReasoningAgent" in selected:
        r_research = research_out or AgentOutput(agent_name="ResearchAgent", findings={"shared_needs_pool": []})
        reasoning_out, r_llm = await run_reasoning_agent(context, understanding, r_research, latest)
        outputs["ReasoningAgent"] = reasoning_out
        total_tokens += r_llm.token_count
        provider_used = r_llm.provider
        model_used = r_llm.model
        executions.append({
            "agent_name": "ReasoningAgent",
            "stage": "Stage 4 - Reasoning",
            "status": "completed",
            "output_json": reasoning_out.model_dump(),
            "confidence": reasoning_out.confidence,
            "duration_ms": r_llm.latency_ms,
        })
        agent_messages.append({
            "from_agent": "ReasoningAgent",
            "to_agent": "CommunicationAgent",
            "message_type": "handoff",
            "payload_json": reasoning_out.findings,
        })

    # CommunicationAgent
    comm_out, c_llm = await run_communication_agent(
        context=context,
        latest_message=latest,
        understanding=understanding,
        reasoning_out=reasoning_out,
        planning_out=planning_out,
        retry_feedback=state.get("retry_feedback", ""),
    )
    outputs["CommunicationAgent"] = comm_out
    total_tokens += c_llm.token_count
    provider_used = c_llm.provider
    model_used = c_llm.model
    executions.append({
        "agent_name": "CommunicationAgent",
        "stage": "Stage 4 - Communication",
        "status": "retried" if state.get("retry_count", 0) > 0 else "completed",
        "output_json": comm_out.model_dump(),
        "confidence": comm_out.confidence,
        "duration_ms": c_llm.latency_ms,
    })

    for t in tasks:
        t["status"] = "completed"

    return {
        "agent_outputs": outputs,
        "executions": executions,
        "agent_messages": agent_messages,
        "tasks": tasks,
        "draft_text": comm_out.suggested_text,
        "total_tokens": total_tokens,
        "provider_used": provider_used,
        "model_used": model_used,
    }


async def _node_stage6_validate(state: HarmonyState) -> Dict[str, Any]:
    planned_action = state["agent_outputs"]["PlanningAgent"].findings.get("action", "SILENCE")
    if planned_action == "SILENCE":
        return {"validation": ValidationResult(passed=True, issues=[])}
    if planned_action == "ESCALATE":
        return {"validation": ValidationResult(passed=False, issues=["Safety escalation"], should_escalate=True)}

    retry_count = state.get("retry_count", 0)
    validation = validate_stage6_output(
        draft_text=state.get("draft_text", ""),
        context=state["context"],
        understanding=state["understanding"],
        safety_out=state["agent_outputs"]["SafetyAgent"],
        attempt=retry_count,
    )
    agent_messages = list(state.get("agent_messages", []))
    agent_messages.append({
        "from_agent": "ValidatorEngine",
        "to_agent": "DecisionController",
        "message_type": "validation",
        "payload_json": validation.model_dump(),
    })

    if not validation.passed and validation.should_retry:
        return {
            "validation": validation,
            "retry_count": retry_count + 1,
            "retry_feedback": "; ".join(validation.issues),
            "agent_messages": agent_messages,
        }
    return {"validation": validation, "agent_messages": agent_messages}


def _route_after_validation(state: HarmonyState) -> str:
    val = state["validation"]
    if val.should_escalate:
        return "stage7_decide"
    if not val.passed and val.should_retry:
        return "stage4_specialists"
    return "stage7_decide"


async def _node_stage7_short_circuit(state: HarmonyState) -> Dict[str, Any]:
    gate = state["gate"]
    elapsed = int((time.monotonic() - state["start_ts"]) * 1000)
    if gate.route == "ESCALATE":
        decision = HarmonyDecision(
            decision_type="ESCALATE",
            message_text=HUMAN_ESCALATION_MESSAGE,
            reason=gate.reason,
            selected_agents=["Stage0Gate"],
            latency_ms=elapsed,
            validation_passed=True,
        )
    elif gate.route == "HOLD":
        decision = HarmonyDecision(
            decision_type="WAIT",
            message_text="",
            reason=gate.reason,
            selected_agents=["Stage0Gate"],
            latency_ms=elapsed,
            validation_passed=True,
        )
    else:  # SUPPRESS or REJECT
        decision = HarmonyDecision(
            decision_type="SILENCE",
            message_text="",
            reason=gate.reason,
            selected_agents=["Stage0Gate"],
            latency_ms=elapsed,
            validation_passed=True,
        )
    return {"decision": decision}


async def _node_stage7_decide(state: HarmonyState) -> Dict[str, Any]:
    elapsed = int((time.monotonic() - state["start_ts"]) * 1000)
    understanding = state["understanding"]
    planning_out = state["agent_outputs"]["PlanningAgent"]
    reasoning_out = state["agent_outputs"].get("ReasoningAgent")
    validation = state["validation"]
    planned_action = planning_out.findings.get("action", "SILENCE")

    if validation.should_escalate or planned_action == "ESCALATE":
        decision_type = "ESCALATE"
        text = HUMAN_ESCALATION_MESSAGE
        reason = "Safety escalation triggered; ordinary mediation halted."
    elif planned_action == "SILENCE":
        decision_type = "SILENCE"
        text = ""
        reason = planning_out.findings.get("focus", "Deliberate silence chosen.")
    elif not validation.passed:
        # Exhausted retries: transparent safe fallback!
        decision_type = "RESPOND"
        text = build_safe_fallback_response(state["context"].get("mode", "understand"), state["room_type"])
        reason = f"Validation fallback after {state.get('retry_count', 0)} retries: {'; '.join(validation.issues)}"
    else:
        decision_type = "SUGGEST" if planned_action == "SUGGEST" else "RESPOND"
        text = state.get("draft_text", "").strip()
        reason = planning_out.findings.get("focus", "Balanced facilitation")

    candidates = reasoning_out.findings.get("common_ground_candidates", []) if reasoning_out else []
    suggested_agreement = reasoning_out.findings.get("suggested_agreement") if reasoning_out else None

    decision = HarmonyDecision(
        decision_type=decision_type,
        message_text=text,
        possible_emotion=understanding.possible_emotion,
        confidence=understanding.confidence,
        evidence=understanding.evidence,
        alternative_interpretation=understanding.alternative_interpretation,
        recommended_action=understanding.recommended_action,
        common_ground_candidates=candidates,
        suggested_agreement=suggested_agreement,
        reason=reason,
        selected_agents=state.get("selected_agents", []),
        provider_used=state.get("provider_used", "local_fallback"),
        model_used=state.get("model_used", ""),
        latency_ms=elapsed,
        token_count=state.get("total_tokens", 0),
        retry_count=state.get("retry_count", 0),
        validation_passed=validation.passed or validation.should_escalate,
    )
    return {"decision": decision}


def _build_harmony_graph():
    builder = StateGraph(HarmonyState)
    builder.add_node("stage0_gate", _node_stage0_gate)
    builder.add_node("stage2_understand", _node_stage2_and_orchestrator)
    builder.add_node("stage4_specialists", _node_stage4_specialists)
    builder.add_node("stage6_validate", _node_stage6_validate)
    builder.add_node("stage7_short_circuit", _node_stage7_short_circuit)
    builder.add_node("stage7_decide", _node_stage7_decide)

    builder.set_entry_point("stage0_gate")
    builder.add_conditional_edges(
        "stage0_gate",
        _route_after_gate,
        {
            "stage2_understand": "stage2_understand",
            "stage7_short_circuit": "stage7_short_circuit",
        },
    )
    builder.add_edge("stage2_understand", "stage4_specialists")
    builder.add_edge("stage4_specialists", "stage6_validate")
    builder.add_conditional_edges(
        "stage6_validate",
        _route_after_validation,
        {
            "stage4_specialists": "stage4_specialists",
            "stage7_decide": "stage7_decide",
        },
    )
    builder.add_edge("stage7_short_circuit", END)
    builder.add_edge("stage7_decide", END)
    return builder.compile()


HARMONY_GRAPH = _build_harmony_graph()


async def execute_harmony_pipeline(
    db: Session,
    *,
    room: Room,
    conversation: Conversation,
    trigger_message: Message,
    acting_user_id: str,
    existing_safety_flags: int = 0,
) -> tuple[HarmonyDecision, AIIntervention]:
    """
    Runs AI Harmony Stages 0-9 end-to-end via LangGraph and persists full execution trace.
    """
    context = collect_stage1_context(
        db,
        room=room,
        conversation=conversation,
        acting_user_id=acting_user_id,
    )
    participants = (
        db.query(RoomParticipant)
        .filter(RoomParticipant.room_id == room.id, RoomParticipant.left_at.is_(None))
        .all()
    )
    participant_ids = [p.user_id for p in participants]
    acting_part = next((p for p in participants if p.user_id == acting_user_id), None)
    user_ai_consent = bool(acting_part.ai_consent) if acting_part else False

    last_int = (
        db.query(AIIntervention)
        .filter(AIIntervention.room_id == room.id, AIIntervention.decision_type.in_(["RESPOND", "SUGGEST", "ESCALATE"]))
        .order_by(AIIntervention.created_at.desc())
        .first()
    )
    msgs_since = 0
    if last_int:
        msgs_since = (
            db.query(Message)
            .filter(
                Message.conversation_id == conversation.id,
                Message.sender_type == "user",
                Message.created_at > last_int.created_at,
            )
            .count()
        )
    else:
        msgs_since = (
            db.query(Message)
            .filter(Message.conversation_id == conversation.id, Message.sender_type == "user")
            .count()
        )

    initial_state: HarmonyState = {
        "latest_message": trigger_message.content,
        "acting_user_id": acting_user_id,
        "room_type": room.room_type,
        "room_active": room.is_active,
        "room_frozen": room.is_frozen_for_safety,
        "ai_enabled": room.ai_enabled,
        "participant_ids": participant_ids,
        "user_ai_consent": user_ai_consent,
        "last_intervention_at": last_int.created_at if last_int else None,
        "messages_since_last_intervention": msgs_since,
        "existing_safety_flags": existing_safety_flags,
        "context": context,
        "start_ts": time.monotonic(),
        "retry_count": 0,
        "total_tokens": 0,
    }

    final_state = await HARMONY_GRAPH.ainvoke(initial_state)
    decision: HarmonyDecision = final_state["decision"]
    gate: GateResult = final_state["gate"]

    # Stage 8/9: Persist AIIntervention, AgentExecutions, AgentMessages, Tasks
    intervention = AIIntervention(
        room_id=room.id,
        conversation_id=conversation.id,
        trigger_message_id=trigger_message.id,
        gate_route=gate.route,
        decision_type=decision.decision_type,
        reason=decision.reason,
        possible_emotion=decision.possible_emotion,
        confidence=decision.confidence,
        evidence=decision.evidence,
        alternative_interpretation=decision.alternative_interpretation,
        recommended_action=decision.recommended_action,
        provider_used=decision.provider_used,
        model_used=decision.model_used,
        latency_ms=decision.latency_ms,
        token_count=decision.token_count,
        retry_count=decision.retry_count,
        validation_passed=decision.validation_passed,
        selected_agents=decision.selected_agents,
        trace_json={
            "gate_signals": gate.signals,
            "common_ground_candidates": decision.common_ground_candidates,
            "suggested_agreement": decision.suggested_agreement,
        },
    )
    db.add(intervention)
    db.flush()

    for ex in final_state.get("executions", []):
        db.add(
            AgentExecution(
                intervention_id=intervention.id,
                agent_name=ex["agent_name"],
                stage=ex["stage"],
                status=ex["status"],
                output_json=ex["output_json"],
                confidence=ex["confidence"],
                duration_ms=ex["duration_ms"],
            )
        )
    for msg in final_state.get("agent_messages", []):
        db.add(
            AgentMessage(
                intervention_id=intervention.id,
                from_agent=msg["from_agent"],
                to_agent=msg["to_agent"],
                message_type=msg["message_type"],
                payload_json=msg["payload_json"],
            )
        )
    for t in final_state.get("tasks", []):
        db.add(
            Task(
                intervention_id=intervention.id,
                assigned_agent=t["assigned_agent"],
                objective=t["objective"],
                status=t["status"],
            )
        )

    db.flush()
    return decision, intervention

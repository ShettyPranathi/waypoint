"""Interpretation and (re)planning helpers shared by the API and the graph."""
from . import prompts


def normalise_steps(steps: list[dict], start: int = 0) -> list[dict]:
    out = []
    for i, s in enumerate(steps[:8]):
        out.append({"id": start + i + 1, "title": str(s.get("title", f"Step {i + 1}"))[:120],
                    "description": str(s.get("description", "")), "success_criteria": str(s.get("success_criteria", "")),
                    "status": "pending", "attempts": 0})
    return out


def _format_context(
    instruction: str,
    conversation_history: list[dict] | None,
    tabs: list[dict] | None,
    active_observation: dict | None = None,
    recent_actions: list[str] | None = None,
) -> str:
    parts = []
    if tabs:
        tab_lines = [
            f"- {t.get('id')} {'[ACTIVE]' if t.get('active') else ''}: {t.get('title') or 'Untitled'} ({t.get('url') or 'about:blank'})"
            for t in tabs
        ]
        parts.append("Open browser tabs:\n" + "\n".join(tab_lines))
    else:
        parts.append("Open browser tabs:\n(none or not yet started)")
    if active_observation and active_observation.get("url"):
        els = active_observation.get("elements") or []
        el_lines = [
            f"  [{e.get('id')}] {e.get('tag')} \"{(e.get('text') or e.get('aria') or e.get('placeholder') or e.get('name') or '')[:60]}\""
            for e in els[:25]
        ]
        parts.append(
            f"Currently active tab page:\nURL: {active_observation.get('url')}\nTitle: {active_observation.get('title', '')}\n"
            f"Visible text excerpt:\n{str(active_observation.get('text', ''))[:1500]}\n"
            f"Key interactive elements:\n" + ("\n".join(el_lines) or "  (none)")
        )
    if recent_actions:
        parts.append("Recent browser actions:\n" + "\n".join(recent_actions[-6:]))
    if conversation_history:
        hist_lines = [f"{m.get('role', 'user').upper()}: {str(m.get('text', ''))[:300]}" for m in conversation_history[-8:]]
        parts.append("Recent conversation:\n" + "\n".join(hist_lines))
    parts.append(f"Latest user instruction:\n{instruction}")
    return "\n\n".join(parts)


async def interpret(
    llm,
    instruction: str,
    conversation_history: list[dict] | None = None,
    tabs: list[dict] | None = None,
    active_observation: dict | None = None,
    recent_actions: list[str] | None = None,
) -> dict:
    user_prompt = _format_context(instruction, conversation_history, tabs, active_observation, recent_actions)
    data = await llm.json(prompts.INTERPRET, user_prompt)
    data.setdefault("intent_type", "clarify" if data.get("needs_clarification") else "navigate")
    data.setdefault("objective", instruction)
    data.setdefault("assistant_message", data.get("follow_up_question") or data["objective"])
    data.setdefault("acknowledgement", data["assistant_message"])
    data["needs_clarification"] = bool(data.get("needs_clarification"))
    data["follow_up_question"] = str(data.get("follow_up_question") or "")
    data.setdefault("deliverable", "action")
    data["fields"] = [str(f) for f in data.get("fields") or []]
    if data["needs_clarification"]:
        data["steps"] = []
    else:
        data["steps"] = normalise_steps(data.get("steps") or [{"title": "Complete the task", "description": instruction}])
    return data


async def replan(llm, state: dict, reason: str) -> list[dict]:
    done = [s for s in state["plan"] if s["status"] == "done"]
    ctx = (f"Objective: {state['spec'].get('objective')}\nFields: {state['spec'].get('fields')}\n"
           f"Completed steps: {[s['title'] for s in done]}\nFailed steps: "
           f"{[s['title'] for s in state['plan'] if s['status'] == 'failed']}\n"
           f"Records collected so far: {len(state.get('records', []))}\nReason for replanning: {reason}")
    data = await llm.json(prompts.REPLAN, ctx)
    steps = data.get("steps") or [{"title": "Retry the task with a different approach",
                                   "description": state["spec"].get("objective", ""), "success_criteria": "Objective met"}]
    return normalise_steps(steps, start=len(done))

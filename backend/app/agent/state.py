from typing import TypedDict, Any


class AgentState(TypedDict, total=False):
    task_id: str
    instruction: str
    conversation_history: list[dict]  # [{"role": "user"|"assistant", "text": "..."}]
    recent_actions: list[str]         # recent browser actions across tasks
    tabs: list[dict]                  # [{"id", "url", "title", "active"}]
    active_tab_id: str | None
    initial_observation: dict
    spec: dict            # interpreted objective, deliverable, fields, constraints, intent metadata
    plan: list[dict]      # [{id,title,description,success_criteria,status,attempts}]
    needs_clarification: bool
    follow_up_question: str
    assistant_message: str
    auth_message: str
    cur: int              # index of the active sub-task
    observation: dict
    action: dict
    action_result: dict
    evaluation: dict
    records: list[dict]
    sources: list[str]
    history: list[str]
    iteration: int
    retries: int          # consecutive failures on the current sub-task
    replans: int
    recoveries: int
    hint: str             # recovery guidance for the next action selection
    verification: dict
    final: dict
    status: str
    replan_reason: str
    limit_hit: bool
    failures: list[str]
    route: str

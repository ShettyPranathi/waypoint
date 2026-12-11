"""Runs the full LangGraph loop with a scripted LLM and a fake browser (no network, no Playwright browser needed)."""
import asyncio, time
from app.agent import prompts
from app.agent.graph import build_graph
from app.agent.nodes import AgentNodes, Context
from app.settings import Settings

PAGE = {"url": "https://jobs.example/list", "title": "Jobs", "text": "Python Intern, Acme, Bengaluru", "blocked": None,
        "elements": [{"id": 0, "tag": "a", "type": "", "text": "Python Intern", "aria": "", "placeholder": "", "name": "",
                      "href": "https://jobs.example/1", "value": "", "is_search": False, "in_search_form": False},
                     {"id": 1, "tag": "button", "type": "submit", "text": "Apply now", "aria": "", "placeholder": "",
                      "name": "", "href": "", "value": "", "is_search": False, "in_search_form": False}]}


class FakeLLM:
    def __init__(self): self.n = 0; self.script = iter([
        {"action": "search", "params": {"query": "python intern bengaluru"}},
        {"action": "click", "params": {"id": 1}},            # sensitive: must request approval (will be declined)
        {"action": "click", "params": {"id": 99}},           # missing element -> recovery
        {"action": "extract", "params": {"fields": ["title", "company"]}},
        {"action": "finish_subtask", "params": {}}])
    async def json(self, system, user):
        if system == prompts.SELECT_ACTION:
            return {"thought": "t", **next(self.script)}
        if system == prompts.EVALUATE:
            return {"action_succeeded": True, "subtask_complete": False, "reason": "results visible"}
        if system == prompts.EXTRACT:
            return {"records": [{"title": "Python Intern", "company": "Acme"}], "missing_fields": []}
        if system == prompts.VERIFY:
            return {"complete": True, "score": 90, "missing": [], "issues": []}
        if system == prompts.REPORT:
            return {"title": "T", "summary": "S", "comparison": "", "findings": ["f"], "limitations": []}
        raise AssertionError(system[:40])


class FakeBrowser:
    url = PAGE["url"]
    async def observe(self): return dict(PAGE)
    async def screenshot_b64(self): return None
    async def act(self, kind, params, element=None): return {"ok": True, "detail": f"did {kind}"}


async def main():
    events, approvals = [], []
    async def emit(t, d): events.append(t)
    async def approve(desc, det): approvals.append(det["reason"]); return False
    s = Settings(max_iterations=12)
    ctx = Context(s, FakeLLM(), FakeBrowser(), emit, approve, time.time())
    spec = {"objective": "Find Python internships", "deliverable": "table", "fields": ["title", "company"], "target_count": 1}
    plan = [{"id": 1, "title": "Search", "description": "", "success_criteria": "", "status": "pending", "attempts": 0}]
    out = await build_graph(AgentNodes(ctx)).ainvoke({"instruction": "x", "spec": spec, "plan": plan})
    print("status:", out["status"], "| records:", len(out["records"]), "| recoveries:", out["recoveries"])
    print("approvals requested:", approvals)
    print("events:", sorted(set(events)))
    assert out["status"] == "completed" and approvals and out["recoveries"] >= 2
asyncio.run(main())

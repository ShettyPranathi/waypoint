"""LangGraph nodes. Each node is one stage of the agent loop and returns a partial state update."""
import json
import time
from dataclasses import dataclass
from typing import Awaitable, Callable
import pandas as pd
from .. import safety
from ..browser import BrowserSession
from ..llm import LLMClient, LLMError
from ..settings import Settings
from . import prompts, planner

ACTIONS = {"search", "goto", "new_tab", "switch_tab", "previous_tab", "close_tab", "click", "type",
           "select", "press", "scroll", "back", "forward", "refresh", "wait", "extract",
           "pause_for_auth", "finish_subtask", "give_up"}
PASSIVE = {"scroll", "wait", "back", "forward", "refresh", "switch_tab", "previous_tab", "press", "extract"}  # evaluated without an LLM call


@dataclass
class Context:
    settings: Settings
    llm: LLMClient
    browser: BrowserSession
    emit: Callable[[str, dict], Awaitable[None]]
    approve: Callable[[str, dict], Awaitable[bool]]
    started: float


def _render_elements(obs: dict) -> str:
    lines = []
    for e in obs.get("elements", []):
        label = e["text"] or e["aria"] or e["placeholder"] or e["name"]
        extra = f' -> {e["href"][:90]}' if e["href"] else ""
        kind = e["tag"] + (f'({e["type"]})' if e["type"] and e["tag"] in ("input", "button") else "")
        val = f' value="{e["value"]}"' if e["tag"] in ("input", "textarea") and e["value"] else ""
        lines.append(f'[{e["id"]}] {kind} "{label[:70]}"{val}{extra}')
    return "\n".join(lines) or "(no interactive elements)"


def _short(params: dict) -> str:
    return ", ".join(f"{k}={str(v)[:50]}" for k, v in params.items())


class AgentNodes:
    def __init__(self, ctx: Context):
        self.c = ctx
        self.s = ctx.settings

    # 1 + 2. Understand and plan ------------------------------------------------------------------
    async def _tabs_snapshot(self, state) -> list[dict]:
        if hasattr(self.c.browser, "list_tabs"):
            try:
                tabs = await self.c.browser.list_tabs()
                if tabs:
                    return tabs
            except Exception:  # noqa: BLE001
                pass
        return list(state.get("tabs") or [])

    async def _obs_snapshot(self, state) -> dict:
        if state.get("initial_observation"):
            return dict(state["initial_observation"])
        if hasattr(self.c.browser, "observe"):
            try:
                obs = await self.c.browser.observe()
                if obs and obs.get("url"):
                    return obs
            except Exception:  # noqa: BLE001
                pass
        return {}

    async def understand(self, state):
        tabs = await self._tabs_snapshot(state)
        obs = await self._obs_snapshot(state)
        if not state.get("spec"):
            data = await planner.interpret(
                self.c.llm,
                state["instruction"],
                conversation_history=state.get("conversation_history"),
                tabs=tabs,
                active_observation=obs,
                recent_actions=state.get("recent_actions"),
            )
            state = {**state, "plan": data.pop("steps"), "spec": data}
        spec = state["spec"]
        needs_clarification = bool(spec.get("needs_clarification"))
        follow_up = str(spec.get("follow_up_question") or "")
        assistant_msg = str(spec.get("assistant_message") or follow_up or spec.get("objective") or "")
        ack = str(spec.get("acknowledgement") or assistant_msg)
        await self.c.emit("objective", spec)
        if needs_clarification:
            await self.c.emit("clarification_required", {
                "question": follow_up,
                "assistant_message": assistant_msg,
            })
        elif ack:
            await self.c.emit("acknowledgement", {"text": ack})
        return {
            "spec": spec,
            "plan": state.get("plan", []),
            "tabs": tabs,
            "needs_clarification": needs_clarification,
            "follow_up_question": follow_up,
            "assistant_message": assistant_msg,
            "auth_message": "",
            "status": "needs_clarification" if needs_clarification else "running",
            "iteration": 0, "retries": 0, "replans": 0, "recoveries": 0,
            "records": [], "sources": [], "history": [], "failures": [],
            "cur": 0, "hint": "", "limit_hit": False, "observation": obs,
        }

    def route_after_understand(self, state):
        return "finalize" if state.get("needs_clarification") else "plan"

    async def plan(self, state):
        plan = [dict(s) for s in state["plan"]]
        update: dict = {}
        if state.get("replan_reason"):
            await self.c.emit("replan", {"reason": state["replan_reason"]})
            done = [s for s in plan if s["status"] == "done"]
            new = await planner.replan(self.c.llm, dict(state, plan=plan), state["replan_reason"])
            plan = done + new
            update = {"replans": state.get("replans", 0) + 1, "replan_reason": "", "retries": 0,
                      "hint": "Plan was revised; use a different approach than before.", "cur": len(done)}
        idx = update["cur"] if update else state.get("cur", 0)
        if idx < len(plan) and plan[idx]["status"] == "pending":
            plan[idx]["status"] = "active"
        await self.c.emit("plan", {"steps": plan})
        return {**update, "plan": plan}

    # 3. Select next action -----------------------------------------------------------------------
    async def select_action(self, state):
        if state["iteration"] >= self.s.max_iterations:
            await self.c.emit("limit", {"message": f"Iteration limit ({self.s.max_iterations}) reached."})
            return {"limit_hit": True}
        plan = [dict(s) for s in state["plan"]]
        step = plan[state["cur"]]
        step["status"], step["attempts"] = "active", step["attempts"] + 1
        obs = state.get("observation") or {}
        tabs = await self._tabs_snapshot(state)
        tabs_text = "\n".join(
            f"  {t.get('id')} {'[ACTIVE]' if t.get('active') else ''}: {t.get('title', '')} ({t.get('url', '')})"
            for t in tabs
        ) or "  (none)"
        conv = state.get("conversation_history") or []
        conv_text = "\n".join(f"  {m.get('role', 'user').upper()}: {str(m.get('text', ''))[:200]}" for m in conv[-6:]) or "  (none)"
        prompt = (
            f"OBJECTIVE: {state['spec'].get('objective')}\nFIELDS TO COLLECT: {state['spec'].get('fields')}\n"
            f"TARGET COUNT: {state['spec'].get('target_count')}\n"
            f"OPEN TABS:\n{tabs_text}\n"
            f"RECENT CONVERSATION:\n{conv_text}\n"
            "PLAN:\n" + "\n".join(f"  {s['id']}. [{s['status']}] {s['title']}" for s in plan) +
            f"\n\nCURRENT SUB-TASK: {step['title']}\nDetails: {step['description']}\nSuccess criteria: {step['success_criteria']}\n"
            f"Records collected so far: {len(state['records'])}\n"
            f"Iterations left: {self.s.max_iterations - state['iteration']}\n"
            f"RECOVERY HINT: {state.get('hint') or 'none'}\n\n"
            "RECENT ACTIONS:\n" + ("\n".join(state["history"][-8:]) or "(none yet)") +
            f"\n\nCURRENT PAGE\nURL: {obs.get('url') or 'about:blank'}\nTitle: {obs.get('title', '')}\n"
            f"Block signal: {obs.get('blocked') or 'none'}\nText excerpt:\n{obs.get('text', '')[:1200]}\n\n"
            f"INTERACTIVE ELEMENTS:\n{_render_elements({'elements': (obs.get('elements') or [])[:45]})}")
        decision = await self.c.llm.json(prompts.SELECT_ACTION, prompt)
        name = str(decision.get("action", "")).strip()
        params = decision.get("params") or {}
        action = {"action": name, "params": params, "sensitive": bool(decision.get("sensitive")),
                  "thought": str(decision.get("thought", ""))[:300]}
        it = state["iteration"] + 1
        await self.c.emit("plan", {"steps": plan})
        await self.c.emit("step", {"iteration": it, "max": self.s.max_iterations, "subtask": step["title"],
                                   "thought": action["thought"], "action": name, "params": params})
        update = {"plan": plan, "action": action, "iteration": it, "hint": ""}
        if name not in ACTIONS:
            update["evaluation"] = {"action_succeeded": False, "reason": f"Invalid action '{name}'.", "problem": "layout"}
            update["action"] = {**action, "action": "invalid"}
        elif name == "pause_for_auth":
            reason = str(params.get("reason") or "Please complete sign-in in the browser window.")
            await self.c.emit("auth_required", {"message": reason, "url": obs.get("url", "")})
            update["auth_message"] = reason
        elif name == "give_up":
            update["evaluation"] = {"action_succeeded": False, "problem": "not_found",
                                    "reason": f"Agent gave up: {params.get('reason', 'no reason given')}"}
        return update

    def route_after_select(self, state):
        if state.get("limit_hit"):
            return "verify"
        name = state["action"]["action"]
        if name == "pause_for_auth":
            return "finalize"
        if name == "finish_subtask":
            return "advance"
        if name in ("give_up", "invalid"):
            return "recover"
        return "execute"

    # 4. Execute ----------------------------------------------------------------------------------
    async def execute(self, state):
        act, kind, params = state["action"], state["action"]["action"], state["action"]["params"]
        obs = state.get("observation") or {}
        element = next((e for e in obs.get("elements", []) if str(e["id"]) == str(params.get("id"))), None)
        if kind in ("click", "type", "select") and element is None:
            res = {"ok": False, "error": f"Element [{params.get('id')}] does not exist on the page."}
        elif (why := safety.forbidden_reason(act, element)):
            res = {"ok": False, "error": why, "forbidden": True}
        else:
            res = None
            why = safety.approval_reason(act, element) if self.s.require_approval else None
            if why:
                label = element and (element.get("text") or element.get("aria") or element.get("name"))
                ok = await self.c.approve(f"{kind} on '{label}' at {obs.get('url', '')}",
                                          {"reason": why, "action": kind, "params": params, "url": obs.get("url")})
                if not ok:
                    res = {"ok": False, "error": "The user declined this action.", "declined": True}
        update: dict = {}
        if res is None:
            await self.c.emit("action", {"iteration": state["iteration"], "action": kind, "params": params,
                                         "status": "running"})
            if kind == "extract":
                res, update = await self._extract(state, params)
            else:
                res = await self.c.browser.act(kind, params, element)
        await self.c.emit("action", {"iteration": state["iteration"], "action": kind, "params": params,
                                     "status": "ok" if res["ok"] else "failed",
                                     "detail": res.get("detail") or res.get("error")})
        line = f"#{state['iteration']} {kind}({_short(params)}) -> " + ("OK: " if res["ok"] else "FAILED: ") + \
               (res.get("detail") or res.get("error") or "")[:140]
        return {**update, "action_result": res, "history": state["history"] + [line]}

    async def _extract(self, state, params):
        obs = await self.c.browser.observe()  # fresh read of the page
        fields = params.get("fields") or state["spec"].get("fields") or []
        text = f"URL: {obs['url']}\nTITLE: {obs['title']}\nFIELDS: {fields}\nINSTRUCTIONS: {params.get('instructions', '')}\n\nPAGE TEXT:\n{obs['text']}"
        data = await self.c.llm.json(prompts.EXTRACT, text)
        new = [r for r in data.get("records") or [] if isinstance(r, dict) and any(v not in (None, "") for v in r.values())]
        for r in new:
            r["source_url"] = obs["url"]
        records, seen = list(state["records"]), {self._key(r) for r in state["records"]}
        added = 0
        for r in new:
            if self._key(r) not in seen:
                records.append(r), seen.add(self._key(r))
                added += 1
        sources = list(dict.fromkeys(state["sources"] + ([obs["url"]] if added else [])))
        missing = data.get("missing_fields") or []
        await self.c.emit("records", {"count": len(records), "added": added})
        if not new:
            return {"ok": False, "error": "No matching items found on this page."}, {}
        return ({"ok": True, "extracted": added, "missing_fields": missing,
                 "detail": f"Extracted {len(new)} item(s), {added} new" + (f"; missing: {', '.join(map(str, missing))}" if missing else "")},
                {"records": records, "sources": sources})

    @staticmethod
    def _key(r: dict):
        vals = [str(v).lower() for k, v in r.items() if k != "source_url" and v][:2]
        return (r.get("source_url"), tuple(vals))

    # 5. Observe ----------------------------------------------------------------------------------
    async def observe(self, state):
        obs = await self.c.browser.observe()
        await self.c.emit("observation", {"url": obs["url"], "title": obs["title"], "blocked": obs.get("blocked"),
                                          "dismissed_overlay": obs.get("dismissed_overlay"),
                                          "elements": len(obs.get("elements", []))})
        shot = await self.c.browser.screenshot_b64()
        if shot:
            await self.c.emit("screenshot", {"image": shot, "url": obs["url"]})
        return {"observation": obs}

    # 6. Evaluate ---------------------------------------------------------------------------------
    async def evaluate(self, state):
        res, act, obs = state["action_result"], state["action"], state["observation"]
        if not res["ok"]:
            ev = {"action_succeeded": False, "reason": res["error"], "subtask_complete": False,
                  "problem": "declined" if res.get("declined") else "forbidden" if res.get("forbidden") else None}
        elif obs.get("blocked") == "captcha":
            ev = {"action_succeeded": False, "subtask_complete": False, "problem": "captcha",
                  "reason": "The page shows a CAPTCHA / bot check. The agent will not bypass it."}
        elif act["action"] in PASSIVE:
            ev = {"action_succeeded": True, "subtask_complete": False, "reason": res.get("detail", "")}
        elif state["spec"].get("deliverable") == "action" and res.get("ok") and not obs.get("blocked") and act["action"] in (
            "goto", "new_tab", "switch_tab", "previous_tab", "close_tab", "refresh", "back", "forward", "type", "click"
        ):
            # Direct browser actions with a verified OK result don't need an extra LLM evaluation call.
            ev = {"action_succeeded": True, "subtask_complete": True, "reason": res.get("detail") or "Action completed."}
        else:
            step = state["plan"][state["cur"]]
            q = (f"Sub-task: {step['title']} - {step['description']}\nSuccess criteria: {step['success_criteria']}\n"
                 f"Action: {act['action']} {json.dumps(act['params'])}\nResult: {res.get('detail')}\n"
                 f"New page URL: {obs.get('url')}\nTitle: {obs.get('title')}\nBlock signal: {obs.get('blocked') or 'none'}\n"
                 f"Page text:\n{obs.get('text', '')[:2500]}")
            ev = await self.c.llm.json(prompts.EVALUATE, q)
            ev.setdefault("action_succeeded", True)
        await self.c.emit("evaluation", ev)
        return {"evaluation": ev, "retries": 0 if ev["action_succeeded"] else state["retries"]}

    def route_after_evaluate(self, state):
        ev = state["evaluation"]
        if not ev.get("action_succeeded") or ev.get("problem") in ("captcha", "login_wall"):
            return "recover"
        return "advance" if ev.get("subtask_complete") else "select_action"

    # Advance to next sub-task ---------------------------------------------------------------------
    async def advance(self, state):
        plan = [dict(s) for s in state["plan"]]
        plan[state["cur"]]["status"] = "done"
        cur = state["cur"] + 1
        if cur < len(plan):
            plan[cur]["status"] = "active"
        await self.c.emit("plan", {"steps": plan})
        return {"plan": plan, "cur": cur, "retries": 0, "hint": ""}

    def route_after_advance(self, state):
        return "verify" if state["cur"] >= len(state["plan"]) else "select_action"

    # 7. Recover / replan ----------------------------------------------------------------------------
    async def recover(self, state):
        ev = state["evaluation"]
        reason, problem = ev.get("reason", "unknown failure"), ev.get("problem")
        retries, plan = state["retries"] + 1, [dict(s) for s in state["plan"]]
        step = plan[state["cur"]]
        update: dict = {"retries": retries, "recoveries": state["recoveries"] + 1}
        if problem == "declined":
            hint = "The user declined that action. Do not attempt it again; find another way or give_up."
        elif problem in ("captcha", "login_wall") or "robots.txt" in reason:
            hint = (f"BLOCKED: {reason} Do not try to get past it. Navigate to a different website "
                    "or use a different search query.")
        else:
            hint = f"The last action failed or did not help: {reason} Try a different element, link, URL or search wording."
        if retries <= self.s.max_retries_per_step:
            strategy = "alternate path" if problem in ("captcha", "login_wall") else "retry"
            await self.c.emit("recovery", {"attempt": retries, "max": self.s.max_retries_per_step, "problem": problem,
                                           "reason": reason, "strategy": strategy, "subtask": step["title"]})
            return {**update, "hint": hint, "route": "select_action"}
        # retries exhausted: mark sub-task failed, replan if allowed, otherwise skip it
        step["status"] = "failed"
        failures = state["failures"] + [f"{step['title']}: {reason}"]
        update.update(plan=plan, failures=failures, retries=0)
        if state["replans"] < self.s.max_replans and state["iteration"] < self.s.max_iterations - 2:
            await self.c.emit("recovery", {"attempt": retries, "problem": problem, "reason": reason,
                                           "strategy": "replan", "subtask": step["title"]})
            return {**update, "replan_reason": f"Step '{step['title']}' failed: {reason}", "route": "plan"}
        await self.c.emit("recovery", {"attempt": retries, "problem": problem, "reason": reason,
                                       "strategy": "skip sub-task", "subtask": step["title"]})
        cur = state["cur"] + 1
        if cur < len(plan):
            plan[cur]["status"] = "active"
        await self.c.emit("plan", {"steps": plan})
        return {**update, "cur": cur, "hint": "", "route": "verify" if cur >= len(plan) else "select_action"}

    def route_after_recover(self, state):
        return state["route"]

    # 8. Verify task completion ----------------------------------------------------------------------
    async def verify(self, state):
        spec, recs = state["spec"], state["records"]
        fields = spec.get("fields") or []
        issues, missing = [], []
        coverage = None
        if fields and recs:
            filled = sum(1 for r in recs for f in fields if r.get(f) not in (None, "", "N/A"))
            coverage = round(100 * filled / (len(recs) * len(fields)))
            if coverage < 60:
                issues.append(f"Only {coverage}% of requested fields are filled.")
        target = spec.get("target_count")
        if isinstance(target, int) and target > 0 and len(recs) < target:
            missing.append(f"Collected {len(recs)} of {target} requested items.")
        if spec.get("deliverable") == "table" and not recs:
            missing.append("No data was extracted.")
        if state.get("limit_hit"):
            issues.append("Stopped at the iteration limit.")
        verdict = {"complete": False, "score": 0, "missing": [], "issues": []}
        all_done = all(s.get("status") == "done" for s in state["plan"])
        if spec.get("deliverable") == "action" and not missing and all_done and not state.get("limit_hit"):
            verdict = {"complete": True, "score": 100, "missing": [], "issues": []}
        else:
            try:
                q = (f"Objective: {spec.get('objective')}\nDeliverable: {spec.get('deliverable')}\nFields: {fields}\n"
                     f"Target count: {target}\nConstraints: {spec.get('constraints')}\n"
                     f"Plan status: {[(s['title'], s['status']) for s in state['plan']]}\n"
                     f"Records ({len(recs)}): {json.dumps(recs[:40], default=str)[:6000]}\n"
                     f"Deterministic checks: missing={missing}, issues={issues}, field_coverage={coverage}\n"
                     f"Recent actions:\n" + "\n".join(state["history"][-12:]))
                verdict = await self.c.llm.json(prompts.VERIFY, q)
            except LLMError as e:
                issues.append(f"LLM verification unavailable: {e}")
                verdict["complete"] = not missing and bool(recs or spec.get("deliverable") == "action")
        verdict["missing"] = missing + [m for m in verdict.get("missing") or [] if m not in missing]
        verdict["issues"] = issues + list(verdict.get("issues") or [])
        verdict["complete"] = bool(verdict.get("complete")) and not missing  # never trust the LLM over hard checks
        verdict["field_coverage"] = coverage
        await self.c.emit("verification", verdict)
        update = {"verification": verdict}
        if not verdict["complete"] and state["replans"] < self.s.max_replans and \
                state["iteration"] < self.s.max_iterations - 2 and not state.get("limit_hit"):
            update["replan_reason"] = "Verification found gaps: " + "; ".join(verdict["missing"] or verdict["issues"] or ["incomplete"])
            update["route"] = "plan"
        else:
            update["route"] = "finalize"
        return update

    def route_after_verify(self, state):
        return state["route"]

    # 9. Final output --------------------------------------------------------------------------------
    async def finalize(self, state):
        if state.get("auth_message"):
            msg = state["auth_message"]
            final = {
                "title": state["spec"].get("objective", "Authentication required")[:100],
                "summary": msg,
                "assistant_message": msg,
                "comparison": "",
                "findings": [],
                "limitations": [],
                "status": "waiting_auth",
                "table": {"columns": [], "rows": []},
                "sources": state.get("sources", []),
                "plan": state["plan"],
                "failures": state.get("failures", []),
                "verification": {"complete": False, "score": 0, "missing": [msg], "issues": []},
                "stats": {"iterations": state["iteration"], "recoveries": state["recoveries"],
                          "replans": state["replans"], "records": len(state.get("records", [])),
                          "duration_s": round(time.time() - self.c.started, 1)},
            }
            await self.c.emit("final", final)
            return {"final": final, "status": "waiting_auth"}

        if state.get("needs_clarification"):
            q = state.get("follow_up_question") or state.get("assistant_message") or "Could you clarify what you would like me to do?"
            final = {
                "title": state["spec"].get("objective", "Clarification needed")[:100],
                "summary": q,
                "assistant_message": state.get("assistant_message") or q,
                "follow_up_question": q,
                "comparison": "",
                "findings": [],
                "limitations": [],
                "status": "needs_clarification",
                "table": {"columns": [], "rows": []},
                "sources": [],
                "plan": [],
                "failures": [],
                "verification": {"complete": False, "score": 0, "missing": [q], "issues": []},
                "stats": {"iterations": 0, "recoveries": 0, "replans": 0, "records": 0,
                          "duration_s": round(time.time() - self.c.started, 1)},
            }
            await self.c.emit("final", final)
            return {"final": final, "status": "needs_clarification"}

        recs, fields = state["records"], state["spec"].get("fields") or []
        df = pd.DataFrame(recs)
        cols = [c for c in fields if c in df.columns] + [c for c in df.columns if c not in fields and c != "source_url"]
        if "source_url" in df.columns:
            cols.append("source_url")
        df = df[cols] if len(df) else df
        table = {"columns": list(df.columns), "rows": json.loads(df.to_json(orient="records")) if len(df) else []}
        ver = state["verification"]
        report = {"title": state["spec"].get("objective", "Task report")[:100], "summary": "", "comparison": "",
                  "findings": [], "limitations": []}
        if state["spec"].get("deliverable") == "action" and ver.get("complete"):
            report["summary"] = state["spec"].get("assistant_message") or state["spec"].get("objective") or "Completed."
        else:
            try:
                q = (f"Objective: {state['spec'].get('objective')}\nVerification: {json.dumps(ver)}\n"
                     f"Failures: {state['failures']}\nData: {json.dumps(table['rows'][:40], default=str)[:7000]}")
                report.update(await self.c.llm.json(prompts.REPORT, q))
            except LLMError:
                report["summary"] = f"Collected {len(recs)} item(s)."
        status = "completed" if ver["complete"] else ("partial" if recs else "failed")
        final = {**report, "status": status, "table": table, "sources": state["sources"],
                 "plan": state["plan"], "failures": state["failures"], "verification": ver,
                 "stats": {"iterations": state["iteration"], "recoveries": state["recoveries"],
                           "replans": state["replans"], "records": len(recs),
                           "duration_s": round(time.time() - self.c.started, 1)}}
        await self.c.emit("final", final)
        return {"final": final, "status": status}

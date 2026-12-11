"""Runs agent tasks in the background, fans events out to WebSocket subscribers, and handles approvals."""
import asyncio
import time
from dataclasses import dataclass, field
from . import db
from .agent.graph import build_graph
from .agent.nodes import AgentNodes, Context
from .browser import browser_manager
from .llm import LLMClient, LLMError
from .settings import get_settings


@dataclass
class Live:
    task: asyncio.Task | None = None
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    approval: asyncio.Future | None = None
    last_screenshot: dict | None = None
    done: bool = False


class TaskRunner:
    def __init__(self):
        self.live: dict[str, Live] = {}
        self.conversation: list[dict] = []
        self.recent_actions: list[str] = []

    def record_turn(self, role: str, text: str) -> None:
        if text and text.strip():
            self.conversation.append({"role": role, "text": text.strip(), "ts": time.time()})
            if len(self.conversation) > 40:
                del self.conversation[:-40]

    async def emit(self, tid: str, type_: str, data: dict):
        live = self.live.get(tid)
        if type_ == "screenshot":
            if live:
                live.last_screenshot = data  # screenshots are streamed but not persisted
            await browser_manager.broadcast("screenshot", data)
        else:
            db.add_event(tid, type_, data)
            if type_ in ("action", "observation"):
                await browser_manager.broadcast("browser_action", {"task_id": tid, "event": type_, **data})
                if type_ == "action" and data.get("status") in ("ok", "failed") and browser_manager.is_running:
                    await browser_manager.broadcast("tabs_updated", await browser_manager.status())
        if live:
            msg = {"ts": time.time(), "type": type_, "data": data}
            for q in live.subscribers:
                q.put_nowait(msg)

    def subscribe(self, tid: str):
        live = self.live.get(tid)
        if not live or live.done:
            return None
        q: asyncio.Queue = asyncio.Queue()
        live.subscribers.append(q)
        return q

    def unsubscribe(self, tid: str, q):
        live = self.live.get(tid)
        if live and q in live.subscribers:
            live.subscribers.remove(q)

    def start(self, tid: str, instruction: str, spec: dict | None, plan: list | None,
              conversation_history: list[dict] | None = None):
        live = Live()
        self.live[tid] = live
        hist = list(conversation_history if conversation_history is not None else self.conversation)
        live.task = asyncio.create_task(self._run(tid, instruction, spec, plan, hist))

    async def _approve(self, tid: str, description: str, details: dict, timeout: int) -> bool:
        live = self.live[tid]
        live.approval = asyncio.get_running_loop().create_future()
        db.update_task(tid, status="waiting_approval")
        await self.emit(tid, "approval_required", {"description": description, **details})
        try:
            ok = await asyncio.wait_for(live.approval, timeout)
        except asyncio.TimeoutError:
            ok = False  # no answer means no permission
        finally:
            live.approval = None
        db.update_task(tid, status="running")
        await self.emit(tid, "approval_resolved", {"approved": ok, "description": description})
        return ok

    def resolve_approval(self, tid: str, approve: bool) -> bool:
        live = self.live.get(tid)
        if live and live.approval and not live.approval.done():
            live.approval.set_result(approve)
            return True
        return False

    async def cancel(self, tid: str):
        live = self.live.get(tid)
        if live and live.task and not live.task.done():
            live.task.cancel()

    async def _run(self, tid: str, instruction: str, spec, plan, conversation_history: list[dict]):
        s = get_settings()
        started = time.time()
        await self.emit(tid, "status", {"status": "running"})
        db.update_task(tid, status="running")
        try:
            browser_manager.busy = True
            browser = await browser_manager.ensure_started(s)
            ctx = Context(settings=s, llm=LLMClient(s), browser=browser, started=started,
                          emit=lambda t, d: self.emit(tid, t, d),
                          approve=lambda desc, det: self._approve(tid, desc, det, s.approval_timeout_s))
            graph = build_graph(AgentNodes(ctx))
            tabs = await browser.list_tabs()
            init = {
                "task_id": tid,
                "instruction": instruction,
                "spec": spec or {},
                "plan": plan or [],
                "tabs": tabs,
                "active_tab_id": browser.active_tab_id,
                "conversation_history": conversation_history,
                "recent_actions": list(self.recent_actions[-8:]),
            }
            final_state = await asyncio.wait_for(
                graph.ainvoke(init, {"recursion_limit": s.max_iterations * 10 + 60}), s.task_timeout_s)
            final = final_state["final"]
            if final_state.get("history"):
                self.recent_actions = (self.recent_actions + final_state["history"])[-12:]
            db.update_task(tid, status=final["status"], result=final, plan=final["plan"],
                           objective=final_state["spec"].get("objective", ""), finished_at=time.time())
            self.record_turn("assistant", final.get("assistant_message") or final.get("summary") or "")
            await browser_manager.broadcast_state("tabs_updated")
            await self.emit(tid, "done", {"status": final["status"]})
        except asyncio.CancelledError:
            db.update_task(tid, status="cancelled", finished_at=time.time())
            await self.emit(tid, "done", {"status": "cancelled"})
        except asyncio.TimeoutError:
            await self._fail(tid, f"Task exceeded the {s.task_timeout_s}s time limit.")
        except LLMError as e:
            await self._fail(tid, f"LLM error: {e}")
        except Exception as e:  # noqa: BLE001 - surface any crash to the user instead of hanging
            await self._fail(tid, f"{type(e).__name__}: {e}")
        finally:
            browser_manager.busy = False
            # Keep the persistent browser session open across consecutive instructions.
            self.live[tid].done = True
            for q in self.live[tid].subscribers:
                q.put_nowait(None)  # close signal

    async def _fail(self, tid: str, message: str):
        db.update_task(tid, status="failed", error=message, finished_at=time.time())
        self.record_turn("assistant", message)
        await self.emit(tid, "error", {"message": message})
        await self.emit(tid, "done", {"status": "failed"})


runner = TaskRunner()

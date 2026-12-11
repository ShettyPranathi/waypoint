"""FastAPI application: REST API, WebSocket stream, exports."""
import asyncio
import base64
import binascii
import time
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from . import db, reports
from .agent import planner
from .browser import browser_manager
from .llm import LLMClient, LLMError
from .runner import runner
from .settings import get_settings, public_settings, save_settings

app = FastAPI(title="Agentic Browser")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


class InterpretIn(BaseModel):
    instruction: str
    conversation_history: list[dict] | None = None


class TaskIn(BaseModel):
    instruction: str
    spec: dict | None = None   # interpreted objective, as shown to (and accepted by) the user
    plan: list[dict] | None = None


class ApprovalIn(BaseModel):
    approve: bool


class TabCreateIn(BaseModel):
    url: str | None = None


class TabNavigateIn(BaseModel):
    url: str


class BrowserNavIn(BaseModel):
    action: str  # back | forward | refresh | home


class BrowserInteractIn(BaseModel):
    kind: str    # click | wheel | type | press
    x: float | None = None
    y: float | None = None
    delta_y: float | None = None
    text: str | None = None
    key: str | None = None


class TranscribeIn(BaseModel):
    audio_base64: str
    mime_type: str = "audio/webm"


ALLOWED_AUDIO_TYPES = {
    "audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/mp3",
    "audio/wav", "audio/x-wav", "audio/aac", "audio/flac",
}


@app.get("/api/health")
def health():
    return {"ok": True, "llm_configured": bool(get_settings().llm_api_key)}


@app.get("/api/llm/test")
async def test_llm_connection():
    """Safely test connectivity to the configured LLM provider without exposing any API key."""
    s = get_settings()
    if not s.llm_api_key:
        return {"ok": False, "provider": s.llm_provider, "model": s.llm_model,
                "error": "No LLM API key configured."}
    try:
        await asyncio.wait_for(
            LLMClient(s).json("Reply with a single JSON object.", 'Return {"ok": true}'),
            timeout=45,
        )
        return {"ok": True, "provider": s.llm_provider, "model": s.llm_model}
    except asyncio.TimeoutError:
        return {"ok": False, "provider": s.llm_provider, "model": s.llm_model,
                "error": "Connection timed out."}
    except LLMError as e:
        msg = str(e).replace(s.llm_api_key, "[REDACTED]")
        return {"ok": False, "provider": s.llm_provider, "model": s.llm_model, "error": msg}


@app.post("/api/interpret")
async def interpret(body: InterpretIn):
    """Show the user how the instruction was understood before anything runs."""
    instr = body.instruction.strip()
    if not instr:
        raise HTTPException(400, "Instruction is empty.")
    st = await browser_manager.status()
    obs = await browser_manager.session.observe() if browser_manager.is_running and browser_manager.session else None
    history = body.conversation_history if body.conversation_history is not None else list(runner.conversation)
    try:
        data = await planner.interpret(
            LLMClient(get_settings()),
            instr,
            conversation_history=history,
            tabs=st["tabs"],
            active_observation=obs,
            recent_actions=runner.recent_actions,
        )
    except LLMError as e:
        raise HTTPException(502, str(e))
    plan = data.pop("steps")
    runner.record_turn("user", instr)
    runner.record_turn("assistant", data.get("assistant_message") or data.get("follow_up_question") or data.get("objective", ""))
    return {
        "spec": data,
        "plan": plan,
        "acknowledgement": data.get("acknowledgement", ""),
        "needs_clarification": bool(data.get("needs_clarification")),
        "follow_up_question": data.get("follow_up_question", ""),
        "assistant_message": data.get("assistant_message", ""),
        "tabs": st["tabs"],
        "active_tab_id": st["active_tab_id"],
    }


@app.get("/api/conversation")
def get_conversation():
    return {"messages": list(runner.conversation)}


@app.post("/api/conversation/clear")
def clear_conversation():
    runner.conversation.clear()
    runner.recent_actions.clear()
    return {"ok": True, "messages": []}


@app.post("/api/transcribe")
async def transcribe(body: TranscribeIn):
    """Transcribe recorded audio (MediaRecorder fallback) via the configured LLM provider."""
    raw_b64 = body.audio_base64.strip()
    if raw_b64.startswith("data:") and "," in raw_b64:
        raw_b64 = raw_b64.split(",", 1)[1]
    if not raw_b64:
        raise HTTPException(400, "Audio recording is empty.")
    clean_mime = body.mime_type.split(";")[0].strip().lower()
    if clean_mime not in ALLOWED_AUDIO_TYPES:
        raise HTTPException(415, f"Unsupported audio format: {clean_mime}")
    try:
        audio_bytes = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "Invalid base64 audio payload.")
    if len(audio_bytes) < 64:
        raise HTTPException(400, "Audio recording is empty or too short.")
    if len(audio_bytes) > 10 * 1024 * 1024:
        raise HTTPException(413, "Audio recording exceeds the 10 MB limit.")
    try:
        text = await asyncio.wait_for(
            LLMClient(get_settings()).transcribe_audio(audio_bytes, clean_mime), timeout=45
        )
    except asyncio.TimeoutError:
        raise HTTPException(504, "Audio transcription timed out.")
    except LLMError as e:
        raise HTTPException(502, str(e))
    return {"text": text, "mime_type": clean_mime, "bytes": len(audio_bytes)}


@app.post("/api/tasks")
async def create_task(body: TaskIn):
    if not get_settings().llm_api_key:
        raise HTTPException(400, "No LLM API key configured. Open Settings to add one.")
    instr = body.instruction.strip()
    prior_history = list(runner.conversation)
    if body.spec is None:
        runner.record_turn("user", instr)
    tid = db.create_task(instr, (body.spec or {}).get("objective", ""))
    runner.start(tid, instr, body.spec, body.plan, conversation_history=prior_history)
    return db.get_task(tid)


@app.get("/api/tasks")
def list_tasks():
    return db.list_tasks()


@app.get("/api/tasks/{tid}")
def get_task(tid: str):
    t = db.get_task(tid)
    if not t:
        raise HTTPException(404, "Task not found")
    return t


@app.get("/api/tasks/{tid}/events")
def get_events(tid: str):
    return db.get_events(tid)


@app.post("/api/tasks/{tid}/cancel")
async def cancel(tid: str):
    await runner.cancel(tid)
    return {"ok": True}


@app.post("/api/tasks/{tid}/approval")
def approval(tid: str, body: ApprovalIn):
    if not runner.resolve_approval(tid, body.approve):
        raise HTTPException(409, "No approval is pending for this task.")
    return {"ok": True}


@app.get("/api/tasks/{tid}/export")
def export(tid: str, format: str = "csv"):
    t = db.get_task(tid)
    if not t or not t.get("result"):
        raise HTTPException(404, "No report available for this task.")
    if format == "pdf":
        return Response(reports.to_pdf(t), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="report-{tid}.pdf"'})
    return Response(reports.to_csv(t["result"]), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="report-{tid}.csv"'})


@app.get("/api/stats")
def stats():
    return db.stats()


@app.get("/api/settings")
def read_settings():
    return public_settings()


@app.put("/api/settings")
def write_settings(patch: dict):
    try:
        save_settings(patch)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, str(e))
    return public_settings()


@app.websocket("/ws/tasks/{tid}")
async def ws_task(ws: WebSocket, tid: str):
    """Replay stored events, then stream live ones until the task ends."""
    await ws.accept()
    q = runner.subscribe(tid)  # subscribe first so no event is missed during replay
    try:
        for ev in db.get_events(tid):
            await ws.send_json(ev)
        live = runner.live.get(tid)
        if live and live.last_screenshot:
            await ws.send_json({"type": "screenshot", "data": live.last_screenshot})
        if q is None:
            await ws.send_json({"type": "closed", "data": {}})
            return
        while True:
            msg = await q.get()
            if msg is None:
                await ws.send_json({"type": "closed", "data": {}})
                return
            await ws.send_json(msg)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        runner.unsubscribe(tid, q)


@app.get("/api/browser/status")
async def browser_status():
    return await browser_manager.status()


@app.post("/api/browser/start")
async def browser_start():
    session = await browser_manager.ensure_started(get_settings())
    if session.url in ("", "about:blank") and session.page:
        try:
            await session.page.goto("https://www.google.com/")
            await session._settle()
            await browser_manager.broadcast_state("tabs_updated", "Loaded Google")
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, **(await browser_manager.status())}


@app.post("/api/browser/stop")
async def browser_stop():
    await browser_manager.stop()
    return {"ok": True, "running": False, "active_tab_id": None, "tabs": []}


@app.get("/api/browser/tabs")
async def browser_tabs():
    st = await browser_manager.status()
    return {"active_tab_id": st["active_tab_id"], "tabs": st["tabs"]}


@app.post("/api/browser/tabs")
async def browser_new_tab(body: TabCreateIn):
    session = await browser_manager.ensure_started(get_settings())
    res = await session.new_tab(body.url)
    await browser_manager.broadcast_state("tabs_updated", res.get("detail") or res.get("error"))
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "Failed to open tab"))
    return res


@app.post("/api/browser/tabs/{tab_id}/activate")
async def browser_activate_tab(tab_id: str):
    if not browser_manager.is_running:
        raise HTTPException(409, "Browser session is not running")
    res = await browser_manager.session.switch_tab(tab_id)
    await browser_manager.broadcast_state("tabs_updated", res.get("detail") or res.get("error"))
    if not res.get("ok"):
        raise HTTPException(404, res.get("error", "Tab not found"))
    return res


@app.delete("/api/browser/tabs/{tab_id}")
async def browser_close_tab(tab_id: str):
    if not browser_manager.is_running:
        raise HTTPException(409, "Browser session is not running")
    res = await browser_manager.session.close_tab(tab_id)
    await browser_manager.broadcast_state("tabs_updated", res.get("detail") or res.get("error"))
    if not res.get("ok"):
        raise HTTPException(404, res.get("error", "Tab not found"))
    return res


@app.post("/api/browser/tabs/{tab_id}/navigate")
async def browser_navigate_tab(tab_id: str, body: TabNavigateIn):
    session = await browser_manager.ensure_started(get_settings())
    sw = await session.switch_tab(tab_id)
    if not sw.get("ok"):
        raise HTTPException(404, sw.get("error", "Tab not found"))
    res = await session.act("goto", {"url": body.url})
    await browser_manager.broadcast_state("browser_action", res.get("detail") or res.get("error"))
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "Navigation failed"))
    return {**res, **(await browser_manager.status())}


@app.get("/api/browser/screenshot")
async def browser_screenshot():
    if not browser_manager.is_running:
        raise HTTPException(409, "Browser session is not running")
    shot = await browser_manager.capture_screenshot()
    if not shot:
        raise HTTPException(500, "Failed to capture screenshot")
    return shot


@app.post("/api/browser/nav")
async def browser_nav(body: BrowserNavIn):
    session = await browser_manager.ensure_started(get_settings())
    act = body.action.lower()
    if act == "home":
        res = await session.act("goto", {"url": "https://www.google.com/"})
    elif act in ("back", "forward", "refresh"):
        res = await session.act(act, {})
    else:
        raise HTTPException(400, f"Unsupported nav action: {body.action}")
    await browser_manager.broadcast_state("browser_action", res.get("detail") or res.get("error"))
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "Navigation failed"))
    return {**res, **(await browser_manager.status())}


@app.post("/api/browser/interact")
async def browser_interact(body: BrowserInteractIn):
    if not browser_manager.is_running or not browser_manager.session or not browser_manager.session.page:
        raise HTTPException(409, "Browser session is not running")
    p = browser_manager.session.page
    try:
        if body.kind == "click" and body.x is not None and body.y is not None:
            await p.mouse.click(body.x, body.y)
            await browser_manager.session._settle()
        elif body.kind == "wheel" and body.delta_y is not None:
            await p.mouse.wheel(0, body.delta_y)
        elif body.kind == "type" and body.text:
            await p.keyboard.type(body.text)
        elif body.kind == "press" and body.key:
            await p.keyboard.press(body.key)
            await browser_manager.session._settle()
        else:
            raise HTTPException(400, "Invalid interaction payload")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    await browser_manager.broadcast_state("browser_action", f"Manual {body.kind}")
    return {"ok": True, **(await browser_manager.status())}


@app.websocket("/ws/browser")
async def ws_browser(ws: WebSocket):
    """Stream live browser status, tab changes, actions, and screenshots."""
    await ws.accept()
    q = browser_manager.subscribe()
    try:
        st = await browser_manager.status()
        await ws.send_json({"type": "browser_state", "data": st})
        shot = await browser_manager.capture_screenshot()
        if shot:
            await ws.send_json({"type": "screenshot", "data": shot})
        while True:
            msg = await q.get()
            await ws.send_json(msg)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        browser_manager.unsubscribe(q)

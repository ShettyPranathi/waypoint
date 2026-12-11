# Waypoint: An Agentic AI System for Autonomous Web Browser Automation

Give the agent an instruction in plain English. It interprets the goal, plans, drives a real Chromium browser,
extracts data, recovers from problems, verifies its own result and produces a report (CSV / PDF).

```
React UI ──REST/WebSocket──> FastAPI ──> LangGraph agent loop ──> Playwright ──> web
                                │   understand → plan → select action → execute → observe
                                │   → evaluate → (recover / replan) → verify → finalize
                              SQLite (tasks, events, settings)      LLM: Gemini / OpenAI-compatible / Anthropic
```

## Run it

**Backend** (Python 3.10+)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env                                    # optional: put your LLM_API_KEY here
uvicorn app.main:app --port 8000                        # Windows: do NOT use --reload (breaks Playwright subprocesses)
```
**Frontend** (Node 18+)
```bash
cd frontend && npm install && npm run dev               # http://localhost:5173 (proxies /api and /ws to :8000)
```
Open the app, go to **Settings**, add your API key (a Gemini key from Google AI Studio works with the defaults), then start a task.
Untick *Run headless* in Settings to watch the real browser window.

## Where each requirement lives

| Module | File |
|---|---|
| 1 Natural-language input, objective shown before running | `frontend/src/components/Workspace.tsx`, `POST /api/interpret` |
| 2 Planning, subtask tracking | `backend/app/agent/planner.py`, `nodes.py` (`plan`, `advance`) |
| 3 Browser automation | `backend/app/browser.py` |
| 4 Decision making (observe, then choose action) | `nodes.py` `select_action`, `prompts.py` |
| 5 Error handling, retries, replanning | `nodes.py` `recover`, limits in Settings |
| 6 Verification | `browser.py` (typed value read back), `nodes.py` `evaluate` + `verify` |
| 7 Reports, CSV/PDF | `nodes.py` `finalize`, `reports.py` |
| 8 Live dashboard | `runner.py` + `main.py` WebSocket, `useTaskStream.ts`, `TaskView.tsx` |
| LangGraph workflow | `backend/app/agent/graph.py` |

## How the agent stays honest and safe
- **Success is verified, not assumed.** A failed action, a CAPTCHA, a missing element or an unchecked result never counts as done.
  Final verification compares collected data with the target count and requested fields; the LLM verdict cannot override failed hard checks.
- **Approval gate.** Clicks that look like submit / send / buy / book / delete, Enter in non-search fields, and anything the model flags
  as sensitive pause the run and show Approve / Decline. No answer within the timeout counts as a decline.
- **Hard refusals.** The agent never types into password, card or OTP fields, never bypasses CAPTCHAs or logins (it reports them and
  tries another site), blocks `file://`, localhost and private IPs, and obeys `robots.txt` (configurable).
- **Bounded loop.** Max actions, retries per step, replans, and per-action / per-task timeouts are configurable.
- API keys stay on the backend; the settings endpoint only reports whether a key is set.

## Tests
`PYTHONPATH=backend python backend/tests/test_graph_mock.py` runs the whole LangGraph loop with a scripted LLM and a fake browser
(approval gate, recovery from a missing element, extraction, verification, finalize). No network or API key needed.

## Known limits
- Results depend on the LLM and on sites that permit automation. Search uses DuckDuckGo HTML by default (change it in Settings).
- Extraction reads visible page text (first ~6000 characters per page by default); long listings need scrolling and several extract steps.
- Screenshots are streamed live but not stored; events and reports are stored in `backend/data/agent.db`.

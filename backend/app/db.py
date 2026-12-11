"""SQLite persistence: tasks, events and settings."""
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

DB_PATH = Path(os.getenv("AGENT_DB", Path(__file__).resolve().parent.parent / "data" / "agent.db"))
_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tasks(
              id TEXT PRIMARY KEY, instruction TEXT, objective TEXT, status TEXT,
              created_at REAL, finished_at REAL, plan TEXT, result TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, ts REAL, type TEXT, data TEXT);
            CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id, id);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
            """
        )
        # A server restart leaves no live browser behind, so unfinished tasks are marked as interrupted.
        _conn.execute("UPDATE tasks SET status='failed', error='Server restarted during execution' "
                      "WHERE status IN ('running','waiting_approval','queued')")
        _conn.commit()
    return _conn


def _row(r):
    if r is None:
        return None
    d = dict(r)
    for k in ("plan", "result"):
        d[k] = json.loads(d[k]) if d.get(k) else None
    return d


def create_task(instruction: str, objective: str = "") -> str:
    tid = uuid.uuid4().hex[:12]
    with _lock:
        conn().execute("INSERT INTO tasks(id,instruction,objective,status,created_at) VALUES(?,?,?,?,?)",
                       (tid, instruction, objective, "queued", time.time()))
        conn().commit()
    return tid


def update_task(tid: str, **fields) -> None:
    for k in ("plan", "result"):
        if k in fields and fields[k] is not None:
            fields[k] = json.dumps(fields[k])
    cols = ", ".join(f"{k}=?" for k in fields)
    with _lock:
        conn().execute(f"UPDATE tasks SET {cols} WHERE id=?", (*fields.values(), tid))
        conn().commit()


def get_task(tid: str):
    with _lock:
        return _row(conn().execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone())


def list_tasks(limit: int = 50):
    with _lock:
        rows = conn().execute("SELECT id,instruction,objective,status,created_at,finished_at FROM tasks "
                              "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def add_event(tid: str, type_: str, data: dict) -> None:
    with _lock:
        conn().execute("INSERT INTO events(task_id,ts,type,data) VALUES(?,?,?,?)",
                       (tid, time.time(), type_, json.dumps(data, default=str)))
        conn().commit()


def get_events(tid: str):
    with _lock:
        rows = conn().execute("SELECT ts,type,data FROM events WHERE task_id=? ORDER BY id", (tid,)).fetchall()
    return [{"ts": r["ts"], "type": r["type"], "data": json.loads(r["data"])} for r in rows]


def stats() -> dict:
    with _lock:
        rows = conn().execute("SELECT status, COUNT(*) c FROM tasks GROUP BY status").fetchall()
    by = {r["status"]: r["c"] for r in rows}
    return {"total": sum(by.values()), "completed": by.get("completed", 0) + by.get("partial", 0),
            "failed": by.get("failed", 0), "running": by.get("running", 0) + by.get("waiting_approval", 0),
            "by_status": by}


def get_all_settings() -> dict:
    with _lock:
        rows = conn().execute("SELECT key,value FROM settings").fetchall()
    return {r["key"]: json.loads(r["value"]) for r in rows}


def set_settings(values: dict) -> None:
    with _lock:
        for k, v in values.items():
            conn().execute("INSERT INTO settings(key,value) VALUES(?,?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))
        conn().commit()

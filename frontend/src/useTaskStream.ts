import { useEffect, useReducer } from "react";
import type { Approval, FeedItem, Result, Spec, Status, Step } from "./types";

export interface Live {
  status: Status; spec: Spec | null; plan: Step[]; url: string; title: string; screenshot: string | null;
  iteration: number; maxIter: number; thought: string; subtask: string; feed: FeedItem[]; recoveries: number;
  records: number; approval: Approval | null; final: Result | null; error: string | null; replans: number;
  acknowledgement: string; authMessage: string | null; lastActionTitle: string;
}
const initial: Live = { status: "queued", spec: null, plan: [], url: "", title: "", screenshot: null, iteration: 0, maxIter: 0, thought: "",
  subtask: "", feed: [], recoveries: 0, records: 0, approval: null, final: null, error: null, replans: 0,
  acknowledgement: "", authMessage: null, lastActionTitle: "" };

interface Ev { type: string; data: any; ts?: number }  // eslint-disable-line @typescript-eslint/no-explicit-any
let seq = 0;
const item = (kind: string, title: string, tone: FeedItem["tone"], detail?: string, ts?: number): FeedItem =>
  ({ id: ++seq, kind, title, detail, tone, ts: ts ?? Date.now() / 1000 });

function reduce(s: Live, ev: Ev | { type: "reset" }): Live {
  if (ev.type === "reset") return initial;
  const { data: d, ts } = ev as Ev;
  const push = (f: FeedItem) => [...s.feed.slice(-299), f];
  switch (ev.type) {
    case "status": return { ...s, status: d.status };
    case "objective": return { ...s, spec: d };
    case "acknowledgement": return { ...s, acknowledgement: d.text || "" };
    case "plan": return { ...s, plan: d.steps };
    case "step": return { ...s, iteration: d.iteration, maxIter: d.max, thought: d.thought, subtask: d.subtask,
      lastActionTitle: `${d.action}`,
      feed: push(item("step", `Step ${d.iteration}: ${d.action}`, "info", d.thought, ts)) };
    case "action": return d.status === "running" ? s : { ...s,
      feed: push(item("action", `${d.action} ${d.status === "ok" ? "succeeded" : "failed"}`, d.status === "ok" ? "ok" : "bad", d.detail, ts)) };
    case "observation": return { ...s, url: d.url, title: d.title,
      feed: d.blocked ? push(item("block", `Page blocked: ${d.blocked}`, "warn", d.url, ts)) : d.dismissed_overlay ? push(item("overlay", `Dismissed pop-up “${d.dismissed_overlay}”`, "info", undefined, ts)) : s.feed };
    case "screenshot": return { ...s, screenshot: d.image, url: d.url || s.url };
    case "evaluation": return { ...s, feed: push(item("eval", d.action_succeeded ? "Checked result" : "Check failed", d.action_succeeded ? "ok" : "bad", d.reason, ts)) };
    case "recovery": return { ...s, recoveries: s.recoveries + 1,
      feed: push(item("recovery", `Recovery (${d.strategy})`, "warn", d.reason, ts)) };
    case "replan": return { ...s, replans: s.replans + 1, feed: push(item("replan", "Plan revised", "warn", d.reason, ts)) };
    case "records": return { ...s, records: d.count };
    case "approval_required": return { ...s, status: "waiting_approval", approval: d, feed: push(item("approval", "Approval needed", "warn", d.description, ts)) };
    case "approval_resolved": return { ...s, status: "running", approval: null, feed: push(item("approval", d.approved ? "You approved the action" : "You declined the action", d.approved ? "ok" : "bad", d.description, ts)) };
    case "clarification_required": return { ...s, status: "needs_clarification", feed: push(item("clarify", "Clarification needed", "warn", d.question, ts)) };
    case "auth_required": return { ...s, status: "waiting_auth", authMessage: d.message, feed: push(item("auth", "Authentication required", "warn", d.message, ts)) };
    case "verification": return { ...s, feed: push(item("verify", d.complete ? "Verification passed" : "Verification found gaps", d.complete ? "ok" : "warn", [...(d.missing || []), ...(d.issues || [])].join(" · ") || undefined, ts)) };
    case "limit": return { ...s, feed: push(item("limit", "Limit reached", "warn", d.message, ts)) };
    case "final": return { ...s, final: d, status: d.status };
    case "error": return { ...s, error: d.message, feed: push(item("error", "Task failed", "bad", d.message, ts)) };
    case "done": return { ...s, status: d.status };
    default: return s;
  }
}

/** Replays stored events and then follows live ones over a WebSocket. */
export function useTaskStream(id: string | null): Live {
  const [state, dispatch] = useReducer(reduce, initial);
  useEffect(() => {
    dispatch({ type: "reset" });
    if (!id) return;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/tasks/${id}`);
    ws.onmessage = (m) => { const ev = JSON.parse(m.data); if (ev.type !== "closed") dispatch(ev); };
    return () => ws.close();
  }, [id]);
  return state;
}

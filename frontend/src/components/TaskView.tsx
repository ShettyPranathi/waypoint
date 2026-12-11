import { useEffect, useState } from "react";
import { api } from "../api";
import { useTaskStream } from "../useTaskStream";
import type { Result, TaskDetail } from "../types";
import { StatusBadge, isActive } from "./ui";
import Results from "./Results";

const STEP_STYLE = { pending: "border-line text-mute", active: "border-azure bg-azure/10 text-ink", done: "border-ok/50 text-ink", failed: "border-bad/50 text-ink" };
const STEP_ICON = { pending: "○", active: "◐", done: "✓", failed: "✕" };
const TONE = { info: "bg-mute", ok: "bg-ok", bad: "bg-bad", warn: "bg-warn" };

export default function TaskView({ id }: { id: string }) {
  const live = useTaskStream(id);
  const [task, setTask] = useState<TaskDetail | null>(null);
  const [tab, setTab] = useState<"run" | "results">("run");
  const [approvalErr, setApprovalErr] = useState("");

  useEffect(() => { setTab("run"); api.task(id).then(setTask).catch(() => {}); }, [id]);
  useEffect(() => { if (!isActive(live.status)) api.task(id).then(setTask).catch(() => {}); }, [live.status, id]);

  const status = isActive(live.status) || !task ? live.status : task.status;
  const result: Result | null = live.final ?? task?.result ?? null;
  const plan = live.plan.length ? live.plan : (result?.plan ?? []);
  const instruction = task?.instruction ?? "";
  useEffect(() => { if (result && !isActive(status)) setTab("results"); }, [result ? "has" : "none", status]); // eslint-disable-line react-hooks/exhaustive-deps

  const decide = async (ok: boolean) => { setApprovalErr(""); try { await api.approve(id, ok); } catch (e) { setApprovalErr((e as Error).message); } };
  const pct = live.maxIter ? Math.min(100, Math.round((100 * plan.filter((s) => s.status === "done").length) / Math.max(plan.length, 1))) : 0;

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-6 py-4">
        <div className="min-w-0 max-w-3xl">
          <div className="flex items-center gap-3"><StatusBadge status={status} /></div>
          <h1 className="mt-2 text-lg font-semibold leading-snug">{live.spec?.objective || task?.objective || instruction}</h1>
        </div>
        <div className="flex items-center gap-2">
          <div role="tablist" className="flex rounded-md border border-line p-0.5 text-sm">
            {(["run", "results"] as const).map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} disabled={t === "results" && !result}
                className={`rounded px-3 py-1.5 disabled:opacity-40 ${tab === t ? "bg-raised text-ink" : "text-mute"}`}>{t === "run" ? "Execution" : "Results"}</button>))}
          </div>
          {isActive(status) && <button className="btn-danger" onClick={() => api.cancel(id)}>Stop</button>}
        </div>
      </header>

      {live.approval && (
        <div role="alertdialog" aria-labelledby="ap-title" className="border-b border-warn/40 bg-warn/10 px-6 py-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div><div id="ap-title" className="font-semibold text-warn">Approval needed before the agent continues</div>
              <div className="mt-1 text-sm">{live.approval.description}</div><div className="text-sm text-mute">{live.approval.reason}</div>
              {approvalErr && <div className="text-sm text-bad">{approvalErr}</div>}</div>
            <div className="flex gap-2"><button className="btn-ghost" onClick={() => decide(false)}>Decline</button><button className="btn-primary" onClick={() => decide(true)}>Approve action</button></div>
          </div>
        </div>)}

      {tab === "results" && result ? (
        <div className="min-h-0 flex-1 overflow-y-auto scroll-thin"><Results id={id} instruction={instruction} result={result} /></div>
      ) : (
        <div className="grid min-h-0 flex-1 gap-4 overflow-y-auto p-4 scroll-thin lg:grid-cols-[320px_1fr] lg:overflow-hidden">
          <aside className="card flex min-h-0 flex-col overflow-hidden">
            <div className="border-b border-line p-4">
              <h2 className="text-sm font-semibold">Execution plan</h2>
              <div className="mt-3 h-1.5 overflow-hidden rounded bg-raised" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Plan progress">
                <div className="h-full bg-accent transition-all" style={{ width: `${pct}%` }} /></div>
              <div className="mt-2 flex justify-between text-xs text-mute"><span>{plan.filter((s) => s.status === "done").length} of {plan.length} steps done</span>
                <span>{live.iteration}/{live.maxIter || "–"} actions</span></div>
            </div>
            <ol className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3 scroll-thin">
              {plan.length === 0 && <li className="p-2 text-sm text-mute">Waiting for the plan…</li>}
              {plan.map((s) => (
                <li key={s.id} className={`rounded-md border p-3 text-sm ${STEP_STYLE[s.status]}`}>
                  <div className="flex gap-2"><span aria-hidden>{STEP_ICON[s.status]}</span><span className="font-medium">{s.title}</span></div>
                  {s.attempts > 1 && <div className="mt-1 pl-6 text-xs text-mute">{s.attempts} attempts</div>}
                </li>))}
            </ol>
            <dl className="grid grid-cols-3 gap-2 border-t border-line p-3 text-center text-xs">
              <div><dt className="text-mute">Records</dt><dd className="text-base font-semibold tabular-nums">{live.records}</dd></div>
              <div><dt className="text-mute">Recoveries</dt><dd className="text-base font-semibold tabular-nums">{live.recoveries}</dd></div>
              <div><dt className="text-mute">Replans</dt><dd className="text-base font-semibold tabular-nums">{live.replans}</dd></div>
            </dl>
          </aside>

          <div className="grid min-h-0 gap-4 lg:grid-rows-[minmax(0,1.2fr)_minmax(0,1fr)]">
            <section className="card flex min-h-[260px] flex-col overflow-hidden">
              <div className="flex items-center gap-2 border-b border-line px-3 py-2">
                <span className="h-2.5 w-2.5 rounded-full bg-bad/70" /><span className="h-2.5 w-2.5 rounded-full bg-warn/70" /><span className="h-2.5 w-2.5 rounded-full bg-ok/70" />
                <div className="ml-2 min-w-0 flex-1 truncate rounded bg-base px-3 py-1 font-mono text-xs text-mute" title={live.url}>{live.url || "about:blank"}</div>
              </div>
              <div className="flex min-h-0 flex-1 items-center justify-center bg-base">
                {live.screenshot ? <img alt={`Live view of ${live.title || live.url}`} src={`data:image/jpeg;base64,${live.screenshot}`} className="max-h-full max-w-full object-contain" />
                  : <p className="text-sm text-mute">{isActive(status) ? "Browser is starting…" : "No browser view for this run."}</p>}
              </div>
              {live.thought && isActive(status) && <div className="border-t border-line px-4 py-2 text-sm"><span className="text-mute">Now: </span>{live.subtask} <span className="text-mute">· {live.thought}</span></div>}
            </section>

            <section className="card flex min-h-[220px] flex-col overflow-hidden">
              <h2 className="border-b border-line px-4 py-2.5 text-sm font-semibold">Activity</h2>
              <FeedList items={live.feed} />
              {live.error && <div role="alert" className="border-t border-bad/40 bg-bad/10 px-4 py-2 text-sm text-bad">{live.error}</div>}
            </section>
          </div>
        </div>)}
    </div>
  );
}

function FeedList({ items }: { items: ReturnType<typeof useTaskStream>["feed"] }) {
  useEffect(() => { const el = document.getElementById("feed-end"); el?.scrollIntoView({ block: "nearest" }); }, [items.length]);
  return (
    <ul className="min-h-0 flex-1 space-y-2.5 overflow-y-auto p-4 scroll-thin" aria-live="polite">
      {items.length === 0 && <li className="text-sm text-mute">Actions will appear here as the agent works.</li>}
      {items.map((f) => (
        <li key={f.id} className="flex gap-3 text-sm">
          <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${TONE[f.tone]}`} />
          <div className="min-w-0"><div className="font-medium">{f.title}</div>{f.detail && <div className="break-words text-mute">{f.detail}</div>}</div>
        </li>))}
      <li id="feed-end" />
    </ul>
  );
}

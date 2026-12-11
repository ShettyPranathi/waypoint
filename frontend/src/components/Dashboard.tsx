import { useEffect, useState } from "react";
import { api } from "../api";
import type { Stats, TaskSummary } from "../types";
import { StatusBadge, timeAgo } from "./ui";

const EXAMPLES = [
  "Find five Python developer internships in Bengaluru, check their eligibility criteria, compare the opportunities, and generate a report.",
  "Compare the top three open-source vector databases: license, latest release, and main features.",
];

export default function Dashboard({ go, onDraft }: { go: (h: string) => void; onDraft: (t: string) => void }) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  const [text, setText] = useState("");
  useEffect(() => {
    const load = () => { api.stats().then(setStats).catch(() => {}); api.tasks().then(setTasks).catch(() => {}); };
    load(); const t = setInterval(load, 5000); return () => clearInterval(t);
  }, []);
  const start = () => { onDraft(text); go("#/new"); };
  const cards: [string, number | undefined, string][] = [["Total tasks", stats?.total, "text-ink"], ["Completed", stats?.completed, "text-ok"],
    ["Failed", stats?.failed, "text-bad"], ["Running now", stats?.running, "text-azure"]];

  return (
    <div className="mx-auto max-w-5xl space-y-8 p-6 lg:p-10">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div><h1 className="text-2xl font-bold">What should the agent do?</h1>
          <p className="mt-1 text-sm text-mute">Describe the outcome in plain English. The agent plans, browses and checks its own work.</p></div>
        <button className="btn-primary" onClick={() => { onDraft(""); go("#/new"); }}>New task</button>
      </header>

      <section className="card p-4">
        <label htmlFor="quick" className="label">Task instruction</label>
        <textarea id="quick" className="input min-h-[96px] resize-y" value={text} onChange={(e) => setText(e.target.value)}
          placeholder={EXAMPLES[0]} />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">{EXAMPLES.map((ex, i) => (
            <button key={i} className="rounded-md border border-line px-2.5 py-1 text-xs text-mute hover:text-ink" onClick={() => setText(ex)}>Example {i + 1}</button>))}</div>
          <button className="btn-primary" disabled={text.trim().length < 8} onClick={start}>Review plan</button>
        </div>
      </section>

      <section className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {cards.map(([label, value, color]) => (
          <div key={label} className="card p-4"><div className="text-sm text-mute">{label}</div>
            <div className={`mt-1 text-3xl font-bold tabular-nums ${color}`}>{value ?? "–"}</div></div>))}
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Recent tasks</h2>
        {tasks.length === 0 ? (
          <div className="card p-8 text-center text-sm text-mute">No tasks yet. Write an instruction above to run your first automation.</div>
        ) : (
          <ul className="card divide-y divide-line">
            {tasks.slice(0, 12).map((t) => (
              <li key={t.id}>
                <button className="flex w-full items-center justify-between gap-4 px-4 py-3 text-left hover:bg-raised" onClick={() => go(`#/task/${t.id}`)}>
                  <div className="min-w-0"><div className="truncate text-sm font-medium">{t.objective || t.instruction}</div>
                    <div className="mt-0.5 text-xs text-mute">{timeAgo(t.created_at)}</div></div>
                  <StatusBadge status={t.status} />
                </button>
              </li>))}
          </ul>
        )}
      </section>
    </div>
  );
}

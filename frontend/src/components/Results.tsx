import { api } from "../api";
import type { Result } from "../types";

const isUrl = (v: unknown): v is string => typeof v === "string" && /^https?:\/\//.test(v);

export default function Results({ id, instruction, result: r }: { id: string; instruction: string; result: Result }) {
  const stats: [string, string | number][] = [["Records", r.stats.records], ["Actions", r.stats.iterations], ["Recoveries", r.stats.recoveries],
    ["Duration", `${r.stats.duration_s}s`], ["Verification", r.verification.score != null ? `${r.verification.score}/100` : "–"]];
  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-3xl"><h2 className="text-xl font-bold">{r.title}</h2><p className="mt-1 text-sm text-mute">{instruction}</p></div>
        <div className="flex gap-2">
          <a className="btn-ghost" href={api.exportUrl(id, "csv")} download>Download CSV</a>
          <a className="btn-primary" href={api.exportUrl(id, "pdf")} download>Download PDF</a>
        </div>
      </div>

      <dl className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {stats.map(([k, v]) => <div key={k} className="card p-3"><dt className="text-xs text-mute">{k}</dt><dd className="mt-0.5 text-xl font-semibold tabular-nums">{v}</dd></div>)}
      </dl>

      <section className="card p-5"><h3 className="font-semibold">Summary</h3><p className="mt-2 max-w-3xl leading-relaxed">{r.summary}</p>
        {r.comparison && <><h3 className="mt-5 font-semibold">Comparison</h3><p className="mt-2 max-w-3xl leading-relaxed">{r.comparison}</p></>}</section>

      {r.table.rows.length > 0 && (
        <section className="card overflow-hidden">
          <h3 className="border-b border-line px-5 py-3 font-semibold">Extracted data</h3>
          <div className="overflow-x-auto scroll-thin">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="bg-raised text-mute"><tr>{r.table.columns.map((c) => <th key={c} className="px-4 py-2.5 font-medium">{c.replace(/_/g, " ")}</th>)}</tr></thead>
              <tbody className="divide-y divide-line">{r.table.rows.map((row, i) => (
                <tr key={i} className="align-top">{r.table.columns.map((c) => {
                  const v = row[c];
                  return <td key={c} className="max-w-[280px] px-4 py-2.5">{isUrl(v) ? <a className="break-all text-azure underline-offset-2 hover:underline" href={v} target="_blank" rel="noreferrer">{new URL(v).hostname}</a>
                    : v == null || v === "" ? <span className="text-mute">–</span> : String(v)}</td>;
                })}</tr>))}</tbody>
            </table>
          </div>
        </section>)}

      <div className="grid gap-4 md:grid-cols-2">
        {r.findings.length > 0 && <List title="Key findings" items={r.findings} />}
        {(r.limitations.length > 0 || r.failures.length > 0 || r.verification.missing.length > 0) &&
          <List title="Gaps and failures" tone="warn" items={[...r.limitations, ...r.failures, ...r.verification.missing]} />}
      </div>

      <section className="card p-5"><h3 className="font-semibold">Sources</h3>
        {r.sources.length === 0 ? <p className="mt-2 text-sm text-mute">No pages produced extractable data.</p> :
          <ul className="mt-2 space-y-1 text-sm">{r.sources.map((s) => <li key={s}><a className="break-all text-azure hover:underline" href={s} target="_blank" rel="noreferrer">{s}</a></li>)}</ul>}</section>

      <section className="card p-5"><h3 className="font-semibold">Task completion report</h3>
        <ul className="mt-3 space-y-2 text-sm">{r.plan.map((s) => (
          <li key={s.id} className="flex items-start gap-3"><span className={s.status === "done" ? "text-ok" : s.status === "failed" ? "text-bad" : "text-mute"}>{s.status === "done" ? "✓" : s.status === "failed" ? "✕" : "○"}</span>
            <span>{s.title}<span className="text-mute"> · {s.status}</span></span></li>))}</ul></section>
    </div>
  );
}

function List({ title, items, tone }: { title: string; items: string[]; tone?: "warn" }) {
  return <section className="card p-5"><h3 className={`font-semibold ${tone === "warn" ? "text-warn" : ""}`}>{title}</h3>
    <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm">{items.map((t, i) => <li key={i}>{t}</li>)}</ul></section>;
}

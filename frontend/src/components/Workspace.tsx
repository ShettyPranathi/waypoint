import { useState } from "react";
import { api } from "../api";
import type { Spec, Step } from "../types";
import VoiceInput from "./VoiceInput";

/** New task: instruction (voice or text) -> interpreted objective and draft plan -> explicit start. */
export default function Workspace({ draft, go }: { draft: string; go: (h: string) => void }) {
  const [text, setText] = useState(draft);
  const [preview, setPreview] = useState<{ spec: Spec; plan: Step[] } | null>(null);
  const [busy, setBusy] = useState<"" | "plan" | "start">("");
  const [error, setError] = useState("");

  const interpret = async () => {
    setBusy("plan"); setError(""); setPreview(null);
    try { setPreview(await api.interpret(text)); } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  };
  const start = async () => {
    if (!preview) return;
    setBusy("start"); setError("");
    try { const t = await api.createTask(text, preview.spec, preview.plan); go(`#/task/${t.id}`); }
    catch (e) { setError((e as Error).message); setBusy(""); }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6 lg:p-10">
      <h1 className="text-2xl font-bold">New task</h1>
      <section className="card space-y-3 p-4">
        <VoiceInput
          disabled={busy !== ""}
          canSubmit={text.trim().length >= 8}
          onSubmit={interpret}
          onTranscript={(spoken) => {
            setText((prev) => (prev.trim() ? `${prev.trim()} ${spoken}` : spoken));
            setPreview(null);
          }}
        />
        <div>
          <label htmlFor="instr" className="label">Instruction (speak or type, and edit before submitting)</label>
          <textarea id="instr" className="input min-h-[140px] resize-y" value={text} autoFocus
            onChange={(e) => { setText(e.target.value); setPreview(null); }}
            placeholder="Find five Python developer internships in Bengaluru, check their eligibility criteria, compare them, and generate a report." />
        </div>
        <div className="flex justify-end">
          <button className="btn-ghost" disabled={text.trim().length < 8 || busy !== ""} onClick={interpret}>{busy === "plan" ? "Reading instruction…" : "Review plan"}</button>
        </div>
      </section>

      {error && <div role="alert" className="rounded-md border border-bad/40 bg-bad/10 p-3 text-sm text-bad">{error}</div>}

      {preview && (
        <section className="card space-y-5 p-5">
          <div>
            <h2 className="text-sm font-semibold text-mute">Interpreted objective</h2>
            <p className="mt-1 text-lg">{preview.spec.objective}</p>
            <div className="mt-3 flex flex-wrap gap-2 text-xs">
              {preview.spec.fields?.map((f) => <span key={f} className="rounded bg-raised px-2 py-1 text-mute">{f}</span>)}
              {preview.spec.target_count ? <span className="rounded bg-raised px-2 py-1 text-mute">target: {preview.spec.target_count} items</span> : null}
            </div>
          </div>
          <div>
            <h2 className="mb-2 text-sm font-semibold text-mute">Execution plan</h2>
            <ol className="space-y-2">{preview.plan.map((s) => (
              <li key={s.id} className="flex gap-3 rounded-md border border-line bg-base p-3">
                <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-raised text-xs font-semibold text-accent">{s.id}</span>
                <div><div className="text-sm font-medium">{s.title}</div><div className="text-sm text-mute">{s.description}</div></div>
              </li>))}</ol>
          </div>
          {!!preview.spec.sensitive_steps?.length && (
            <div className="rounded-md border border-warn/40 bg-warn/10 p-3 text-sm text-warn">
              These steps will pause for your approval: {preview.spec.sensitive_steps.join("; ")}.</div>)}
          <div className="flex justify-end gap-3">
            <button className="btn-ghost" onClick={interpret} disabled={busy !== ""}>Regenerate plan</button>
            <button className="btn-primary" onClick={start} disabled={busy !== ""}>{busy === "start" ? "Starting…" : "Start automation"}</button>
          </div>
        </section>)}
    </div>
  );
}

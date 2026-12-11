import { useEffect, useState } from "react";
import { api } from "../api";
import type { SettingsData } from "../types";

type Form = SettingsData & { llm_api_key: string };

export default function SettingsPage() {
  const [f, setF] = useState<Form | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { api.settings().then((s) => setF({ ...s, llm_api_key: "" })).catch((e) => setMsg({ ok: false, text: e.message })); }, []);
  if (!f) return <div className="p-10 text-sm text-mute">{msg?.text ?? "Loading settings…"}</div>;

  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF({ ...f, [k]: v });
  const num = (k: keyof Form, label: string, hint?: string) => (
    <div><label className="label" htmlFor={k}>{label}</label>
      <input id={k} type="number" className="input" value={f[k] as number} onChange={(e) => set(k, Number(e.target.value) as never)} />{hint && <p className="hint">{hint}</p>}</div>);
  const check = (k: keyof Form, label: string, hint: string) => (
    <label className="flex items-start gap-3"><input type="checkbox" className="mt-1 h-4 w-4 accent-[#2fc4b2]" checked={f[k] as boolean} onChange={(e) => set(k, e.target.checked as never)} />
      <span><span className="text-sm font-medium">{label}</span><span className="hint block">{hint}</span></span></label>);

  const save = async () => {
    setMsg(null);
    try { const s = await api.saveSettings(f); setF({ ...s, llm_api_key: "" }); setMsg({ ok: true, text: "Settings saved." }); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6 lg:p-10">
      <h1 className="text-2xl font-bold">Settings</h1>

      <section className="card space-y-4 p-5"><h2 className="font-semibold">Language model</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <div><label className="label" htmlFor="prov">Provider</label>
            <select id="prov" className="input" value={f.llm_provider} onChange={(e) => set("llm_provider", e.target.value as Form["llm_provider"])}>
              <option value="gemini">Google Gemini</option><option value="openai">OpenAI-compatible</option><option value="anthropic">Anthropic</option></select></div>
          <div><label className="label" htmlFor="model">Model</label><input id="model" className="input" value={f.llm_model} onChange={(e) => set("llm_model", e.target.value)} /></div>
        </div>
        <div><label className="label" htmlFor="key">API key</label>
          <input id="key" type="password" autoComplete="off" className="input" value={f.llm_api_key} onChange={(e) => set("llm_api_key", e.target.value)}
            placeholder={f.llm_api_key_set ? "A key is saved. Type to replace it." : "Paste your API key"} />
          <p className="hint">Sent once to the backend and used only there. It is never returned to the browser.</p></div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div><label className="label" htmlFor="base">Base URL (optional)</label><input id="base" className="input" value={f.llm_base_url} onChange={(e) => set("llm_base_url", e.target.value)} placeholder="Only for custom or local endpoints" /></div>
          {num("temperature", "Temperature", "Lower values give more repeatable browsing decisions.")}
        </div></section>

      <section className="card space-y-4 p-5"><h2 className="font-semibold">Browser</h2>
        {check("headless", "Run headless", "Turn off to watch a real Chromium window on your machine.")}
        <div className="grid gap-4 sm:grid-cols-3">{num("viewport_width", "Viewport width")}{num("viewport_height", "Viewport height")}{num("slow_mo_ms", "Slow motion (ms)", "Delay between browser operations.")}</div>
        <div><label className="label" htmlFor="search">Search engine URL</label><input id="search" className="input font-mono" value={f.search_url} onChange={(e) => set("search_url", e.target.value)} />
          <p className="hint">Use {"{query}"} where the search words go.</p></div></section>

      <section className="card space-y-4 p-5"><h2 className="font-semibold">Execution limits and timeouts</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          {num("max_iterations", "Max actions per task", "Hard stop for the agent loop.")}{num("max_retries_per_step", "Retries per step")}{num("max_replans", "Max replans")}
          {num("action_timeout_ms", "Action timeout (ms)")}{num("nav_timeout_ms", "Page load timeout (ms)")}{num("task_timeout_s", "Task timeout (s)")}
          {num("approval_timeout_s", "Approval wait (s)", "No answer counts as a decline.")}{num("max_page_chars", "Page text sent to the model", "Characters per page.")}
        </div></section>

      <section className="card space-y-4 p-5"><h2 className="font-semibold">Safety</h2>
        {check("require_approval", "Ask before sensitive actions", "Form submissions, purchases, messages, bookings and deletions always pause for approval. Turning this off is not recommended.")}
        {check("respect_robots", "Respect robots.txt", "Skip pages that disallow automated access.")}
        <p className="text-sm text-mute">The agent never enters passwords or payment details and never tries to get past CAPTCHAs or logins.</p></section>

      <div className="flex items-center justify-end gap-4">
        {msg && <span role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-bad"}`}>{msg.text}</span>}
        <button className="btn-primary" onClick={save}>Save settings</button></div>
    </div>
  );
}

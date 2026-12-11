import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { ConversationMessage } from "../types";
import { useBrowserStream } from "../useBrowserStream";
import { useSpeech } from "../useSpeech";
import { useTaskStream } from "../useTaskStream";
import VoiceInput from "./VoiceInput";
import { Logo, isActive } from "./ui";

function normalizeAddress(raw: string): string {
  const s = raw.trim();
  if (!s) return "https://www.google.com/";
  if (/^https?:\/\//i.test(s)) return s;
  if (/^[^\s]+\.[^\s]{2,}$/.test(s)) return `https://${s}`;
  return `https://www.google.com/search?q=${encodeURIComponent(s)}`;
}

function faviconFor(url: string): string | null {
  try {
    const u = new URL(url);
    if (u.protocol === "http:" || u.protocol === "https:") {
      return `https://www.google.com/s2/favicons?domain=${encodeURIComponent(u.hostname)}&sz=32`;
    }
  } catch { /* ignore */ }
  return null;
}

export default function BrowserWorkspace({ go }: { go: (h: string) => void }) {
  const browser = useBrowserStream();
  const [address, setAddress] = useState("");
  const [editingAddr, setEditingAddr] = useState(false);
  const [browserErr, setBrowserErr] = useState("");
  const [panelOpen, setPanelOpen] = useState(true);
  const [panelWidth, setPanelWidth] = useState(34); // % width for AI panel (30-35% target)
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const taskStream = useTaskStream(activeTaskId);
  const tts = useSpeech();

  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const draggingRef = useRef(false);
  const spokenKeysRef = useRef<Set<string>>(new Set());
  const appendedTaskRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    if (!editingAddr) setAddress(browser.url || "");
  }, [browser.url, editingAddr]);

  useEffect(() => {
    api.conversation().then((r) => setMessages(r.messages)).catch(() => {});
  }, []);

  // Speak acknowledgements, approvals, auth prompts, completions, and errors without overlapping
  useEffect(() => {
    if (!activeTaskId) return;
    const speakOnce = (key: string, text: string) => {
      if (!text || spokenKeysRef.current.has(key)) return;
      spokenKeysRef.current.add(key);
      tts.speak(text);
    };
    if (taskStream.acknowledgement) {
      speakOnce(`${activeTaskId}:ack`, taskStream.acknowledgement);
    }
    if (taskStream.approval) {
      speakOnce(`${activeTaskId}:appr:${taskStream.approval.reason}`, `Confirmation needed. ${taskStream.approval.reason}`);
    }
    if (taskStream.authMessage) {
      speakOnce(`${activeTaskId}:auth`, taskStream.authMessage);
    }
    if (taskStream.final) {
      const msg = taskStream.final.assistant_message || taskStream.final.follow_up_question || taskStream.final.summary;
      if (msg && !appendedTaskRef.current.has(`${activeTaskId}:final`)) {
        appendedTaskRef.current.add(`${activeTaskId}:final`);
        speakOnce(`${activeTaskId}:final`, msg);
        setMessages((prev) => [...prev, { role: "assistant", text: msg, ts: Date.now() / 1000 }]);
      }
    } else if (taskStream.error) {
      if (!appendedTaskRef.current.has(`${activeTaskId}:err`)) {
        appendedTaskRef.current.add(`${activeTaskId}:err`);
        speakOnce(`${activeTaskId}:err`, `Sorry, that failed. ${taskStream.error}`);
        setMessages((prev) => [...prev, { role: "assistant", text: taskStream.error || "Task failed.", ts: Date.now() / 1000 }]);
      }
    }
  }, [activeTaskId, taskStream.acknowledgement, taskStream.approval, taskStream.authMessage, taskStream.final, taskStream.error, tts]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, taskStream.feed.length, taskStream.approval]);

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!draggingRef.current) return;
      const pct = ((window.innerWidth - e.clientX) / window.innerWidth) * 100;
      setPanelWidth(Math.max(25, Math.min(45, Math.round(pct))));
    };
    const onUp = () => { draggingRef.current = false; };
    addEventListener("mousemove", onMove);
    addEventListener("mouseup", onUp);
    return () => { removeEventListener("mousemove", onMove); removeEventListener("mouseup", onUp); };
  }, []);

  const navigateAddress = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setBrowserErr("");
    setEditingAddr(false);
    const target = normalizeAddress(address);
    try {
      if (browser.activeTabId) await api.browserNavigateTab(browser.activeTabId, target);
      else await api.browserNewTab(target);
    } catch (err) {
      setBrowserErr((err as Error).message);
    }
  };

  const handleNav = async (action: "back" | "forward" | "refresh" | "home") => {
    setBrowserErr("");
    try { await api.browserNav(action); } catch (err) { setBrowserErr((err as Error).message); }
  };

  const handleViewportClick = async (e: React.MouseEvent<HTMLImageElement>) => {
    if (!browser.running) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * 1280;
    const y = ((e.clientY - rect.top) / rect.height) * 800;
    viewportRef.current?.focus();
    try { await api.browserInteract({ kind: "click", x: Math.round(x), y: Math.round(y) }); } catch { /* ignore */ }
  };

  const handleViewportWheel = async (e: React.WheelEvent<HTMLDivElement>) => {
    if (!browser.running) return;
    try { await api.browserInteract({ kind: "wheel", delta_y: Math.round(e.deltaY) }); } catch { /* ignore */ }
  };

  const handleViewportKey = async (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (!browser.running) return;
    if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      await api.browserInteract({ kind: "type", text: e.key }).catch(() => {});
    } else if (["Enter", "Backspace", "Tab", "Escape", "ArrowDown", "ArrowUp"].includes(e.key)) {
      e.preventDefault();
      await api.browserInteract({ kind: "press", key: e.key }).catch(() => {});
    }
  };

  const sendInstruction = async (overrideText?: string) => {
    const instr = (overrideText ?? input).trim();
    if (!instr || sending) return;
    setSending(true);
    setBrowserErr("");
    if (!overrideText) setInput("");
    setMessages((prev) => [...prev, { role: "user", text: instr, ts: Date.now() / 1000 }]);
    try {
      const t = await api.createTask(instr);
      setActiveTaskId(t.id);
    } catch (err) {
      setMessages((prev) => [...prev, { role: "assistant", text: (err as Error).message, ts: Date.now() / 1000 }]);
    } finally {
      setSending(false);
    }
  };

  const taskRunning = !!activeTaskId && isActive(taskStream.status);
  const isSecure = browser.url.startsWith("https://");
  const aiStateLabel = listening ? "Listening"
    : taskStream.status === "waiting_approval" ? "Waiting for confirmation"
    : taskStream.status === "waiting_auth" ? "Waiting for authentication"
    : taskRunning && taskStream.iteration > 0 ? "Executing"
    : taskRunning && taskStream.plan.length > 0 ? "Planning"
    : taskRunning ? "Thinking"
    : tts.speaking ? "Speaking"
    : taskStream.status === "failed" ? "Failed"
    : taskStream.status === "completed" ? "Completed"
    : "Ready";

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-base text-ink">
      {/* ROW 1: TOP TITLE BAR */}
      <div className="flex shrink-0 items-center justify-between bg-[#0b1220] px-4 py-2">
        <div className="flex items-center gap-2.5">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#162238] border border-accent/30 text-accent">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
              <circle cx="12" cy="12" r="10" /><path d="M2 12h20" /><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
            </svg>
          </div>
          <span className="text-sm font-semibold tracking-tight text-ink">Waypoint</span>
        </div>

        <div className="flex items-center gap-3 text-mute">
          <button type="button" onClick={() => go("#/history")} title="Task history" className="text-xs hover:text-ink">History</button>
          <button type="button" onClick={() => go("#/settings")} title="Settings" className="text-xs hover:text-ink">Settings</button>
          {!panelOpen && (
            <button type="button" onClick={() => setPanelOpen(true)} title="Open Waypoint AI"
              className="rounded border border-accent/40 bg-accent/10 px-2 py-0.5 text-xs font-medium text-accent hover:bg-accent/20">
              Waypoint AI
            </button>
          )}
          <div className="hidden items-center gap-2.5 pl-2 sm:flex text-xs" aria-hidden="true">
            <span className="px-1 opacity-70">—</span>
            <span className="px-1 opacity-70">□</span>
            <span className="px-1 opacity-70">✕</span>
          </div>
        </div>
      </div>

      {/* ROW 2: ADDRESS BAR + NAVIGATION CONTROLS */}
      <div className="flex shrink-0 items-center gap-2.5 bg-[#0b1220] px-3 pb-2.5">
        <form onSubmit={navigateAddress} className="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg border border-line bg-[#161f30] px-3.5 py-2 focus-within:border-accent">
          <span className={`text-xs ${isSecure ? "text-accent" : "text-mute"}`} title={isSecure ? "HTTPS" : "URL"}>
            {isSecure ? "🔒" : "🌐"}
          </span>
          <input
            type="text"
            aria-label="Address or search"
            className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-mute focus:outline-none"
            value={address}
            onFocus={() => setEditingAddr(true)}
            onBlur={() => setEditingAddr(false)}
            onChange={(e) => setAddress(e.target.value)}
            placeholder="https://www.google.com"
          />
          <button type="submit" title="Go" className="text-xs text-mute hover:text-accent">↗</button>
        </form>

        <div className="flex items-center gap-1 text-ink">
          <button type="button" aria-label="New tab" title="New tab"
            onClick={() => api.browserNewTab().catch((e) => setBrowserErr(e.message))}
            className="flex h-8 w-8 items-center justify-center rounded-md text-base hover:bg-raised">+</button>
          <button type="button" onClick={() => handleNav("back")} disabled={!browser.running} title="Back"
            className="flex h-8 w-8 items-center justify-center rounded-md text-sm hover:bg-raised disabled:opacity-40">←</button>
          <button type="button" onClick={() => handleNav("forward")} disabled={!browser.running} title="Forward"
            className="flex h-8 w-8 items-center justify-center rounded-md text-sm hover:bg-raised disabled:opacity-40">→</button>
          <button type="button" onClick={() => handleNav("refresh")} disabled={!browser.running} title="Refresh"
            className="flex h-8 w-8 items-center justify-center rounded-md text-sm hover:bg-raised disabled:opacity-40">↻</button>
          <button type="button" onClick={() => handleNav("home")} title="Home"
            className="flex h-8 w-8 items-center justify-center rounded-md text-sm hover:bg-raised">⌂</button>
        </div>
      </div>

      {/* ROW 3: HORIZONTAL TAB BAR */}
      <div className="flex shrink-0 items-center gap-2 overflow-x-auto border-b border-line bg-[#0b1220] px-3 pb-2.5 scroll-thin" role="tablist" aria-label="Browser tabs">
        {browser.tabs.map((t) => {
          const fav = faviconFor(t.url);
          return (
            <div key={t.id} role="tab" aria-selected={t.active}
              className={`group flex min-w-[140px] max-w-[240px] flex-1 items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs cursor-pointer transition-colors ${
                t.active ? "border-[#32415c] bg-[#1e293b] text-ink font-medium" : "border-[#1c2638] bg-[#131b2b] text-mute hover:bg-[#182235] hover:text-ink"
              }`}
              onClick={() => api.browserActivateTab(t.id).catch((e) => setBrowserErr(e.message))}>
              <div className="flex min-w-0 items-center gap-2">
                {fav ? <img src={fav} alt="" className="h-3.5 w-3.5 shrink-0 rounded-sm" /> : <span className="text-[11px]">🌐</span>}
                <span className="truncate">{t.title || t.url || "New Tab"}</span>
              </div>
              <button type="button" aria-label={`Close ${t.title || t.id}`}
                onClick={(e) => { e.stopPropagation(); api.browserCloseTab(t.id).catch((err) => setBrowserErr(err.message)); }}
                className="rounded px-1 text-mute opacity-60 hover:bg-raised hover:text-ink hover:opacity-100">×</button>
            </div>
          );
        })}
      </div>

      {browserErr && (
        <div role="alert" className="flex shrink-0 items-center justify-between border-b border-warn/40 bg-warn/10 px-4 py-1.5 text-xs text-warn">
          <span>{browserErr}</span>
          <button type="button" onClick={() => setBrowserErr("")} className="underline">Dismiss</button>
        </div>
      )}

      {/* ROW 4: MAIN BROWSER CONTENT (LEFT 65-70%) + WAYPOINT AI PANEL (RIGHT 30-35%) */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {/* MAIN BROWSER CONTENT */}
        <section className="flex min-w-0 flex-1 flex-col bg-[#ffffff] text-[#111827]">
          {browser.running && browser.screenshot ? (
            <div ref={viewportRef} tabIndex={0} onWheel={handleViewportWheel} onKeyDown={handleViewportKey}
              className="relative flex min-h-0 flex-1 items-center justify-center overflow-auto bg-[#ffffff] focus:outline-none">
              <div className="relative inline-block max-h-full max-w-full">
                <img
                  src={`data:image/jpeg;base64,${browser.screenshot}`}
                  alt={browser.title || "Live Chromium browser"}
                  onClick={handleViewportClick}
                  className="max-h-full max-w-full cursor-pointer object-contain select-none"
                  draggable={false}
                />
                {browser.cursor.visible && (
                  <div
                    aria-label="Agent cursor"
                    className="pointer-events-none absolute z-10 -translate-x-1 -translate-y-1 transition-all duration-200 ease-out"
                    style={{
                      left: `${Math.max(0, Math.min(100, (browser.cursor.x / 1280) * 100))}%`,
                      top: `${Math.max(0, Math.min(100, (browser.cursor.y / 800) * 100))}%`,
                    }}>
                    {browser.cursor.clicking && (
                      <span className="absolute -left-2.5 -top-2.5 h-7 w-7 animate-ping rounded-full bg-accent/50" />
                    )}
                    <svg width="20" height="20" viewBox="0 0 24 24" className="drop-shadow-md">
                      <path d="M4 2l15 10-7 2-3 7z" fill="#2fc4b2" stroke="#0a1020" strokeWidth="1.6" />
                    </svg>
                    {browser.cursor.label && (
                      <span className="ml-4 -mt-1 inline-block whitespace-nowrap rounded bg-[#0b1220]/90 px-1.5 py-0.5 text-[10px] font-medium text-accent shadow">
                        {browser.cursor.label}
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-4 bg-[#ffffff] p-8 text-center text-[#1f2937]">
              <Logo size={40} />
              <div className="max-w-md space-y-1.5">
                <h2 className="text-lg font-semibold">Live Chromium Browser</h2>
                <p className="text-xs text-[#6b7280]">
                  Start the visible Chromium session or enter a URL in the address bar above.
                </p>
              </div>
              <div className="flex gap-2">
                <button type="button" className="btn-primary text-sm"
                  onClick={() => api.browserStart().catch((e) => setBrowserErr(e.message))}>
                  Start Visible Browser
                </button>
                <button type="button" className="rounded-md border border-[#d1d5db] px-4 py-2 text-sm font-medium text-[#374151] hover:bg-[#f3f4f6]"
                  onClick={() => api.browserNewTab("https://www.google.com/").catch((e) => setBrowserErr(e.message))}>
                  Open Google
                </button>
              </div>
            </div>
          )}
        </section>

        {/* Resizable splitter */}
        {panelOpen && (
          <div role="separator" aria-orientation="vertical" title="Drag to resize AI panel"
            onMouseDown={() => { draggingRef.current = true; }}
            className="hidden w-1 cursor-col-resize bg-line hover:bg-accent lg:block" />
        )}

        {/* RIGHT-SIDE WAYPOINT AI PANEL */}
        {panelOpen && (
          <aside style={{ width: `${panelWidth}%` }}
            className="absolute inset-y-0 right-0 z-20 flex w-full max-w-md flex-col border-l border-line bg-[#0b1220] shadow-2xl lg:static lg:max-w-none lg:shadow-none">
            {/* Panel Header */}
            <div className="flex items-center justify-between border-b border-line px-4 py-3.5">
              <div className="flex items-center gap-2.5">
                <span className="text-accent" aria-hidden="true">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                    <rect x="4" y="7" width="16" height="12" rx="3" /><path d="M12 7V4" /><circle cx="9" cy="13" r="1" fill="currentColor" /><circle cx="15" cy="13" r="1" fill="currentColor" />
                  </svg>
                </span>
                <div>
                  <div className="text-base font-semibold text-ink">Waypoint AI</div>
                  <div className="flex items-center gap-1.5 text-[11px] text-mute" aria-label="AI status">
                    <span className={`h-1.5 w-1.5 rounded-full ${
                      aiStateLabel === "Failed" ? "bg-bad"
                      : aiStateLabel === "Waiting for confirmation" || aiStateLabel === "Waiting for authentication" ? "bg-warn animate-pulse"
                      : aiStateLabel === "Listening" || aiStateLabel === "Executing" || aiStateLabel === "Thinking" || aiStateLabel === "Planning" || aiStateLabel === "Speaking" ? "bg-accent animate-pulse"
                      : "bg-ok"
                    }`} />
                    <span>{aiStateLabel}</span>
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-1">
                {tts.speaking && (
                  <button type="button" title="Stop speaking" aria-label="Stop speaking" onClick={tts.stop}
                    className="rounded px-2 py-1 text-[11px] font-medium text-accent bg-accent/10 hover:bg-accent/20">
                    Stop voice
                  </button>
                )}
                <button type="button" title={tts.muted ? "Unmute AI voice" : "Mute AI voice"}
                  aria-label={tts.muted ? "Unmute AI voice" : "Mute AI voice"}
                  onClick={tts.toggleMute}
                  className="rounded px-2 py-1 text-xs text-mute hover:bg-raised hover:text-ink">
                  {tts.muted ? "🔇" : "🔊"}
                </button>
                {messages.length > 0 && (
                  <button type="button" title="Clear conversation"
                    onClick={() => api.clearConversation().then(() => setMessages([])).catch(() => {})}
                    className="rounded px-2 py-1 text-xs text-mute hover:bg-raised hover:text-ink">Clear</button>
                )}
                <button type="button" title="Collapse AI panel" onClick={() => setPanelOpen(false)}
                  className="rounded p-1.5 text-mute hover:bg-raised hover:text-ink">◧</button>
              </div>
            </div>

            {/* Chat & Live Execution Area */}
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 scroll-thin">
              <div className="text-xs text-mute">Your AI browser assistant</div>

              {messages.length === 0 && !activeTaskId && (
                <div className="flex justify-start">
                  <div className="max-w-[90%] rounded-xl bg-[#182235] px-4 py-2.5 text-sm text-ink">
                    What would you like me to do?
                  </div>
                </div>
              )}

              {messages.map((m, i) => (
                <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
                  <div className={`max-w-[88%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                    m.role === "user" ? "bg-accent text-base font-medium" : "bg-[#182235] text-ink"
                  }`}>
                    {m.text}
                  </div>
                </div>
              ))}

              {activeTaskId && (taskRunning || taskStream.feed.length > 0) && (
                <div className="rounded-lg border border-line bg-[#11192a] p-2.5 text-xs space-y-1.5">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className={`font-semibold text-accent ${taskRunning ? "animate-pulse" : ""}`}>
                      {taskRunning ? (taskStream.thought || "Thinking & working in browser…") : `Status: ${taskStream.status}`}
                    </span>
                    {taskRunning && (
                      <button type="button" onClick={() => api.cancel(activeTaskId)} className="text-bad hover:underline">Stop</button>
                    )}
                  </div>
                  {taskStream.feed.slice(-4).map((f) => (
                    <div key={f.id} className={`truncate text-[11px] ${f.tone === "bad" ? "text-bad" : f.tone === "ok" ? "text-ok" : "text-mute"}`}>
                      • {f.title}{f.detail ? ` — ${f.detail}` : ""}
                    </div>
                  ))}
                </div>
              )}

              {taskStream.status === "waiting_auth" && (
                <div role="alert" className="rounded-lg border border-warn/50 bg-warn/10 p-3 text-xs space-y-2">
                  <div className="font-semibold text-warn">Authentication required</div>
                  <div className="text-ink">
                    {taskStream.authMessage || "Complete passkey, biometric, or manual sign-in in the Chromium window."}
                  </div>
                  <div className="text-[11px] text-mute">
                    Waypoint never asks for or stores passwords. Tell me what to do next once you are signed in.
                  </div>
                </div>
              )}

              {taskStream.approval && activeTaskId && (
                <div role="alert" className="rounded-lg border border-warn/50 bg-warn/10 p-3 text-xs space-y-2">
                  <div className="font-semibold text-warn">Confirmation required</div>
                  <div className="text-ink">{taskStream.approval.reason}</div>
                  <div className="flex gap-2">
                    <button type="button" className="btn-primary px-3 py-1 text-xs"
                      onClick={() => api.approve(activeTaskId, true)}>Approve</button>
                    <button type="button" className="btn-danger px-3 py-1 text-xs"
                      onClick={() => api.approve(activeTaskId, false)}>Decline</button>
                  </div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            {/* Bottom Input Box */}
            <div className="p-3.5">
              <div className="rounded-xl border border-[#243047] bg-[#131b2b] p-3 focus-within:border-accent/70">
                <textarea
                  rows={2}
                  aria-label="Tell Waypoint what to do"
                  className="w-full resize-none bg-transparent text-xs text-ink placeholder:text-mute focus:outline-none"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      sendInstruction();
                    }
                  }}
                  placeholder="Tell Waypoint what to do..."
                />
                <div className="mt-1 flex items-center justify-end gap-1">
                  <VoiceInput compact disabled={sending}
                    onListeningChange={(isL) => { setListening(isL); if (isL) tts.stop(); }}
                    onTranscript={(t) => setInput((p) => (p.trim() ? `${p.trim()} ${t}` : t))} />
                  <button type="button" aria-label="Send" title="Send instruction"
                    onClick={() => sendInstruction()} disabled={sending || !input.trim()}
                    className="flex h-8 w-8 items-center justify-center rounded-md text-accent hover:bg-raised disabled:opacity-40">
                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <line x1="22" y1="2" x2="11" y2="13" /><polygon points="22 2 15 22 11 13 2 9 22 2" />
                    </svg>
                  </button>
                </div>
              </div>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}

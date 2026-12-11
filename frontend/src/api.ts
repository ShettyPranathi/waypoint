import type { BrowserState, BrowserTab, ConversationMessage, Result, SettingsData, Spec, Stats, Step, TaskDetail, TaskSummary } from "./types";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...init });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* keep status text */ }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}
const post = (body?: unknown): RequestInit => ({ method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  health: () => req<{ ok: boolean; llm_configured: boolean }>("/api/health"),
  interpret: (instruction: string) => req<{ spec: Spec; plan: Step[] }>("/api/interpret", post({ instruction })),
  transcribe: (audio_base64: string, mime_type: string) =>
    req<{ text: string; mime_type: string; bytes: number }>("/api/transcribe", post({ audio_base64, mime_type })),
  createTask: (instruction: string, spec?: Spec, plan?: Step[]) => req<TaskDetail>("/api/tasks", post({ instruction, spec, plan })),
  tasks: () => req<TaskSummary[]>("/api/tasks"),
  task: (id: string) => req<TaskDetail>(`/api/tasks/${id}`),
  stats: () => req<Stats>("/api/stats"),
  cancel: (id: string) => req<{ ok: boolean }>(`/api/tasks/${id}/cancel`, post()),
  approve: (id: string, approve: boolean) => req<{ ok: boolean }>(`/api/tasks/${id}/approval`, post({ approve })),
  settings: () => req<SettingsData>("/api/settings"),
  saveSettings: (s: Partial<SettingsData> & { llm_api_key?: string }) => req<SettingsData>("/api/settings", { method: "PUT", body: JSON.stringify(s) }),
  exportUrl: (id: string, format: "csv" | "pdf") => `/api/tasks/${id}/export?format=${format}`,
  browserStatus: () => req<BrowserState>("/api/browser/status"),
  browserStart: () => req<{ ok: boolean } & BrowserState>("/api/browser/start", post()),
  browserStop: () => req<{ ok: boolean } & BrowserState>("/api/browser/stop", post()),
  browserNewTab: (url?: string) => req<{ ok: boolean; tab_id: string; tabs: BrowserTab[] }>("/api/browser/tabs", post({ url: url || null })),
  browserActivateTab: (tabId: string) => req<{ ok: boolean; tab_id: string; tabs: BrowserTab[] }>(`/api/browser/tabs/${tabId}/activate`, post()),
  browserCloseTab: (tabId: string) => req<{ ok: boolean; active_tab_id: string | null; tabs: BrowserTab[] }>(`/api/browser/tabs/${tabId}`, { method: "DELETE" }),
  browserNavigateTab: (tabId: string, url: string) => req<{ ok: boolean } & BrowserState>(`/api/browser/tabs/${tabId}/navigate`, post({ url })),
  browserNav: (action: "back" | "forward" | "refresh" | "home") => req<{ ok: boolean } & BrowserState>("/api/browser/nav", post({ action })),
  browserInteract: (payload: { kind: "click" | "wheel" | "type" | "press"; x?: number; y?: number; delta_y?: number; text?: string; key?: string }) =>
    req<{ ok: boolean } & BrowserState>("/api/browser/interact", post(payload)),
  conversation: () => req<{ messages: ConversationMessage[] }>("/api/conversation"),
  clearConversation: () => req<{ ok: boolean; messages: ConversationMessage[] }>("/api/conversation/clear", post()),
};
export type { Result };

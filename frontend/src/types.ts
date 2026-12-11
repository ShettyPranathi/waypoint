export type Status = "queued" | "running" | "waiting_approval" | "waiting_auth" | "needs_clarification" | "completed" | "partial" | "failed" | "cancelled";

export interface CursorState { x: number; y: number; clicking: boolean; label: string; visible: boolean; }

export interface BrowserTab { id: string; url: string; title: string; active: boolean; }
export interface BrowserState { running: boolean; active_tab_id: string | null; tabs: BrowserTab[]; }
export interface ConversationMessage { role: "user" | "assistant"; text: string; ts?: number; }

export interface TaskSummary { id: string; instruction: string; objective: string; status: Status; created_at: number; finished_at: number | null; }
export interface Step { id: number; title: string; description: string; success_criteria: string; status: "pending" | "active" | "done" | "failed"; attempts: number; }
export interface Spec {
  objective: string; deliverable: string; fields: string[]; target_count?: number | null; constraints?: string[]; sensitive_steps?: string[];
  intent_type?: string; assistant_message?: string; needs_clarification?: boolean; follow_up_question?: string;
  target_tab_id?: string | null; target_url?: string | null;
}
export interface Verification { complete: boolean; score?: number; missing: string[]; issues: string[]; field_coverage?: number | null; }
export interface Result {
  title: string; summary: string; comparison: string; findings: string[]; limitations: string[]; status: Status;
  assistant_message?: string; follow_up_question?: string;
  table: { columns: string[]; rows: Record<string, unknown>[] }; sources: string[]; plan: Step[]; failures: string[];
  verification: Verification; stats: { iterations: number; recoveries: number; replans: number; records: number; duration_s: number };
}
export interface TaskDetail extends TaskSummary { result: Result | null; error: string | null; }
export interface Stats { total: number; completed: number; failed: number; running: number; }
export interface Approval { description: string; reason: string; url?: string }
export interface FeedItem { id: number; kind: string; title: string; detail?: string; tone: "info" | "ok" | "bad" | "warn"; ts: number; }
export interface SettingsData {
  llm_provider: "gemini" | "openai" | "anthropic"; llm_model: string; llm_base_url: string; llm_api_key_set: boolean; temperature: number;
  headless: boolean; viewport_width: number; viewport_height: number; slow_mo_ms: number; search_url: string; max_page_chars: number;
  max_iterations: number; max_retries_per_step: number; max_replans: number; action_timeout_ms: number; nav_timeout_ms: number;
  task_timeout_s: number; approval_timeout_s: number; respect_robots: boolean; require_approval: boolean;
}

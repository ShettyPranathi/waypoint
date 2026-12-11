import type { Status } from "../types";

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#1a2233" stroke="#2fc4b2" strokeWidth="1.5" />
      <path d="M9 21 L14 12 L18 17 L23 9" fill="none" stroke="#2fc4b2" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="9" cy="21" r="2" fill="#5b8def" /><circle cx="23" cy="9" r="2" fill="#2fc4b2" />
    </svg>
  );
}

const LABEL: Record<Status, string> = { queued: "Queued", running: "Running", waiting_approval: "Needs approval", waiting_auth: "Waiting for auth", needs_clarification: "Needs clarification", completed: "Completed",
  partial: "Partially complete", failed: "Failed", cancelled: "Cancelled" };
const TONE: Record<Status, string> = { queued: "text-mute border-line", running: "text-azure border-azure/40", waiting_approval: "text-warn border-warn/40", waiting_auth: "text-warn border-warn/40", needs_clarification: "text-warn border-warn/40",
  completed: "text-ok border-ok/40", partial: "text-warn border-warn/40", failed: "text-bad border-bad/40", cancelled: "text-mute border-line" };

export function StatusBadge({ status }: { status: Status }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${TONE[status]}`}>
      <span className={`h-1.5 w-1.5 rounded-full bg-current ${status === "running" ? "animate-pulse" : ""}`} />{LABEL[status]}
    </span>
  );
}

export const isActive = (s: Status) => s === "queued" || s === "running" || s === "waiting_approval";
export const timeAgo = (ts: number) => {
  const m = Math.floor((Date.now() / 1000 - ts) / 60);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.floor(m / 60)} h ago` : new Date(ts * 1000).toLocaleDateString();
};

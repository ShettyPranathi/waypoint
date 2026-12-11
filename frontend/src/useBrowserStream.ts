import { useEffect, useState } from "react";
import type { BrowserTab, CursorState } from "./types";

export interface BrowserStreamState {
  connected: boolean;
  running: boolean;
  activeTabId: string | null;
  tabs: BrowserTab[];
  screenshot: string | null;
  url: string;
  title: string;
  lastAction: string;
  cursor: CursorState;
}

const initial: BrowserStreamState = {
  connected: false,
  running: false,
  activeTabId: null,
  tabs: [],
  screenshot: null,
  url: "",
  title: "",
  lastAction: "",
  cursor: { x: 640, y: 400, clicking: false, label: "", visible: false },
};

/** Connects to /ws/browser with automatic reconnect to keep tabs, cursor, and live viewport synchronized. */
export function useBrowserStream(): BrowserStreamState {
  const [state, setState] = useState<BrowserStreamState>(initial);

  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (closed) return;
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/browser`);
      ws.onopen = () => setState((s) => ({ ...s, connected: true }));
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        const d = msg.data || {};
        if (msg.type === "browser_state" || msg.type === "tabs_updated" || msg.type === "browser_started" || msg.type === "browser_status") {
          setState((s) => {
            const active = (d.tabs || []).find((t: BrowserTab) => t.active);
            return {
              ...s,
              running: d.running ?? s.running,
              activeTabId: d.active_tab_id ?? s.activeTabId,
              tabs: d.tabs ?? s.tabs,
              url: active?.url || (d.running === false ? "" : s.url),
              title: active?.title || (d.running === false ? "" : s.title),
              lastAction: d.detail || s.lastAction,
            };
          });
        } else if (msg.type === "screenshot") {
          setState((s) => ({
            ...s,
            running: true,
            screenshot: d.image || s.screenshot,
            url: d.url || s.url,
            title: d.title || s.title,
            activeTabId: d.active_tab_id || s.activeTabId,
          }));
        } else if (msg.type === "cursor") {
          setState((s) => ({
            ...s,
            cursor: {
              x: d.x ?? s.cursor.x,
              y: d.y ?? s.cursor.y,
              clicking: !!d.clicking,
              label: d.label || "",
              visible: d.visible ?? true,
            },
          }));
        } else if (msg.type === "browser_action") {
          setState((s) => ({
            ...s,
            running: d.running ?? s.running,
            tabs: d.tabs ?? s.tabs,
            activeTabId: d.active_tab_id ?? s.activeTabId,
            lastAction: d.detail || (d.action ? `${d.action} (${d.status || "ok"})` : s.lastAction),
          }));
        }
      };
      ws.onclose = () => {
        setState((s) => ({ ...s, connected: false }));
        if (!closed) timer = setTimeout(connect, 1500);
      };
      ws.onerror = () => ws?.close();
    };

    connect();
    return () => {
      closed = true;
      if (timer) clearTimeout(timer);
      ws?.close();
    };
  }, []);

  return state;
}

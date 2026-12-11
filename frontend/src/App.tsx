import { useEffect, useState } from "react";
import BrowserWorkspace from "./components/BrowserWorkspace";
import Dashboard from "./components/Dashboard";
import SettingsPage from "./components/SettingsPage";
import TaskView from "./components/TaskView";
import Workspace from "./components/Workspace";
import { Logo } from "./components/ui";

const useHash = () => {
  const [h, setH] = useState(location.hash || "#/");
  useEffect(() => { const f = () => setH(location.hash || "#/"); addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  return h;
};

export default function App() {
  const hash = useHash();
  const go = (h: string) => { location.hash = h; };
  const [draft, setDraft] = useState("");

  // Primary route (#/) is the Chrome-style Waypoint Browser Workspace
  if (hash === "#/" || hash === "") {
    return <BrowserWorkspace go={go} />;
  }

  const taskId = hash.startsWith("#/task/") ? hash.slice(7) : null;
  const nav: [string, string, boolean][] = [
    ["#/", "Browser", false],
    ["#/history", "Task history", hash === "#/history"],
    ["#/new", "Structured task", hash === "#/new"],
    ["#/settings", "Settings", hash === "#/settings"],
  ];

  return (
    <div className="flex h-full flex-col md:flex-row">
      <nav aria-label="Main" className="flex shrink-0 items-center gap-1 border-b border-line bg-panel p-3 md:w-56 md:flex-col md:items-stretch md:border-b-0 md:border-r md:p-4">
        <a href="#/" className="mr-3 flex items-center gap-2.5 md:mb-6 md:mr-0"><Logo /><div className="leading-tight"><div className="font-bold">Waypoint</div>
          <div className="hidden text-xs text-mute md:block">Autonomous browser agent</div></div></a>
        {nav.map(([href, label, active]) => (
          <a key={href} href={href} aria-current={active ? "page" : undefined}
            className={`rounded-md px-3 py-2 text-sm font-medium ${active ? "bg-raised text-accent" : "text-mute hover:text-ink"}`}>{label}</a>))}
      </nav>
      <main className="min-h-0 min-w-0 flex-1 overflow-y-auto scroll-thin">
        {taskId ? <TaskView key={taskId} id={taskId} /> : hash === "#/new" ? <Workspace key={draft} draft={draft} go={go} />
          : hash === "#/settings" ? <SettingsPage /> : <Dashboard go={go} onDraft={setDraft} />}
      </main>
    </div>
  );
}

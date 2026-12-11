import { useCallback, useEffect, useState } from "react";

function sanitizeForSpeech(raw: string): string {
  // Keep spoken responses short and natural; strip JSON blobs or long URLs.
  const noJson = raw.replace(/\{[\s\S]*\}/g, "").trim();
  const clean = (noJson || raw).replace(/https?:\/\/\S+/g, "the webpage").replace(/\s+/g, " ").trim();
  return clean.slice(0, 220);
}

/** Browser Text-to-Speech hook with non-overlapping speech, mute/unmute, and stop controls. */
export function useSpeech() {
  const supported = typeof window !== "undefined" && "speechSynthesis" in window;
  const [muted, setMuted] = useState<boolean>(() => {
    try { return localStorage.getItem("waypoint_tts_muted") === "1"; } catch { return false; }
  });
  const [speaking, setSpeaking] = useState(false);

  const stop = useCallback(() => {
    if (!supported) return;
    try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
    setSpeaking(false);
  }, [supported]);

  const speak = useCallback((text: string) => {
    if (!supported || muted) return;
    const msg = sanitizeForSpeech(text);
    if (!msg) return;
    try {
      window.speechSynthesis.cancel(); // prevent overlapping speech
      const u = new SpeechSynthesisUtterance(msg);
      u.lang = "en-US";
      u.rate = 1.05;
      u.onstart = () => setSpeaking(true);
      u.onend = () => setSpeaking(false);
      u.onerror = () => setSpeaking(false);
      window.speechSynthesis.speak(u);
    } catch {
      setSpeaking(false);
    }
  }, [supported, muted]);

  const toggleMute = useCallback(() => {
    setMuted((prev) => {
      const next = !prev;
      try { localStorage.setItem("waypoint_tts_muted", next ? "1" : "0"); } catch { /* ignore */ }
      if (next && supported) {
        try { window.speechSynthesis.cancel(); } catch { /* ignore */ }
        setSpeaking(false);
      }
      return next;
    });
  }, [supported]);

  useEffect(() => () => stop(), [stop]);

  return { supported, muted, speaking, speak, stop, toggleMute };
}

import { useEffect, useRef, useState } from "react";
import { api } from "../api";

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((ev: any) => void) | null; // eslint-disable-line @typescript-eslint/no-explicit-any
  onerror: ((ev: any) => void) | null;  // eslint-disable-line @typescript-eslint/no-explicit-any
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

function getSpeechCtor(): (new () => SpeechRecognitionLike) | null {
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition || w.webkitSpeechRecognition || null) as (new () => SpeechRecognitionLike) | null;
}

function pickAudioMime(): string {
  if (typeof MediaRecorder === "undefined") return "audio/webm";
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"]) {
    if (MediaRecorder.isTypeSupported(m)) return m;
  }
  return "audio/webm";
}

export interface VoiceInputProps {
  onTranscript: (text: string) => void;
  onSubmit?: () => void;
  onListeningChange?: (listening: boolean) => void;
  disabled?: boolean;
  canSubmit?: boolean;
  compact?: boolean;
}

export default function VoiceInput({ onTranscript, onSubmit, onListeningChange, disabled, canSubmit, compact }: VoiceInputProps) {
  const speechAvailable = typeof window !== "undefined" && !!getSpeechCtor();
  const [mode, setMode] = useState<"speech" | "recorder">(speechAvailable ? "speech" : "recorder");
  const [status, setStatus] = useState<"idle" | "requesting" | "recording" | "transcribing">("idle");
  const [interim, setInterim] = useState("");
  const [error, setError] = useState("");
  const [levels, setLevels] = useState<number[]>([0.15, 0.15, 0.15, 0.15, 0.15, 0.15, 0.15, 0.15]);

  const recogRef = useRef<SpeechRecognitionLike | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number>(0);
  const finalRef = useRef<string>("");
  const cancelledRef = useRef<boolean>(false);
  const chunksRef = useRef<Blob[]>([]);

  const cleanupAudio = () => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = 0;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    audioCtxRef.current?.close().catch(() => {});
    audioCtxRef.current = null;
    setLevels([0.15, 0.15, 0.15, 0.15, 0.15, 0.15, 0.15, 0.15]);
  };

  useEffect(() => {
    onListeningChange?.(status === "recording" || status === "requesting");
  }, [status, onListeningChange]);

  useEffect(() => () => {
    cancelledRef.current = true;
    recogRef.current?.abort();
    if (recorderRef.current && recorderRef.current.state !== "inactive") recorderRef.current.stop();
    cleanupAudio();
  }, []);

  const startMeter = (stream: MediaStream) => {
    try {
      const ctx = new AudioContext();
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 32;
      src.connect(analyser);
      audioCtxRef.current = ctx;
      const data = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteFrequencyData(data);
        const bars = Array.from({ length: 8 }, (_, i) => Math.max(0.15, Math.min(1, (data[i] || 0) / 180)));
        setLevels(bars);
        rafRef.current = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      /* Web Audio meter optional */
    }
  };

  const formatMicError = (err: unknown): string => {
    const name = (err as { name?: string })?.name || "";
    if (name === "NotAllowedError" || name === "PermissionDeniedError") {
      return "Microphone permission was denied. Allow microphone access in your browser settings or type your instruction.";
    }
    if (name === "NotFoundError" || name === "DevicesNotFoundError") {
      return "No microphone was found on this device. Connect a microphone or type your instruction.";
    }
    return `Could not access microphone: ${(err as Error)?.message || "unknown error"}`;
  };

  const startRecording = async () => {
    setError("");
    setInterim("");
    finalRef.current = "";
    cancelledRef.current = false;

    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Microphone recording is not supported in this browser context (requires localhost or HTTPS).");
      return;
    }

    setStatus("requesting");
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      setStatus("idle");
      setError(formatMicError(err));
      return;
    }
    streamRef.current = stream;
    startMeter(stream);

    if (mode === "speech") {
      const Ctor = getSpeechCtor();
      if (!Ctor) {
        cleanupAudio();
        setStatus("idle");
        setError("Web Speech API is unavailable here. Switch to MediaRecorder fallback.");
        return;
      }
      const recog = new Ctor();
      recog.lang = "en-US";
      recog.continuous = true;
      recog.interimResults = true;
      recog.onresult = (ev) => {
        let fin = "";
        let inter = "";
        for (let i = 0; i < ev.results.length; i++) {
          const r = ev.results[i];
          if (r.isFinal) fin += r[0].transcript + " ";
          else inter += r[0].transcript;
        }
        finalRef.current = fin.trim();
        setInterim(inter.trim());
      };
      recog.onerror = (ev) => {
        if (cancelledRef.current) return;
        const code = ev?.error || "unknown";
        if (code === "not-allowed" || code === "service-not-allowed") {
          setMode("recorder");
          setError("Speech recognition permission/service blocked. Switched to MediaRecorder fallback — click mic again or type.");
        } else if (code === "no-speech") {
          setError("No speech detected. Speak clearly or try again.");
        } else if (code === "network") {
          setMode("recorder");
          setError("Web Speech network error in this browser. Switched to MediaRecorder fallback — click mic again or type.");
        } else if (code !== "aborted") {
          setError(`Speech recognition error (${code}).`);
        }
      };
      recog.onend = () => {
        cleanupAudio();
        recogRef.current = null;
        setStatus("idle");
        if (cancelledRef.current) return;
        const combined = (finalRef.current || interim).trim();
        setInterim("");
        if (combined) onTranscript(combined);
        else if (!error) setError("Empty recording: no speech was recognized.");
      };
      recogRef.current = recog;
      try {
        recog.start();
        setStatus("recording");
      } catch (err) {
        cleanupAudio();
        setStatus("idle");
        setError(`Failed to start speech recognition: ${(err as Error).message}`);
      }
      return;
    }

    // MediaRecorder fallback -> POST /api/transcribe
    if (typeof MediaRecorder === "undefined") {
      cleanupAudio();
      setStatus("idle");
      setError("MediaRecorder is not supported in this browser.");
      return;
    }
    const mime = pickAudioMime();
    chunksRef.current = [];
    const rec = new MediaRecorder(stream, { mimeType: mime });
    rec.ondataavailable = (ev) => { if (ev.data.size > 0) chunksRef.current.push(ev.data); };
    rec.onstop = async () => {
      cleanupAudio();
      recorderRef.current = null;
      if (cancelledRef.current) { setStatus("idle"); return; }
      const blob = new Blob(chunksRef.current, { type: mime });
      if (blob.size < 64) {
        setStatus("idle");
        setError("Recording was empty. Hold the microphone on while speaking.");
        return;
      }
      setStatus("transcribing");
      try {
        const b64 = await new Promise<string>((resolve, reject) => {
          const fr = new FileReader();
          fr.onload = () => resolve(String(fr.result || ""));
          fr.onerror = () => reject(new Error("Failed to read recorded audio."));
          fr.readAsDataURL(blob);
        });
        const res = await api.transcribe(b64, mime);
        if (!res.text.trim()) setError("No speech was detected in the recording.");
        else onTranscript(res.text.trim());
      } catch (err) {
        setError((err as Error).message);
      } finally {
        setStatus("idle");
      }
    };
    recorderRef.current = rec;
    rec.start(250);
    setStatus("recording");
  };

  const stopRecording = () => {
    if (recogRef.current) recogRef.current.stop();
    if (recorderRef.current && recorderRef.current.state !== "inactive") recorderRef.current.stop();
  };

  const cancelRecording = () => {
    cancelledRef.current = true;
    setInterim("");
    setError("");
    if (recogRef.current) recogRef.current.abort();
    if (recorderRef.current && recorderRef.current.state !== "inactive") recorderRef.current.stop();
    cleanupAudio();
    setStatus("idle");
  };

  if (compact) {
    return (
      <div className="flex flex-col items-end gap-1">
        <div className="flex items-center gap-1">
          {status === "idle" ? (
            <button type="button" onClick={startRecording} disabled={disabled} title="Start voice input"
              aria-label="Start voice input"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-accent hover:bg-raised disabled:opacity-50">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <rect x="9" y="2" width="6" height="11" rx="3" /><path d="M5 10v2a7 7 0 0 0 14 0v-2" /><line x1="12" y1="19" x2="12" y2="22" />
              </svg>
            </button>
          ) : status === "recording" ? (
            <>
              <button type="button" onClick={stopRecording} title="Stop recording" aria-label="Stop recording"
                className="flex h-8 items-center gap-1.5 rounded-md bg-bad/20 px-2 text-xs font-medium text-bad border border-bad/40">
                <span className="h-2 w-2 animate-pulse rounded-full bg-bad" />Stop
              </button>
              <button type="button" onClick={cancelRecording} title="Cancel recording" className="rounded px-1.5 py-1 text-xs text-mute hover:text-ink">Cancel</button>
            </>
          ) : (
            <span className="px-2 text-xs text-accent">{status === "requesting" ? "Mic…" : "Transcribing…"}</span>
          )}
        </div>
        {status === "recording" && (
          <div className="flex items-center gap-2 rounded border border-accent/30 bg-base px-2 py-1 text-[11px]">
            <div className="flex h-3.5 items-end gap-0.5" aria-label="Audio level">
              {levels.map((lv, i) => (
                <span key={i} className="w-0.5 rounded-full bg-accent" style={{ height: `${Math.round(lv * 12)}px` }} />
              ))}
            </div>
            <span className="max-w-[160px] truncate text-mute">{interim || "Listening…"}</span>
          </div>
        )}
        {error && <div role="alert" className="rounded border border-warn/40 bg-warn/10 px-2 py-1 text-[11px] text-warn">{error}</div>}
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-line bg-base p-3 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {status === "idle" ? (
            <button type="button" onClick={startRecording} disabled={disabled}
              className="btn-primary flex items-center gap-2 text-sm">
              <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-full bg-current" />
              Start voice input
            </button>
          ) : status === "recording" ? (
            <>
              <button type="button" onClick={stopRecording} className="btn-primary flex items-center gap-2 text-sm">
                <span aria-hidden="true" className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-bad" />
                Stop recording
              </button>
              <button type="button" onClick={cancelRecording} className="btn-ghost text-sm">Cancel</button>
            </>
          ) : (
            <span className="text-sm text-accent">
              {status === "requesting" ? "Requesting microphone permission…" : "Transcribing audio…"}
            </span>
          )}

          {onSubmit && status === "idle" && (
            <button type="button" onClick={onSubmit} disabled={disabled || !canSubmit} className="btn-ghost text-sm">
              Submit instruction
            </button>
          )}
        </div>

        <div className="flex items-center gap-2 text-xs text-mute">
          <span>Engine:</span>
          <button type="button" disabled={status !== "idle" || !speechAvailable}
            onClick={() => setMode("speech")}
            className={`rounded px-2 py-1 ${mode === "speech" ? "bg-raised text-accent" : "hover:text-ink"} ${!speechAvailable ? "opacity-40" : ""}`}>
            Web Speech
          </button>
          <button type="button" disabled={status !== "idle"}
            onClick={() => setMode("recorder")}
            className={`rounded px-2 py-1 ${mode === "recorder" ? "bg-raised text-accent" : "hover:text-ink"}`}>
            MediaRecorder
          </button>
        </div>
      </div>

      {status === "recording" && (
        <div className="flex items-center gap-3 rounded border border-accent/30 bg-panel px-3 py-2">
          <div className="flex h-6 items-end gap-1" aria-label="Audio level">
            {levels.map((lv, i) => (
              <span key={i} className="w-1 rounded-full bg-accent transition-all duration-75"
                style={{ height: `${Math.round(lv * 22)}px` }} />
            ))}
          </div>
          <div className="min-w-0 flex-1 text-xs">
            <span className="font-medium text-accent">Listening ({mode === "speech" ? "Web Speech" : "MediaRecorder"})… </span>
            <span className="text-mute">{interim || "Speak your browser instruction clearly."}</span>
          </div>
        </div>
      )}

      {error && (
        <div role="alert" className="rounded border border-warn/40 bg-warn/10 px-3 py-2 text-xs text-warn">
          {error}
        </div>
      )}
    </div>
  );
}

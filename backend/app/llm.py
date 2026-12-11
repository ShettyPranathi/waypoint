"""Provider-agnostic LLM client (Gemini, OpenAI-compatible, Anthropic) with JSON output helpers."""
import asyncio
import base64
import json
import re
import httpx
from .settings import Settings


class LLMError(Exception):
    pass


def parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


class LLMClient:
    def __init__(self, settings: Settings):
        self.s = settings

    async def _post(self, url: str, headers: dict, body: dict) -> dict:
        last = ""
        async with httpx.AsyncClient(timeout=90) as client:
            for attempt in range(4):
                try:
                    r = await client.post(url, headers=headers, json=body)
                except httpx.HTTPError as e:
                    last = f"network error: {e}"
                else:
                    if r.status_code == 200:
                        return r.json()
                    last = f"HTTP {r.status_code}: {r.text[:300]}"
                    if r.status_code not in (429, 500, 502, 503, 504) or attempt >= 1:
                        break
                    m = re.search(r"try again in\s+([0-9]+(?:\.[0-9]+)?)s", r.text, re.I)
                    if m and float(m.group(1)) <= 16:
                        await asyncio.sleep(float(m.group(1)) + 0.5)
                        continue
                await asyncio.sleep(1.5 * (attempt + 1))
        raise LLMError(last)

    async def complete(self, system: str, user: str) -> str:
        s = self.s
        if not s.llm_api_key:
            raise LLMError("No LLM API key configured. Add one in Settings or in backend/.env.")
        if s.llm_provider == "gemini":
            base = s.llm_base_url or "https://generativelanguage.googleapis.com/v1beta"
            data = await self._post(
                f"{base}/models/{s.llm_model}:generateContent",
                {"x-goog-api-key": s.llm_api_key},
                {"systemInstruction": {"parts": [{"text": system}]},
                 "contents": [{"role": "user", "parts": [{"text": user}]}],
                 "generationConfig": {"temperature": s.temperature, "responseMimeType": "application/json"}})
            try:
                return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            except (KeyError, IndexError):
                raise LLMError(f"Unexpected Gemini response: {str(data)[:300]}")
        if s.llm_provider == "openai":
            base = (s.llm_base_url or "https://api.openai.com/v1").rstrip("/")
            data = await self._post(
                f"{base}/chat/completions", {"Authorization": f"Bearer {s.llm_api_key}"},
                {"model": s.llm_model, "temperature": s.temperature,
                 "response_format": {"type": "json_object"},
                 "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            return data["choices"][0]["message"]["content"]
        base = (s.llm_base_url or "https://api.anthropic.com").rstrip("/")
        data = await self._post(
            f"{base}/v1/messages", {"x-api-key": s.llm_api_key, "anthropic-version": "2023-06-01"},
            {"model": s.llm_model, "max_tokens": 4096, "temperature": s.temperature,
             "system": system + "\nRespond with a single JSON object and nothing else.",
             "messages": [{"role": "user", "content": user}]})
        return "".join(b.get("text", "") for b in data["content"])

    async def json(self, system: str, user: str) -> dict:
        """Ask for JSON; retry once with a repair hint if parsing fails."""
        raw = await self.complete(system, user)
        try:
            return parse_json(raw)
        except json.JSONDecodeError:
            raw = await self.complete(system, user + "\n\nYour previous reply was not valid JSON. "
                                                   "Reply with one valid JSON object only.")
            try:
                return parse_json(raw)
            except json.JSONDecodeError as e:
                raise LLMError(f"Model returned invalid JSON: {e}")

    async def transcribe_audio(self, audio_bytes: bytes, mime_type: str) -> str:
        """Transcribe spoken audio using Gemini multimodal generateContent."""
        s = self.s
        if not s.llm_api_key:
            raise LLMError("No LLM API key configured. Add one in Settings or in backend/.env.")
        if s.llm_provider != "gemini":
            raise LLMError(
                f"Backend audio transcription requires the Gemini provider (current: {s.llm_provider}). "
                "Use browser Web Speech API or switch to Gemini."
            )
        base = s.llm_base_url or "https://generativelanguage.googleapis.com/v1beta"
        b64 = base64.b64encode(audio_bytes).decode("ascii")
        data = await self._post(
            f"{base}/models/{s.llm_model}:generateContent",
            {"x-goog-api-key": s.llm_api_key},
            {
                "systemInstruction": {
                    "parts": [{"text": 'Transcribe the spoken English instruction accurately. Return JSON: {"text": "..."}'}]
                },
                "contents": [{
                    "role": "user",
                    "parts": [
                        {"text": "Transcribe this voice instruction accurately into plain text:"},
                        {"inlineData": {"mimeType": mime_type, "data": b64}},
                    ],
                }],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            },
        )
        try:
            raw = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError):
            raise LLMError(f"Unexpected Gemini transcription response: {str(data)[:300]}")
        try:
            parsed = parse_json(raw)
            return str(parsed.get("text", "")).strip()
        except json.JSONDecodeError:
            return raw.strip()

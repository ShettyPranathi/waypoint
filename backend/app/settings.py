"""Runtime settings: defaults <- SQLite saved settings <- .env / environment API key."""
import os
from pathlib import Path
from typing import Literal
from pydantic import BaseModel
from dotenv import load_dotenv
from . import db

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH)


class Settings(BaseModel):
    # LLM
    llm_provider: Literal["gemini", "openai", "anthropic"] = "gemini"
    llm_model: str = "gemini-2.5-flash"
    llm_base_url: str = ""  # optional OpenAI-compatible endpoint
    llm_api_key: str = ""
    temperature: float = 0.2
    # Browser
    headless: bool = False
    viewport_width: int = 1280
    viewport_height: int = 800
    slow_mo_ms: int = 0
    search_url: str = "https://duckduckgo.com/html/?q={query}"
    max_page_chars: int = 6000
    # Limits
    max_iterations: int = 30
    max_retries_per_step: int = 2
    max_replans: int = 2
    action_timeout_ms: int = 10000
    nav_timeout_ms: int = 30000
    task_timeout_s: int = 900
    approval_timeout_s: int = 300
    # Safety
    respect_robots: bool = True
    require_approval: bool = True


def get_settings() -> Settings:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    env_provider = (os.getenv("LLM_PROVIDER") or "").strip()
    env_model = (os.getenv("LLM_MODEL") or "").strip()
    env_base_url = (os.getenv("LLM_BASE_URL") or "").strip()
    env_key = (os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    base = Settings(
        llm_provider=env_provider or "gemini",
        llm_model=env_model or "gemini-flash-latest",
        llm_base_url=env_base_url,
        llm_api_key=env_key,
    )
    saved = db.get_all_settings()
    data = base.model_dump()
    env_overrides = {
        "llm_provider": env_provider,
        "llm_model": env_model,
        "llm_base_url": env_base_url,
        "llm_api_key": env_key,
    }
    for k, v in saved.items():
        if k not in data:
            continue
        if k in env_overrides:
            # Explicit .env / environment LLM config takes precedence over stale SQLite values.
            if not env_overrides[k] and v:
                data[k] = v
        else:
            data[k] = v
    return Settings(**data)


def public_settings() -> dict:
    """Settings for the frontend: the API key is replaced by a boolean."""
    d = get_settings().model_dump()
    d["llm_api_key_set"] = bool(d.pop("llm_api_key"))
    return d


def save_settings(patch: dict) -> None:
    allowed = set(Settings.model_fields)
    clean = {k: v for k, v in patch.items() if k in allowed}
    if not clean.get("llm_api_key"):
        clean.pop("llm_api_key", None)  # empty means "keep the current key"
    Settings(**{**get_settings().model_dump(), **clean})  # validate types
    db.set_settings(clean)

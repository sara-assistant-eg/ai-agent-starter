"""Provider list and runtime settings.

Every provider below speaks the OpenAI Chat Completions API, so one client
class works for all of them. Only `base_url` and the model name change.
That is the whole trick behind "several free providers, one code path".
"""

from __future__ import annotations

import os
from dataclasses import dataclass

try:  # optional: only needed if you use a .env file
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    base_url: str
    api_key_env: str | None
    default_model: str
    key_url: str
    free_note: str


PROVIDERS: dict[str, Provider] = {
    "groq": Provider(
        name="groq",
        label="Groq",
        base_url="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        default_model="openai/gpt-oss-120b",
        key_url="https://console.groq.com/keys",
        free_note="Free plan, no card. Per-model limits on console.groq.com/settings/limits",
    ),
    "gemini": Provider(
        name="gemini",
        label="Google Gemini (AI Studio)",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key_env="GEMINI_API_KEY",
        default_model="gemini-3.8-flash",
        key_url="https://aistudio.google.com/apikey",
        free_note="Free tier covers the Flash / Flash-Lite / Helium models. Check the pricing page.",
    ),
    "openrouter": Provider(
        name="openrouter",
        label="OpenRouter (free models)",
        base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        default_model="z-ai/glm-5.3:free",
        key_url="https://openrouter.ai/keys",
        free_note="Models whose id ends in ':free' cost nothing. 'openrouter/free' auto-picks one.",
    ),
    "ollama": Provider(
        name="ollama",
        label="Ollama (local, no key, no internet)",
        base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
        api_key_env=None,
        default_model="gpt-oss:20b",
        key_url="https://ollama.com/download",
        free_note="Runs on your laptop. `ollama pull gpt-oss:20b` once, then it works offline.",
    ),
}


class ConfigError(RuntimeError):
    """Raised when the setup cannot work, with a message that says how to fix it."""


@dataclass
class Settings:
    provider: str = "groq"
    model: str = ""
    api_key: str = ""
    base_url: str = ""
    temperature: float = 0.2
    max_steps: int = 8
    memory_path: str = "agent_memory.sqlite3"
    verbose: bool = False

    @classmethod
    def from_env(cls, provider: str | None = None, model: str | None = None, **overrides) -> Settings:
        name = (provider or os.environ.get("LLM_PROVIDER") or "groq").strip().lower()
        if name not in PROVIDERS:
            raise ConfigError(
                f"Unknown provider {name!r}. Pick one of: {', '.join(sorted(PROVIDERS))}."
            )
        p = PROVIDERS[name]
        api_key = os.environ.get(p.api_key_env, "") if p.api_key_env else "ollama"
        settings = cls(
            provider=name,
            model=model or os.environ.get("MODEL") or p.default_model,
            api_key=api_key,
            base_url=os.environ.get("BASE_URL") or p.base_url,
            temperature=float(os.environ.get("TEMPERATURE", 0.2)),
            max_steps=int(os.environ.get("AGENT_MAX_STEPS", 8)),
            memory_path=os.environ.get("MEMORY_PATH", "agent_memory.sqlite3"),
            verbose=os.environ.get("AGENT_VERBOSE", "").lower() in {"1", "true", "yes"},
        )
        for key, value in overrides.items():
            if value is not None:
                setattr(settings, key, value)
        settings.validate()
        return settings

    def validate(self) -> None:
        p = PROVIDERS[self.provider]
        if p.api_key_env and not self.api_key:
            raise ConfigError(
                f"Missing {p.api_key_env}.\n"
                f"  1. Get a free key here: {p.key_url}\n"
                f"  2. Copy .env.example to .env and paste the key into {p.api_key_env}\n"
                f"  3. Run again. ({p.free_note})"
            )
        if not self.model:
            raise ConfigError("No model set. Use --model or set MODEL in .env.")

    def describe(self) -> str:
        p = PROVIDERS[self.provider]
        key = "not needed" if not p.api_key_env else ("set" if self.api_key else "MISSING")
        return (
            f"provider={p.name} model={self.model} base_url={self.base_url} "
            f"api_key={key} max_steps={self.max_steps}"
        )

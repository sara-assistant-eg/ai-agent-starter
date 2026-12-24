"""Build the client the agent talks to, and a fake one for tests.

Real providers: one OpenAI-compatible client, pointed at a different base_url.
Tests: MockLLM replays a scripted list of responses so the whole agent loop
can be tested without a network call or an API key.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any

from .config import Settings


def build_client(settings: Settings):
    """Return an OpenAI-compatible client for the configured provider."""
    try:
        from openai import OpenAI
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Install the dependencies first: pip install -r requirements.txt") from exc

    return OpenAI(api_key=settings.api_key, base_url=settings.base_url, timeout=60.0, max_retries=2)


def _message(content: str | None, tool_calls: list[dict] | None = None):
    calls = [
        SimpleNamespace(
            id=call["id"],
            type="function",
            function=SimpleNamespace(name=call["name"], arguments=json.dumps(call.get("args", {}))),
        )
        for call in (tool_calls or [])
    ]
    return SimpleNamespace(content=content, tool_calls=calls or None)


class MockLLM:
    """Stands in for the real client in tests.

    script = [{"tool": "calculate", "args": {"expression": "2+2"}},
              {"content": "The answer is 4."}]
    Each call to `chat.completions.create` pops the next step.
    """

    def __init__(self, script: Sequence[dict[str, Any]]):
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if not self.script:
            step: dict[str, Any] = {"content": "Done."}
        else:
            step = self.script.pop(0)
        if "tool" in step:
            call = {"id": f"call_{len(self.calls)}", "name": step["tool"], "args": step.get("args", {})}
            message = _message(None, [call])
        else:
            message = _message(step.get("content", ""))
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)

"""Command line entry point: python -m agent_starter "your question"."""

from __future__ import annotations

import argparse
import sys

from .agent import AgentError, build_agent
from .config import PROVIDERS, ConfigError, Settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent_starter",
        description="A small AI agent with tools, memory and guardrails.",
    )
    parser.add_argument("message", nargs="*", help="what you want the agent to do")
    parser.add_argument("--provider", choices=sorted(PROVIDERS), help="groq | gemini | openrouter | ollama")
    parser.add_argument("--model", help="model id (defaults to the provider's default)")
    parser.add_argument("--session", default="default", help="memory session name")
    parser.add_argument("--steps", type=int, help="max agent steps")
    parser.add_argument("--verbose", action="store_true", help="show each tool call")
    parser.add_argument("--list-providers", action="store_true", help="print providers and free-key links")
    parser.add_argument("--tools", action="store_true", help="print the tools the agent can call")
    parser.add_argument("--check", action="store_true", help="test the key with one tiny request")
    parser.add_argument("--clear-session", action="store_true", help="forget this session's memory")
    parser.add_argument("--sessions", action="store_true", help="list memory sessions")
    return parser


def _configure_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            encoding = (stream.encoding or "").lower().replace("-", "").replace("_", "")
            if encoding != "utf8":
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_streams()
    args = build_parser().parse_args(argv)

    if args.list_providers:
        for name, p in PROVIDERS.items():
            print(f"{name:11} {p.default_model:28} key: {p.key_url}")
            print(f"{'':11} {p.free_note}")
        return 0

    if args.tools:
        from .tools import default_registry

        for schema in default_registry().schemas():
            fn = schema["function"]
            print(f"- {fn['name']}: {fn['description']}")
        return 0

    try:
        settings = Settings.from_env(provider=args.provider, model=args.model)
        if args.steps:
            settings.max_steps = args.steps
        if args.verbose:
            settings.verbose = True
    except ConfigError as exc:
        print(f"Setup problem:\n{exc}", file=sys.stderr)
        return 2

    agent = build_agent(settings)

    if args.sessions:
        for line in agent.memory.sessions():
            print(line)
        return 0

    if args.clear_session:
        removed = agent.memory.clear(args.session)
        print(f"Cleared {removed} messages from session {args.session!r}.")
        return 0

    if args.check:
        print(settings.describe())
        try:
            reply = agent._call_model([{"role": "user", "content": "Reply with the single word: ok"}])
        except AgentError as exc:
            print(f"Call failed: {exc}", file=sys.stderr)
            return 1
        print("Model replied:", (reply.choices[0].message.content or "").strip()[:80])
        return 0

    message = " ".join(args.message).strip()
    if not message:
        print('Give me something to do, e.g.: python -m agent_starter "what time is it in Cairo?"')
        return 1

    try:
        result = agent.run(message, session_id=args.session)
    except AgentError as exc:
        print(f"Agent error: {exc}", file=sys.stderr)
        return 1

    print(result.text)
    if settings.verbose:
        print(
            f"\n[steps={result.steps} reason={result.stopped_reason} "
            f"tools={len(result.tool_calls)} tokens={result.usage}]",
            file=sys.stderr,
        )
    return 0 if result.stopped_reason == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())

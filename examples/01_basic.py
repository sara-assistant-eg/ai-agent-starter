"""Smallest useful agent: a model, two tools, a loop.

    python examples/01_basic.py "what time is it in Cairo?"
"""

import sys

from agent_starter.agent import build_agent
from agent_starter.config import Settings


def main() -> int:
    question = " ".join(sys.argv[1:]) or "What is 850 * 0.14, and what time is it in Cairo?"
    agent = build_agent(Settings.from_env())
    result = agent.run(question)
    print(result.text)
    print(f"\n({result.steps} steps, {len(result.tool_calls)} tool calls, {result.stopped_reason})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

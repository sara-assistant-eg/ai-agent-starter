"""A small, readable AI agent you can build on.

Seven pieces, one file each:
    config.py      provider + settings
    providers.py   one OpenAI-compatible client for every provider
    tools.py       the tools the agent can call
    memory.py      session memory (SQLite)
    guardrails.py  limits, checks, tripwires
    schemas.py     structured output
    agent.py       the loop that ties it together
"""

from .agent import Agent, AgentResult
from .config import PROVIDERS, Settings
from .memory import SQLiteMemory
from .tools import ToolRegistry, default_registry

__version__ = "0.1.0"
__all__ = [
    "Agent",
    "AgentResult",
    "PROVIDERS",
    "Settings",
    "SQLiteMemory",
    "ToolRegistry",
    "default_registry",
]

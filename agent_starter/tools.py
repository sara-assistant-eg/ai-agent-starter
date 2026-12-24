"""Tools: the hands of the agent.

A tool is three things: a name, a JSON schema that tells the model what
arguments it takes, and a plain Python function that does the work.

Add your own in one block:

    @registry.tool("convert_currency", "Convert an amount between currencies",
                   {"type": "object",
                    "properties": {"amount": {"type": "number"},
                                   "from": {"type": "string"},
                                   "to": {"type": "string"}},
                    "required": ["amount", "from", "to"]})
    def convert_currency(amount: float, from_: str, to: str) -> str:
        ...
"""

from __future__ import annotations

import ast
import datetime as dt
import operator
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DATA_DIR = (Path(__file__).resolve().parent.parent / "data").resolve()


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., str]

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    # -- registration ---------------------------------------------------
    def add(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool {tool.name!r} is already registered")
        self._tools[tool.name] = tool

    def tool(self, name: str, description: str, parameters: dict[str, Any]):
        """Decorator form of `add`."""

        def decorator(func: Callable[..., str]) -> Callable[..., str]:
            self.add(Tool(name, description, parameters, func))
            return func

        return decorator

    # -- reading --------------------------------------------------------
    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    # -- running --------------------------------------------------------
    def run(self, name: str, arguments: dict[str, Any]) -> str:
        if name not in self._tools:
            return f"ERROR: unknown tool {name!r}. Available: {', '.join(self.names())}"
        try:
            result = self._tools[name].func(**arguments)
        except TypeError as exc:
            return f"ERROR: bad arguments for {name}: {exc}"
        except Exception as exc:  # the model gets to see the error and try again
            return f"ERROR: {type(exc).__name__}: {exc}"
        return result if isinstance(result, str) else str(result)


# ---------------------------------------------------------------- tools ---

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def safe_eval(expression: str) -> float:
    """Evaluate arithmetic without eval(): numbers, + - * / // % ** and parentheses."""

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 64:
                raise ValueError("exponent too large")
            return _BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](walk(node.operand))
        raise ValueError(f"not allowed in an expression: {type(node).__name__}")

    return walk(ast.parse(expression, mode="eval"))


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()

    @registry.tool(
        "get_current_time",
        "Current date and time in a named timezone, e.g. Africa/Cairo.",
        {
            "type": "object",
            "properties": {"timezone": {"type": "string", "description": "IANA timezone"}},
            "required": [],
        },
    )
    def get_current_time(timezone: str = "Africa/Cairo") -> str:
        try:
            tz = ZoneInfo(timezone)
        except ZoneInfoNotFoundError:
            try:
                ZoneInfo("UTC")
            except ZoneInfoNotFoundError:
                return (
                    "ERROR: timezone database is missing. Run `pip install tzdata` and retry; "
                    "also check that the timezone name is valid."
                )
            return f"ERROR: unknown timezone {timezone!r}"
        except Exception:
            return f"ERROR: unknown timezone {timezone!r}"
        now = dt.datetime.now(tz)
        return now.strftime("%Y-%m-%d %H:%M (%A) ") + timezone

    @registry.tool(
        "calculate",
        "Evaluate a math expression. Use this instead of doing arithmetic yourself.",
        {
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "e.g. (850*0.14)+12"}},
            "required": ["expression"],
        },
    )
    def calculate(expression: str) -> str:
        value = safe_eval(expression)
        if value == int(value):
            return str(int(value))
        return f"{value:.10g}"

    @registry.tool(
        "wikipedia_summary",
        "Look up a topic on Wikipedia and return the first paragraph. Free, no API key.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "lang": {"type": "string", "description": "ar, en, ... default ar"},
            },
            "required": ["query"],
        },
    )
    def wikipedia_summary(query: str, lang: str = "ar") -> str:
        import requests

        headers = {"User-Agent": "ai-agent-starter/0.1 (learning project)"}
        search = requests.get(
            f"https://{lang}.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": 1,
                "format": "json",
            },
            headers=headers,
            timeout=20,
        )
        search.raise_for_status()
        hits = search.json().get("query", {}).get("search", [])
        if not hits:
            return f"No Wikipedia article found for {query!r} in {lang}."
        title = hits[0]["title"]
        page = requests.get(
            f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(title)}",
            headers=headers,
            timeout=20,
        )
        page.raise_for_status()
        extract = page.json().get("extract") or "(no summary)"
        return f"{title}: {extract}"[:1500]

    @registry.tool(
        "read_data_file",
        "Read a text or CSV file from the repo's data/ folder. Paths outside data/ are refused.",
        {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "file name inside data/"}},
            "required": ["path"],
        },
    )
    def read_data_file(path: str) -> str:
        target = (DATA_DIR / path).resolve()
        if target != DATA_DIR and DATA_DIR not in target.parents:
            raise ValueError(f"refusing to read outside {DATA_DIR}")
        if not target.is_file():
            raise FileNotFoundError(path)
        text = target.read_text(encoding="utf-8", errors="replace")
        return text[:4000]

    return registry


def default_registry() -> ToolRegistry:
    return build_default_registry()

from zoneinfo import ZoneInfo as SystemZoneInfo
from zoneinfo import ZoneInfoNotFoundError

import pytest

from agent_starter.tools import ToolRegistry, default_registry, safe_eval


def test_calculator_does_math():
    registry = default_registry()
    assert registry.run("calculate", {"expression": "(850*0.14)+12"}) == "131"


def test_calculator_refuses_code():
    with pytest.raises(ValueError):
        safe_eval("__import__('os').system('ls')")


def test_calculator_rejects_huge_exponent():
    with pytest.raises(ValueError):
        safe_eval("9 ** 9999")


def test_time_tool_returns_timezone():
    out = default_registry().run("get_current_time", {"timezone": "Africa/Cairo"})
    assert "Africa/Cairo" in out and out[:4].isdigit()


def test_time_tool_reports_missing_timezone_database(monkeypatch):
    def zoneinfo_without_database(_timezone):
        raise ZoneInfoNotFoundError("zone database unavailable")

    monkeypatch.setattr("agent_starter.tools.ZoneInfo", zoneinfo_without_database)
    out = default_registry().run("get_current_time", {"timezone": "Africa/Cairo"})

    assert "timezone database is missing" in out
    assert "pip install tzdata" in out


def test_time_tool_reports_unknown_zone_when_database_is_available(monkeypatch):
    def zoneinfo_with_unknown_key(timezone):
        if timezone == "Mars/Phobos":
            raise ZoneInfoNotFoundError(timezone)
        return SystemZoneInfo(timezone)

    monkeypatch.setattr("agent_starter.tools.ZoneInfo", zoneinfo_with_unknown_key)
    out = default_registry().run("get_current_time", {"timezone": "Mars/Phobos"})

    assert out == "ERROR: unknown timezone 'Mars/Phobos'"


def test_unknown_tool_returns_error_string():
    out = ToolRegistry().run("nope", {})
    assert out.startswith("ERROR: unknown tool")


def test_tool_that_raises_is_reported_not_crashed():
    from agent_starter.tools import Tool

    registry = ToolRegistry()

    registry.add(Tool("boom", "raises", {"type": "object", "properties": {}}, lambda **_: 1 / 0))
    assert registry.run("boom", {}).startswith("ERROR: ZeroDivisionError")


def test_file_tool_refuses_traversal():
    out = default_registry().run("read_data_file", {"path": "../../etc/passwd"})
    assert out.startswith("ERROR")


def test_file_tool_reads_data_dir():
    out = default_registry().run("read_data_file", {"path": "expenses.csv"})
    assert "category" in out and "food" in out


def test_schema_shape():
    schema = default_registry().schemas()[0]
    assert schema["type"] == "function"
    assert {"name", "description", "parameters"} <= set(schema["function"])

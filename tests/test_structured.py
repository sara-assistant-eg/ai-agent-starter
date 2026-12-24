import json

import pytest

from agent_starter.agent import Agent, AgentError
from agent_starter.memory import SQLiteMemory
from agent_starter.providers import MockLLM
from agent_starter.schemas import TravelPlan
from agent_starter.tools import ToolRegistry


def build(script, tmp_path):
    return Agent(
        client=MockLLM(script),
        model="mock-model",
        tools=ToolRegistry(),
        memory=SQLiteMemory(tmp_path / "m.sqlite3"),
    )


def test_valid_json_becomes_a_model(tmp_path):
    plan = {
        "destination": "Alexandria, Egypt",
        "days": 3,
        "budget_usd": 400,
        "summary": "Three days by the sea.",
        "steps": ["Library", "Qaitbay", "Corniche"],
    }
    agent = build([{"content": json.dumps(plan)}], tmp_path)
    result = agent.run_structured("plan a trip", TravelPlan)
    assert isinstance(result, TravelPlan)
    assert result.days == 3


def test_bad_json_is_retried(tmp_path):
    good = {"destination": "Cairo", "days": 2, "budget_usd": 100, "summary": "ok", "steps": []}
    agent = build([{"content": "not json at all"}, {"content": json.dumps(good)}], tmp_path)
    result = agent.run_structured("plan a trip", TravelPlan)
    assert result.destination == "Cairo"


def test_gives_up_after_retries(tmp_path):
    agent = build([{"content": "{}"}, {"content": "{}"}], tmp_path)
    with pytest.raises(AgentError):
        agent.run_structured("plan a trip", TravelPlan, retries=1)

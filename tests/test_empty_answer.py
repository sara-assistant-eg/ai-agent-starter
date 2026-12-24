"""An empty model turn never reaches the user."""

import importlib

from agent_starter.agent import Agent
from agent_starter.memory import SQLiteMemory
from agent_starter.providers import MockLLM
from agent_starter.tools import default_registry


def make_agent(script, path):
    client = MockLLM(script)
    agent = Agent(
        client=client,
        model="mock-model",
        tools=default_registry(),
        memory=SQLiteMemory(path),
    )
    return agent, client


def test_empty_reply_is_retried_once_without_tools(tmp_path):
    agent, client = make_agent([{"content": "   "}, {"content": "معلومة مختصرة."}], tmp_path / "m.sqlite3")

    result = agent.run("مين مصطفى نعيم؟")

    assert result.text == "معلومة مختصرة."
    assert len(client.calls) == 2
    assert "tools" not in client.calls[1]  # the retry cannot start another tool loop


def test_two_empty_replies_end_as_an_empty_turn(tmp_path):
    agent, _ = make_agent([{"content": ""}, {"content": ""}], tmp_path / "m.sqlite3")

    result = agent.run("سؤال")

    assert result.text == ""
    assert result.stopped_reason == "empty"


def test_web_layer_replaces_an_empty_turn():
    chat = importlib.import_module("api.chat")

    class Result:
        text = "   "
        stopped_reason = "empty"

    assert chat._answer_text(Result()) == chat.EMPTY_ANSWER

    class Looping:
        text = ""
        stopped_reason = "max_steps"

    assert chat._answer_text(Looping()) == chat.STEP_ANSWER

    class Fine:
        text = "الساعة 10."
        stopped_reason = "done"

    assert chat._answer_text(Fine()) == "الساعة 10."

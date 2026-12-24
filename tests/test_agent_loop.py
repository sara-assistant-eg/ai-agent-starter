from agent_starter.agent import Agent, AgentResult
from agent_starter.guardrails import Guardrails, Limits
from agent_starter.memory import SQLiteMemory
from agent_starter.providers import MockLLM
from agent_starter.tools import default_registry


def make_agent(script, **kwargs):
    memory = SQLiteMemory(kwargs.pop("memory_path"))
    client = MockLLM(script)
    agent = Agent(
        client=client,
        model="mock-model",
        tools=kwargs.pop("tools", default_registry()),
        memory=memory,
        **kwargs,
    )
    return agent, client, memory


def test_tool_call_then_answer(tmp_path):
    agent, client, memory = make_agent(
        [
            {"tool": "calculate", "args": {"expression": "6*7"}},
            {"content": "It is 42."},
        ],
        memory_path=tmp_path / "m.sqlite3",
    )
    result = agent.run("what is 6 times 7?")
    assert isinstance(result, AgentResult)
    assert result.text == "It is 42."
    assert result.stopped_reason == "done"
    assert result.steps == 2
    assert result.tool_calls[0]["name"] == "calculate"
    assert result.tool_calls[0]["result"] == "42"
    # the tool result was fed back to the model
    second_call_messages = client.calls[1]["messages"]
    assert any(m["role"] == "tool" and m["content"] == "42" for m in second_call_messages)
    # memory holds user, assistant(tool call), tool, assistant(answer)
    assert [m["role"] for m in memory.history("default")] == ["user", "assistant", "tool", "assistant"]


def test_step_limit_stops_the_loop(tmp_path):
    script = [{"tool": "get_current_time", "args": {}} for _ in range(5)]
    agent, _, _ = make_agent(script, memory_path=tmp_path / "m.sqlite3", max_steps=3)
    result = agent.run("keep going")
    assert result.stopped_reason == "max_steps"
    assert result.steps == 3


def test_tool_budget_tripwire(tmp_path):
    script = [{"tool": "get_current_time", "args": {}} for _ in range(5)]
    agent, _, _ = make_agent(
        script,
        memory_path=tmp_path / "m.sqlite3",
        guardrails=Guardrails(Limits(max_tool_calls=1)),
        max_steps=5,
    )
    result = agent.run("keep going")
    assert result.stopped_reason == "guardrail"


def test_unknown_tool_does_not_crash(tmp_path):
    agent, _, _ = make_agent(
        [{"tool": "delete_everything", "args": {}}, {"content": "I could not do that."}],
        memory_path=tmp_path / "m.sqlite3",
    )
    result = agent.run("do something")
    assert result.text == "I could not do that."
    assert result.tool_calls[0]["result"].startswith("ERROR: unknown tool")


def test_memory_carries_between_runs(tmp_path):
    path = tmp_path / "m.sqlite3"
    agent, _, _ = make_agent([{"content": "noted"}], memory_path=path)
    agent.run("remember: my name is Mostafa", session_id="s1")
    agent2, client2, _ = make_agent([{"content": "yes, Mostafa"}], memory_path=path)
    agent2.run("what is my name?", session_id="s1")
    sent = client2.calls[0]["messages"]
    assert any("Mostafa" in (m.get("content") or "") for m in sent if m["role"] == "user")

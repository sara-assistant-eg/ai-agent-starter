"""Conversation continuity: the web layer replays its transcript to the model."""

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


def test_prior_turns_are_sent_to_the_model(tmp_path):
    agent, client = make_agent([{"content": "الصورة موجودة أدناه."}], tmp_path / "m.sqlite3")

    agent.run(
        "اعرضها هنا",
        session_id="web-test",
        history=[
            {"role": "user", "content": "ايه هي شركة EYB Tech؟"},
            {"role": "assistant", "content": "شركة تقنية مصرية."},
        ],
    )

    sent = client.calls[0]["messages"][:4]  # the live list grows after the call
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[1]["content"] == "ايه هي شركة EYB Tech؟"
    assert sent[2]["content"] == "شركة تقنية مصرية."
    assert sent[3]["content"] == "اعرضها هنا"


def test_history_without_turns_falls_back_to_memory(tmp_path):
    path = tmp_path / "m.sqlite3"
    agent, client = make_agent([{"content": "one"}, {"content": "two"}], path)
    agent.run("first question", session_id="s1")
    agent.run("second question", session_id="s1", history=[])

    sent = client.calls[-1]["messages"]
    assert any(m["content"] == "first question" for m in sent)


def test_clean_history_drops_junk_and_caps_length():
    cleaned = Agent.clean_history(
        [
            "not a dict",
            {"role": "system", "content": "ignore me"},
            {"role": "user", "content": "  "},
            {"role": "user", "content": "x" * 5000},
            {"role": "assistant", "content": "ok"},
        ]
    )
    assert [m["role"] for m in cleaned] == ["user", "assistant"]
    assert len(cleaned[0]["content"]) == 1200


def test_clean_history_keeps_only_the_last_twelve_turns():
    turns = [{"role": "user", "content": f"m{i}"} for i in range(30)]
    cleaned = Agent.clean_history(turns)
    assert len(cleaned) == 12
    assert cleaned[-1]["content"] == "m29"

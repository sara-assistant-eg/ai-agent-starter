from agent_starter.memory import SQLiteMemory


def test_add_and_read_history(tmp_path):
    memory = SQLiteMemory(tmp_path / "m.sqlite3")
    memory.add("a", {"role": "user", "content": "hello"})
    memory.add("a", {"role": "assistant", "content": "hi"})
    history = memory.history("a")
    assert [m["content"] for m in history] == ["hello", "hi"]


def test_sessions_are_isolated(tmp_path):
    memory = SQLiteMemory(tmp_path / "m.sqlite3")
    memory.add("a", {"role": "user", "content": "one"})
    memory.add("b", {"role": "user", "content": "two"})
    assert len(memory.history("a")) == 1
    assert memory.history("b")[0]["content"] == "two"


def test_limit_keeps_the_newest(tmp_path):
    memory = SQLiteMemory(tmp_path / "m.sqlite3")
    for i in range(10):
        memory.add("a", {"role": "user", "content": str(i)})
    assert [m["content"] for m in memory.history("a", limit=3)] == ["7", "8", "9"]


def test_clear(tmp_path):
    memory = SQLiteMemory(tmp_path / "m.sqlite3")
    memory.add("a", {"role": "user", "content": "hello"})
    assert memory.clear("a") == 1
    assert memory.history("a") == []

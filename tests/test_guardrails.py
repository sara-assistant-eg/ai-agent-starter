import pytest

from agent_starter.guardrails import GuardrailError, Guardrails, Limits, Tripwire


def test_long_input_is_refused():
    with pytest.raises(GuardrailError):
        Guardrails(Limits(max_input_chars=10)).check_input("x" * 11)


def test_path_traversal_is_a_tripwire():
    with pytest.raises(Tripwire):
        Guardrails().check_tool_call("read_data_file", {"path": "../../etc/passwd"}, 0)


def test_tool_allowlist():
    with pytest.raises(GuardrailError):
        Guardrails(allowed_tools={"calculate"}).check_tool_call("read_data_file", {"path": "a"}, 0)


def test_tool_call_budget():
    with pytest.raises(Tripwire):
        Guardrails(Limits(max_tool_calls=2)).check_tool_call("calculate", {"expression": "1+1"}, 2)


def test_output_with_a_key_is_stopped():
    with pytest.raises(Tripwire):
        Guardrails().check_output("here is the key gsk_" + "a" * 30)


def test_redact_pii():
    text = Guardrails.redact("mail me at someone@example.com")
    assert "someone@example.com" not in text


def test_output_is_truncated():
    out = Guardrails(Limits(max_output_chars=20)).check_output("y" * 100)
    assert "truncated" in out

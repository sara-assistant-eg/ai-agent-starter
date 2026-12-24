import io
import sys

from agent_starter.cli import main


def test_main_reconfigures_non_utf8_streams_for_arabic_output(monkeypatch):
    stdout_buffer = io.BytesIO()
    stderr_buffer = io.BytesIO()
    stdout = io.TextIOWrapper(stdout_buffer, encoding="cp1252")
    stderr = io.TextIOWrapper(stderr_buffer, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)

    assert main(["--list-providers"]) == 0
    print("مرحبا بالعربية", file=sys.stdout)
    print("خطأ بالعربية", file=sys.stderr)
    stdout.flush()
    stderr.flush()

    assert stdout.encoding.lower() == "utf-8"
    assert stderr.encoding.lower() == "utf-8"
    assert "مرحبا بالعربية" in stdout_buffer.getvalue().decode("utf-8")
    assert "خطأ بالعربية" in stderr_buffer.getvalue().decode("utf-8")

import sys

from milk_man import app


def test_scan_requests_default_to_django(monkeypatch):
    monkeypatch.setattr(
        app,
        "command_main",
        lambda command, args: (command, args),
    )

    assert app.execute_request("scan this project") == ("scan", ["django"])
    assert app.execute_request("scan") == ("scan", ["django"])
    assert app.execute_request("/scan django") == ("scan", ["django"])
    assert app.execute_request("scan --resolve") == ("scan", ["django", "--resolve"])
    assert app.execute_request("scan this project --resolve") == (
        "scan",
        ["django", "--resolve"],
    )


def test_execute_request_handles_windows_paths(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    recorded = []
    monkeypatch.setattr(
        app,
        "command_main",
        lambda command, args: recorded.append((command, args)),
    )

    # Standard Windows path with backslashes
    app.execute_request(r"path C:\Users\lenhad\my_project")
    assert recorded[-1] == ("path", [r"C:\Users\lenhad\my_project"])

    # Trailing backslash on Windows should not raise ValueError
    app.execute_request(r"path C:\test\\")
    assert recorded[-1] == ("path", [r"C:\test\\"])

    # Quoted path with spaces
    app.execute_request('path "C:\\Program Files\\app"')
    assert recorded[-1] == ("path", ["C:\\Program Files\\app"])


def _run_repl(monkeypatch, lines, command_main):
    """Run app.main() on the given input lines; return everything it printed."""
    from rich.console import Console

    inputs = iter(lines)
    console = Console(record=True, width=200)
    monkeypatch.setattr(console, "input", lambda prompt: next(inputs))
    monkeypatch.setattr(app, "console", console)
    monkeypatch.setattr(app, "command_main", command_main)
    app.main()
    return console.export_text()


def test_repl_survives_a_command_that_raises(monkeypatch):
    calls = []

    def command_main(command, args):
        calls.append(command)
        if command == "boom":
            raise RuntimeError("proxy [bold]exploded")
        return "still alive"

    output = _run_repl(monkeypatch, ["boom", "status", "exit"], command_main)

    assert calls == ["boom", "status"]
    assert "Error: proxy [bold]exploded" in output
    assert "still alive" in output


def test_repl_cancels_a_command_on_ctrl_c(monkeypatch):
    def command_main(command, args):
        if command == "slow":
            raise KeyboardInterrupt
        return "next one ran"

    output = _run_repl(monkeypatch, ["slow", "fast", "exit"], command_main)

    assert "Cancelled." in output
    assert "next one ran" in output

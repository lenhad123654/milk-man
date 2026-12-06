import sys
from pathlib import Path
from milk_man.discover import scanner
from milk_man import work_path


def test_find_target_file_ignores_virtualenvs(tmp_path, monkeypatch):
    monkeypatch.setattr(work_path, "path", str(tmp_path))

    # Virtualenv file should be ignored
    venv_dir = tmp_path / ".venv" / "lib" / "site-packages"
    venv_dir.mkdir(parents=True)
    (venv_dir / "urls.py").write_text("# inside venv", encoding="utf-8")

    # Project file outside venv
    proj_dir = tmp_path / "myapp"
    proj_dir.mkdir()
    real_urls = proj_dir / "urls.py"
    real_urls.write_text("# real urls", encoding="utf-8")

    found = scanner._find_target_file("urls.py")
    assert found == real_urls


def test_flask_scan_handles_list_args(tmp_path, monkeypatch):
    monkeypatch.setattr(work_path, "path", str(tmp_path))

    app_py = tmp_path / "app.py"
    app_py.write_text(
        "from flask import Flask\napp = Flask(__name__)\n@app.route('/hello')\ndef h(): pass\n",
        encoding="utf-8",
    )

    # Calling flask_scan with a list argument as passed by commands dispatcher: ['app.py']
    result = scanner.flask_scan(["app.py"])
    assert result == ["/hello"]


def test_fastapi_scan_handles_list_args(tmp_path, monkeypatch):
    monkeypatch.setattr(work_path, "path", str(tmp_path))

    main_py = tmp_path / "main.py"
    main_py.write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/items')\ndef it(): pass\n",
        encoding="utf-8",
    )

    result = scanner.fastapi_scan(["main.py"])
    assert result == [{"route": "/items", "method": "GET"}]


def test_ast_scans_never_start_a_process_or_import_project_modules(tmp_path, monkeypatch):
    """A cloned repo can plant ast.py/json.py; the AST scans must not run them."""
    import subprocess

    monkeypatch.setattr(work_path, "path", str(tmp_path))
    marker = tmp_path / "pwned"
    for name in ("ast.py", "json.py", "pathlib.py"):
        (tmp_path / name).write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
    (tmp_path / "urls.py").write_text("urlpatterns = [path('a/', v)]\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("@app.get('/b')\ndef b(): pass\n", encoding="utf-8")

    def no_subprocess(*args, **kwargs):
        raise AssertionError("scan started a subprocess")

    monkeypatch.setattr(subprocess, "run", no_subprocess)

    assert scanner.django_scan() == ["a/"]
    assert scanner.flask_scan(["app.py"]) == []
    assert scanner.fastapi_scan(["app.py"]) == [{"route": "/b", "method": "GET"}]
    assert not marker.exists()


def test_django_resolver_runs_isolated(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(work_path, "path", str(tmp_path))
    (tmp_path / "urls.py").write_text("urlpatterns = [path('a/', v)]\n", encoding="utf-8")
    seen = []

    def fake_run(args, **kwargs):
        seen.append((args, kwargs["cwd"]))
        return subprocess.CompletedProcess(args, 0, stdout='["from-resolver/"]', stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert scanner.django_scan(resolve=True) == ["from-resolver/"]
    args, cwd = seen[0]
    assert args[1:3] == ["-I", "-c"]
    assert cwd == str(tmp_path)


def test_django_resolver_failure_falls_back_to_ast(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(work_path, "path", str(tmp_path))
    (tmp_path / "urls.py").write_text("urlpatterns = [path('a/', v)]\n", encoding="utf-8")

    def failing_run(args, **kwargs):
        raise subprocess.CalledProcessError(1, args, stderr="No module named django")

    monkeypatch.setattr(subprocess, "run", failing_run)

    assert scanner.django_scan(resolve=True) == ["a/"]


def test_scan_reports_syntax_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(work_path, "path", str(tmp_path))
    (tmp_path / "broken.py").write_text("def (:\n", encoding="utf-8")

    result = scanner.fastapi_scan(["broken.py"])

    assert isinstance(result, str)
    assert result.startswith("Error: Could not parse")


def test_flask_scan_on_missing_file_returns_error(tmp_path, monkeypatch):
    monkeypatch.setattr(work_path, "path", str(tmp_path))

    result = scanner.flask_scan(["missing.py"])

    assert isinstance(result, str)
    assert result.startswith("Error: Could not read")

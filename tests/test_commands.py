"""Tests for milk_man.commands.main dispatch output."""

import pytest

from milk_man import commands


def test_import_lists_each_operation_with_its_method(write_spec):
    spec_path = write_spec(
        {
            "/pets/{petId}": {
                "get": {"responses": {"200": {"description": "ok"}}},
                "delete": {"responses": {"204": {"description": "gone"}}},
            }
        }
    )

    result = commands.main("import", [str(spec_path)])

    assert result == ["GET /pets/**var**", "DELETE /pets/**var**"]


def test_scan_django_runs_resolver_only_with_flag(fake_project, monkeypatch):
    calls = []
    monkeypatch.setattr(
        commands, "django_scan", lambda resolve=False: calls.append(resolve) or []
    )

    commands.main("scan", ["django"])
    commands.main("scan", ["django", "--resolve"])

    assert calls == [False, True]


def test_inspect_after_scan_django_lists_methodless_routes(fake_project):
    (fake_project / "urls.py").write_text(
        "urlpatterns = [path('api/users/', v), path('health/', v)]\n", encoding="utf-8"
    )

    assert commands.main("scan", ["django"]) == ["api/users/", "health/"]
    assert commands.main("inspect", []) == ["'/api/users' [ANY]", "'/health' [ANY]"]


def test_scan_unknown_framework_returns_error(fake_project):
    result = commands.main("scan", ["rails"])

    assert result == "Error: Unknown framework: rails. Use django, flask or fastapi."


@pytest.mark.parametrize("framework", ["flask", "fastapi"])
def test_scan_empty_result_does_not_crash(fake_project, framework):
    (fake_project / "app.py").write_text("print('no routes here')\n", encoding="utf-8")

    assert commands.main("scan", [framework]) == []


def test_scan_django_error_is_not_double_prefixed(fake_project):
    result = commands.main("scan", ["django"])

    assert result == "Error: No urls.py file found in the project directory."

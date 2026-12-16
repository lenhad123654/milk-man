"""Tests for milk_man.commands.main dispatch output."""

import pytest

from milk_man import commands
from milk_man.db.model import new_endpoint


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
        "milk_man.commands.scan.django_scan",
        lambda resolve=False: calls.append(resolve) or [],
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


def test_compare_reports_every_endpoint_or_one_route(seed_endpoints):
    seed_endpoints(
        [
            new_endpoint("/orders", "POST", live_traffic=True),
            new_endpoint("/users", "GET", imported=True),
        ]
    )
    note = "Note: no source scan, so code checks were skipped"
    orders = ["POST /orders", "  exists in traffic, not in spec"]
    users = ["GET /users", "  exists in spec, not in traffic"]

    assert commands.main("compare", []) == [note, *orders, *users]
    assert commands.main("compare", ["/users"]) == [note, *users]


def test_compare_with_nothing_stored_returns_empty_list(fake_project):
    assert commands.main("compare", []) == []


def test_compare_unknown_route_returns_error(fake_project):
    result = commands.main("compare", ["/nope"])

    assert result == "Error: No endpoint found for route '/nope'."


def test_compare_is_documented_in_help():
    assert "compare [route]" in commands.main("help", [])
    assert commands.main("help", ["compare"]).startswith("Usage: compare [route]")


@pytest.mark.parametrize(
    ("args", "method"),
    [
        (["/users/{id}", "PUT"], "PUT"),
        (["users/**var**/", "put"], "PUT"),
        (["/users/{id}"], "GET"),
    ],
)
def test_inspect_details_takes_a_route_and_optional_method(seed_endpoints, args, method):
    seed_endpoints([new_endpoint("/users/{id}", m, imported=True) for m in ("GET", "PUT")])

    assert commands.main("inspect", ["details", *args])["method"] == method


def test_inspect_details_unknown_method_returns_error(seed_endpoints):
    seed_endpoints([new_endpoint("/users", "GET", imported=True)])

    result = commands.main("inspect", ["details", "/users", "DELETE"])

    assert result == "Error: No endpoint found for route '/users'."


@pytest.mark.parametrize(
    "topic",
    ["scan", "import", "traffic", "inspect", "compare", "test", "file", "path", "set", "help", "exit"],
)
def test_every_command_is_listed_and_has_its_own_help(topic):
    overview = commands.main("help", [])

    assert f"\n  {topic}" in overview
    assert commands.main("help", [topic]).startswith(f"Usage: {topic}")


@pytest.mark.parametrize(
    ("alias", "topic"), [("openapi", "import"), ("discover", "scan"), ("quit", "exit")]
)
def test_help_accepts_command_aliases(alias, topic):
    assert commands.main("help", [alias]) == commands.main("help", [topic])

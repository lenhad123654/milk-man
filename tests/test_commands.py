"""Tests for milk_man.commands.main dispatch output."""

import pytest

from milk_man import commands, config, work_path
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


def test_help_unknown_topic_returns_error():
    assert commands.main("help", ["Nope"]) == "Error: Unknown help topic: Nope"


@pytest.mark.parametrize(
    ("command", "args", "error"),
    [
        ("import", [], "Error: No specification path provided."),
        ("inspect", ["details"], "Error: No route provided for 'inspect details'."),
        ("inspect", ["nope"], "Error: Unknown inspect command: nope"),
        ("traffic", [], "Error: No subcommand provided for 'traffic'."),
        ("traffic", ["nope"], "Error: Unknown traffic command: nope"),
        ("traffic", ["open", "abc"], "Error: Invalid client port specified."),
        ("set", [], "Error: No args provided for 'set'."),
        ("set", ["nope"], "Error: Unknown setting: nope"),
        ("file", [], "Error: No args provided for 'file'."),
        ("file", ["nope"], "Error: Unknown file command: nope"),
    ],
)
def test_bad_arguments_return_an_error(fake_project, command, args, error):
    assert commands.main(command, args) == error


def test_import_missing_file_returns_error(fake_project):
    result = commands.main("import", [str(fake_project / "missing.json")])

    assert isinstance(result, str)
    assert result.startswith("Error: ")


def test_inspect_with_nothing_stored_returns_empty_list(fake_project):
    assert commands.main("inspect", []) == []
    assert commands.main("inspect", ["all"]) == []


@pytest.fixture
def proxy_calls(monkeypatch):
    """Replace the proxy controls, so no process starts, and record their calls."""
    calls = []

    def app_choices(choice, port):
        calls.append((choice, port))
        return f"{choice} result"

    monkeypatch.setattr("milk_man.commands.traffic.app_choices", app_choices)
    monkeypatch.setattr("milk_man.commands.traffic.proxy_port", lambda: 12345)
    monkeypatch.setattr("milk_man.commands.traffic.proxy_is_listening", lambda port: False)
    monkeypatch.setattr("milk_man.commands.traffic.get_client_port", lambda: 8000)
    return calls


@pytest.mark.parametrize(("args", "port"), [([], 8000), (["3000"], 3000)])
def test_traffic_open_forwards_to_the_given_or_configured_port(proxy_calls, args, port):
    result = commands.main("traffic", ["open", *args])

    assert result == f"Traffic proxy opened on port 12345, forwarding to port {port}."
    assert proxy_calls == [("open", port)]


def test_traffic_open_does_not_start_a_second_proxy(proxy_calls, monkeypatch):
    monkeypatch.setattr("milk_man.commands.traffic.proxy_is_listening", lambda port: True)

    result = commands.main("traffic", ["open"])

    assert result.startswith("Traffic proxy is already running on port 12345")
    assert proxy_calls == []


def test_traffic_close_and_status(proxy_calls):
    assert commands.main("traffic", ["close"]) == "Traffic proxy closed."
    assert commands.main("traffic", ["status"]) == "status result"
    assert proxy_calls == [("close", 0), ("status", 0)]


def test_set_port_changes_the_client_port(monkeypatch):
    monkeypatch.setattr(config, "_client_port", 8000)

    assert commands.main("set", ["port", "3000"]) == "Client port set to 3000."
    assert config.get_client_port() == 3000


@pytest.mark.parametrize("args", [[], ["abc"], ["0"], ["65536"]])
def test_set_port_rejects_bad_ports_and_keeps_the_old_one(monkeypatch, args):
    monkeypatch.setattr(config, "_client_port", 8000)

    result = commands.main("set", ["port", *args])

    assert result == "Error: Invalid port specified for 'set port'."
    assert config.get_client_port() == 8000


def test_path_shows_and_changes_the_project(fake_project, monkeypatch):
    monkeypatch.chdir(fake_project)  # 'path' changes the cwd; this restores it
    target = fake_project / "my project"
    target.mkdir()

    assert commands.main("path", []) == str(fake_project)
    # An unquoted path with a space arrives as two arguments.
    assert commands.main("path", str(target).split(" ")) == str(target)
    assert commands.main("path", []) == work_path.path == str(target)


def test_path_missing_directory_returns_error(fake_project):
    result = commands.main("path", [str(fake_project / "missing")])

    assert result.startswith("Error changing path: ")
    assert work_path.path == str(fake_project)


@pytest.mark.parametrize(
    ("args", "expected"),
    [([], "all"), (["make"], "templates"), (["MAKE"], "templates"), (["login"], "ran login")],
)
def test_test_command_picks_the_right_action(monkeypatch, args, expected):
    monkeypatch.setattr("milk_man.commands.test.send_all_tests", lambda: "all")
    monkeypatch.setattr("milk_man.commands.test.make_templates", lambda: "templates")
    monkeypatch.setattr("milk_man.commands.test.send_test", lambda name: f"ran {name}")

    assert commands.main("test", args) == expected


def test_file_clean_removes_static_and_media_routes(seed_endpoints, read_endpoints):
    routes = ("/static/app.js", "/media/cat.png", "/users")
    seed_endpoints([new_endpoint(route, "GET", live_traffic=True) for route in routes])

    assert commands.main("file", ["clean"]) == "Endpoints cleaned."
    assert [endpoint["route"] for endpoint in read_endpoints()] == ["/users"]


def test_file_clean_reports_a_failure(monkeypatch):
    def fail():
        raise OSError("disk full")

    monkeypatch.setattr("milk_man.commands.file.clean_endpoints", fail)

    assert commands.main("file", ["clean"]) == "Error cleaning endpoints: disk full"

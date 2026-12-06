import json
from pathlib import Path

import httpx
import pytest

from milk_man import config, work_path
from milk_man.sender import sending


def test_make_templates_creates_clean_tester_file(fake_project, seed_endpoints):
    seed_endpoints([
        {
            "route": "/api/users",
            "method": "POST",
            "body": {"name": "Alice"},
            "response_status": 201,
        },
        {
            "route": "/health",
            "method": "GET",
            "body": {},
            "response_status": 200,
        },
    ])

    result = sending.make_templates()
    assert "Test templates created" in result

    tester_file = Path(work_path.path) / "milk-man" / "tester.json"
    assert tester_file.exists()

    content = json.loads(tester_file.read_text(encoding="utf-8"))
    assert "api-users-post" in content
    assert content["api-users-post"]["method"] == "POST"
    assert content["api-users-post"]["expected"] == 201

    assert "health-get" in content
    assert content["health-get"]["method"] == "GET"
    assert content["health-get"]["expected"] == 200


def test_make_templates_missing_endpoints(fake_project):
    endpoints_file = Path(work_path.path) / "milk-man" / "endpoints.json"
    if endpoints_file.exists():
        endpoints_file.unlink()

    result = sending.make_templates()
    assert "Error: No endpoints.json found" in result


def test_validate_expected_response():
    # Matching status code
    msg = sending.validate_expected_response("test-1", 200, {"status_code": 200})
    assert "PASSED" in msg

    # Mismatch status code
    msg = sending.validate_expected_response("test-2", 200, {"status_code": 500})
    assert "FAILED" in msg

    # Dict expected response
    expected = {"status_code": 200, "body": {"status": "ok"}}
    actual = {"status_code": 200, "body": {"status": "ok"}}
    assert "PASSED" in sending.validate_expected_response("test-3", expected, actual)

    mismatch = {"status_code": 200, "body": {"status": "error"}}
    assert "FAILED" in sending.validate_expected_response("test-4", expected, mismatch)


def test_make_templates_uses_example_route_as_url(fake_project, seed_endpoints, monkeypatch):
    monkeypatch.setattr(config, "_client_port", 8000)
    seed_endpoints([
        {"route": "/users/**var**", "method": "GET", "example_route": "/users/42"},
        {"route": "/orders/**var**", "method": "GET", "example_route": None},
    ])

    sending.make_templates()

    content = json.loads(work_path.tester_file().read_text(encoding="utf-8"))
    assert content["users-**var**-get"]["url"] == "http://127.0.0.1:8000/users/42"
    assert content["orders-**var**-get"]["url"] == "http://127.0.0.1:8000/orders/**var**"


def test_make_templates_expects_documented_status_until_traffic_is_seen(
    fake_project, seed_endpoints
):
    seed_endpoints([
        {"route": "/pets/**var**", "method": "DELETE", "response_status": None, "documented_status": 204},
        {"route": "/pets/**var**", "method": "PUT", "response_status": 200, "documented_status": 201},
    ])

    sending.make_templates()

    content = json.loads(work_path.tester_file().read_text(encoding="utf-8"))
    assert content["pets-**var**-delete"]["expected"] == 204
    assert content["pets-**var**-put"]["expected"] == 200


def test_make_templates_creates_a_gitignore(fake_project, seed_endpoints):
    seed_endpoints([{"route": "/health", "method": "GET"}])

    sending.make_templates()

    assert (work_path.data_dir() / ".gitignore").read_text(encoding="utf-8").strip().endswith("*")


@pytest.mark.parametrize("content", ["{not json", "[1, 2]"])
def test_unreadable_tester_file_returns_error_instead_of_crashing(fake_project, content):
    work_path.tester_file().write_text(content, encoding="utf-8")

    assert sending.send_all_tests().startswith("Error reading tests file")
    assert sending.send_test("anything").startswith("Error reading tests file")


def test_make_templates_writes_full_urls_on_the_client_port(
    fake_project, seed_endpoints, monkeypatch
):
    monkeypatch.setattr(config, "_client_port", 9001)
    seed_endpoints([{"route": "/", "method": None}, {"route": "/api/users", "method": "GET"}])

    sending.make_templates()

    content = json.loads(work_path.tester_file().read_text(encoding="utf-8"))
    assert content["root-get"]["url"] == "http://127.0.0.1:9001/"
    assert content["api-users-get"]["url"] == "http://127.0.0.1:9001/api/users"
    assert content["api-users-get"]["expected"] == 200


def test_generated_template_passes_against_a_matching_response(
    fake_project, seed_endpoints, monkeypatch
):
    seed_endpoints([{"route": "/health", "method": "GET", "response_status": 200}])
    sending.make_templates()
    seen = []

    def fake_request(method, url, **kwargs):
        seen.append((method, url))
        return httpx.Response(200, json={"status": "ok"}, request=httpx.Request(method, url))

    monkeypatch.setattr(sending.httpx, "request", fake_request)

    result = sending.send_all_tests()

    assert "PASSED" in result
    assert seen == [("GET", f"http://127.0.0.1:{config.get_client_port()}/health")]

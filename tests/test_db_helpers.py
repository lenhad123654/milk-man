"""Tests for the db helpers split out of database.py and the work_path data-file helpers."""

import json
from pathlib import Path

import pytest

from milk_man.db.database import (
    clean_endpoints,
    save_fastapi_endpoints_to_file,
    save_source_endpoints,
    update_endpoint,
)
from milk_man.db.merge import find_endpoint, same_route
from milk_man.db.model import new_endpoint
from milk_man import work_path


def _saved(endpoints_file: Path) -> list[dict]:
    return json.loads(endpoints_file.read_text(encoding="utf-8"))


class TestWorkPathFiles:
    @pytest.mark.parametrize(
        "helper, name",
        [
            (work_path.endpoints_file, "endpoints.json"),
            (work_path.tester_file, "tester.json"),
            (work_path.proxy_pid_file, ".proxy.pid"),
        ],
    )
    def test_files_live_in_project_data_dir(self, fake_project, helper, name):
        assert helper() == fake_project / "milk-man" / name

    def test_follows_path_changes(self, fake_project, monkeypatch, tmp_path_factory):
        other = tmp_path_factory.mktemp("other")
        monkeypatch.setattr(work_path, "path", str(other))
        assert work_path.data_dir() == other / "milk-man"


class TestNewEndpoint:
    def test_defaults_match_schema(self):
        assert new_endpoint("/a", "get", source_code=True) == {
            "route": "/a",
            "method": "GET",
            "body": {},
            "observed_by": {
                "source_code": True,
                "live_traffic": False,
                "imported": False,
            },
            "response_body": None,
            "response_status": None,
            "body_schema": None,
            "response_schema": None,
            "documented_status": None,
            "example_route": None,
        }

    def test_stores_var_route(self):
        assert new_endpoint("users/<int:pk>/", "GET")["route"] == "/users/**var**"

    def test_body_is_not_shared_between_records(self):
        first, second = new_endpoint("/a", None), new_endpoint("/b", None)
        first["body"]["x"] = 1
        assert second["body"] == {}


class TestFindEndpoint:
    def test_exact_method_wins_over_methodless(self):
        methodless = {"route": "/a", "method": None}
        get = {"route": "/a", "method": "GET"}
        assert find_endpoint([methodless, get], "GET") is get

    def test_methodless_record_claims_method(self):
        methodless = {"route": "/a", "method": None}
        assert find_endpoint([methodless], "POST") is methodless
        assert methodless["method"] == "POST"

    def test_no_method_returns_methodless_without_claiming(self):
        methodless = {"route": "/a", "method": None}
        assert find_endpoint([methodless], None) is methodless
        assert methodless["method"] is None

    def test_no_match(self):
        assert find_endpoint([{"route": "/a", "method": "GET"}], "POST") is None
        assert find_endpoint([], None) is None

    def test_same_route_normalizes(self):
        records = [{"route": "/a/"}, {"route": "a"}, {"route": "/b"}, {"route": 3}]
        assert same_route(records, "/a") == records[:2]


class TestSaveSourceEndpoints:
    def test_mixed_methods(self, endpoints_file):
        save_source_endpoints([("/a", None), ("/b", "get"), ("/b", "POST")])
        saved = {(e["route"], e["method"]) for e in _saved(endpoints_file)}
        assert saved == {("/a", None), ("/b", "GET"), ("/b", "POST")}

    def test_methodless_route_marks_existing_method_records(
        self, seed_endpoints, endpoints_file
    ):
        seed_endpoints(
            [new_endpoint("/a", "GET", live_traffic=True)]
        )
        save_source_endpoints([("/a", None)])
        [saved] = _saved(endpoints_file)
        assert saved["method"] == "GET"
        assert saved["observed_by"]["source_code"] is True
        assert saved["observed_by"]["live_traffic"] is True

    def test_fastapi_wrapper_skips_bad_routes(self, endpoints_file):
        save_fastapi_endpoints_to_file(
            [{"route": "/a", "method": "put"}, {"route": None, "method": "GET"}]
        )
        assert [(e["route"], e["method"]) for e in _saved(endpoints_file)] == [
            ("/a", "PUT")
        ]


class TestCleanEndpoints:
    def test_removes_ignored_and_duplicates(self, seed_endpoints, endpoints_file):
        seed_endpoints(
            [
                new_endpoint("/static/app.css", "GET"),
                new_endpoint("/media/x.png", None),
                new_endpoint("/api", "GET"),
                new_endpoint("/api/", "get"),
            ]
        )
        clean_endpoints()
        assert [(e["route"], e["method"]) for e in _saved(endpoints_file)] == [
            ("/api", "GET")
        ]

    def test_empty_state_creates_empty_file(self, endpoints_file):
        clean_endpoints()
        assert _saved(endpoints_file) == []


class TestUpdateEndpointNoMatch:
    def test_methodless_update_for_unknown_route_does_not_write(
        self, seed_endpoints, endpoints_file
    ):
        seed_endpoints([new_endpoint("/api", "GET"), new_endpoint("/api/", "GET")])
        before = endpoints_file.read_text(encoding="utf-8")
        assert update_endpoint("/missing", response_status=200) is None
        assert endpoints_file.read_text(encoding="utf-8") == before

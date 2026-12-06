"""Tests for milk_man.db.database, .merge and .model: normalization, merging, dedup and persistence.

Most tests are table-driven: one test function plus a list of cases, so adding
coverage means adding a row, not a function.
"""

import json
from pathlib import Path

import pytest

from milk_man.db.database import (
    clean_endpoints,
    get_dict_from_file,
    match_var_endpoints,
    save_endpoints_to_file,
    save_imported_endpoints,
    update_endpoint,
)
from milk_man.db.merge import deduplicate_endpoints, merge_endpoint_data, merge_update
from milk_man.db.model import method_key, new_endpoint, route_key, variable_route


def saved(endpoints_file: Path) -> list[dict]:
    return json.loads(endpoints_file.read_text(encoding="utf-8"))


def rows(endpoints_file: Path) -> set[tuple[str, str | None]]:
    """The (route, method) identity of every stored endpoint."""
    return {(e["route"], e["method"]) for e in saved(endpoints_file)}


def seeded(*pairs: tuple[str, str | None]) -> list[dict]:
    """Endpoint records for (route, method) pairs, as if found in source code."""
    return [new_endpoint(route, method, source_code=True) for route, method in pairs]


# ============================================================================
# Normalization (db.model)
# ============================================================================


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("/api/users", "/api/users"),
        ("api/users", "/api/users"),
        ("/api/users/", "/api/users"),
        ("api/users/", "/api/users"),
        ("/", "/"),
        ("", "/"),
        ("///foo///", "/foo"),
        # Path variables from every framework collapse to one marker.
        ("users/<int:pk>/", "/users/**var**"),
        ("/users/{id}", "/users/**var**"),
    ],
)
def test_route_key(raw, expected):
    assert route_key(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [("get", "GET"), ("GET", "GET"), ("Post", "POST"), (None, None)],
)
def test_method_key(raw, expected):
    assert method_key(raw) == expected


@pytest.mark.parametrize(
    "route, expected",
    [
        ("users/<int:pk>/", "users/**var**/"),  # Django path / Flask
        ("/users/<username>", "/users/**var**"),  # Flask untyped
        ("/items/{item_id}", "/items/**var**"),  # FastAPI / OpenAPI
        ("^users/(?P<pk>[0-9]+)/$", "users/**var**/"),  # Django re_path
        ("/a/<int:x>/b/{y}", "/a/**var**/b/**var**"),
        ("/users/me", "/users/me"),
        ("/", "/"),
    ],
)
def test_variable_route(route, expected):
    assert variable_route(route) == expected


# ============================================================================
# Merging (db.merge)
# ============================================================================


@pytest.mark.parametrize(
    "existing, updates, expected",
    [
        ({"a": 1, "b": 2}, {"b": 99, "c": 3}, {"a": 1, "b": 99, "c": 3}),
        (  # nested dicts merge recursively
            {"meta": {"source": "scan", "version": 1}},
            {"meta": {"version": 2}},
            {"meta": {"source": "scan", "version": 2}},
        ),
        (  # observed_by is OR-ed: a new True is added...
            {"observed_by": {"source_code": True, "live_traffic": False}},
            {"observed_by": {"live_traffic": True}},
            {"observed_by": {"source_code": True, "live_traffic": True}},
        ),
        (  # ...and a True is never unset
            {"observed_by": {"live_traffic": True}},
            {"observed_by": {"live_traffic": False}},
            {"observed_by": {"live_traffic": True}},
        ),
        ({"a": 1}, {}, {"a": 1}),
    ],
    ids=["override", "nested", "or-sets-true", "or-keeps-true", "empty"],
)
def test_merge_update(existing, updates, expected):
    merge_update(existing, updates)  # mutates in place, returns None
    assert existing == expected


@pytest.mark.parametrize(
    "existing, incoming, expected",
    [
        (  # route and method are identity: never overwritten
            {"route": "/old", "method": "GET", "body": {}},
            {"route": "/new", "method": "POST", "body": {"key": "val"}},
            {"route": "/old", "method": "GET", "body": {"key": "val"}},
        ),
        (  # empty incoming data must not erase known data
            {"route": "/api", "response_body": '{"ok": true}'},
            {"response_body": None},
            {"route": "/api", "response_body": '{"ok": true}'},
        ),
        (  # but an absent key is still created
            {"route": "/api"},
            {"response_body": None},
            {"route": "/api", "response_body": None},
        ),
    ],
    ids=["skips-identity", "keeps-existing-over-empty", "sets-missing-key"],
)
def test_merge_endpoint_data(existing, incoming, expected):
    merge_endpoint_data(existing, incoming)
    assert existing == expected


@pytest.mark.parametrize(
    "endpoints, expected_count",
    [
        ([], 0),
        ([{"method": "GET"}], 1),  # no route: kept, not deduplicated
        ([{"route": "/a", "method": "GET"}, {"route": "/b", "method": "POST"}], 2),
        ([{"route": "/a", "method": "GET"}, {"route": "/a", "method": "POST"}], 2),
        ([{"route": "/a", "method": "GET"}, {"route": "/a", "method": "GET"}], 1),
        ([{"route": "/a", "method": "GET"}, {"route": "/a/", "method": "GET"}], 1),
        ([{"route": "/a", "method": None}, {"route": "/a", "method": "GET"}], 1),
    ],
    ids=[
        "empty",
        "routeless",
        "distinct-routes",
        "same-route-different-methods",
        "same-route-and-method",
        "trailing-slash",
        "methodless-absorbed",
    ],
)
def test_deduplicate_endpoints(endpoints, expected_count):
    assert len(deduplicate_endpoints(endpoints)) == expected_count


def test_deduplicate_merges_data_from_duplicates():
    result = deduplicate_endpoints(
        [
            {"route": "/api/users", "method": "GET", "response_status": 200},
            {"route": "/api/users", "method": "GET", "response_body": '{"data": []}'},
        ]
    )
    assert result[0]["response_status"] == 200
    assert result[0]["response_body"] == '{"data": []}'


def test_methodless_absorbed_keeps_method_and_flags():
    result = deduplicate_endpoints(
        [
            {"route": "/a", "method": None, "observed_by": {"source_code": True}},
            {"route": "/a", "method": "GET", "observed_by": {"live_traffic": True}},
        ]
    )
    assert result[0]["method"] == "GET"
    assert result[0]["observed_by"] == {"source_code": True, "live_traffic": True}


# ============================================================================
# Persistence: source scans
# ============================================================================


@pytest.mark.parametrize(
    "seed, routes, method, expected",
    [
        ([], ["/api/users", "/api/posts"], None,
         {("/api/users", None), ("/api/posts", None)}),
        (seeded(("/api/users", None)), ["/api/users", "/api/posts"], None,
         {("/api/users", None), ("/api/posts", None)}),  # rescan: no duplicate
        (seeded(("/api/old", None)), ["/api/new"], None,
         {("/api/old", None), ("/api/new", None)}),  # appended beside existing
        ([], ["/api/users"], "get", {("/api/users", "GET")}),  # method uppercased
        ([], ["/api/users", "/static/app.css", "/media/logo.png"], None,
         {("/api/users", None)}),  # generated routes dropped
    ],
    ids=["creates", "rescan-no-duplicate", "appends", "uppercases-method", "filters-static"],
)
def test_save_endpoints_to_file(endpoints_file, seed_endpoints, seed, routes, method, expected):
    seed_endpoints(seed)

    save_endpoints_to_file(routes, method=method)

    assert rows(endpoints_file) == expected
    assert len(saved(endpoints_file)) == len(expected)
    for endpoint in saved(endpoints_file):
        assert endpoint["observed_by"]["source_code"] is True
        assert endpoint["observed_by"]["live_traffic"] is False


def test_save_creates_missing_file(fake_project, endpoints_file):
    assert not endpoints_file.exists()
    save_endpoints_to_file(["/api/users"])
    assert endpoints_file.exists()


# ============================================================================
# Persistence: spec imports
# ============================================================================


def test_save_imported_endpoints_stores_spec_details(endpoints_file):
    save_imported_endpoints(
        [
            {
                "route": "/pets/",
                "method": "post",
                "body": {"name": "string"},
                "response_status": 201,
            }
        ]
    )

    (endpoint,) = saved(endpoints_file)
    assert endpoint["route"] == "/pets"
    assert endpoint["method"] == "POST"
    assert endpoint["body"] == {"name": "string"}
    assert endpoint["response_status"] == 201
    assert endpoint["observed_by"] == {
        "source_code": False,
        "live_traffic": False,
        "imported": True,
    }


@pytest.mark.parametrize("bad", [{}, {"route": None}, {"route": 5}])
def test_save_imported_endpoints_rejects_non_string_route(endpoints_file, bad):
    with pytest.raises(ValueError, match="string route"):
        save_imported_endpoints([bad])


# ============================================================================
# Persistence: live traffic updates
# ============================================================================


@pytest.mark.parametrize(
    "seed, route, updates, expected",
    [
        ([], "/api/new", {"method": "POST"}, {("/api/new", "POST")}),
        (  # scan knew the route, traffic supplies the method
            seeded(("/api/users", None)), "/api/users", {"method": "GET"},
            {("/api/users", "GET")},
        ),
        (  # a different method is a different endpoint
            seeded(("/api/users", "GET")), "/api/users", {"method": "POST"},
            {("/api/users", "GET"), ("/api/users", "POST")},
        ),
        ([], "/static/app.css", {"method": "GET"}, set()),
        ([], "/media/logo.png", {"method": "GET"}, set()),
    ],
    ids=["creates", "assigns-method", "new-method", "skips-static", "skips-media"],
)
def test_update_endpoint_rows(endpoints_file, seed_endpoints, seed, route, updates, expected):
    seed_endpoints(seed)

    update_endpoint(route, **updates)

    assert rows(endpoints_file) == expected


def test_update_endpoint_enriches_without_losing_scan_data(endpoints_file, seed_endpoints):
    seed_endpoints(seeded(("/api/users", "GET")))

    result = update_endpoint(
        "/api/users", method="GET", response_status=200, response_body='[{"id": 1}]'
    )

    (endpoint,) = saved(endpoints_file)
    assert result == endpoint
    assert endpoint["response_status"] == 200
    assert endpoint["response_body"] == {"value": [{"id": 1}]}
    assert endpoint["observed_by"]["source_code"] is True


def test_update_endpoint_parses_json_body(endpoints_file, seed_endpoints):
    seed_endpoints([])
    update_endpoint("/api/new", method="POST", body='{"name": "test"}')
    assert saved(endpoints_file)[0]["body"] == {"name": "test"}


def test_update_endpoint_unknown_route_without_method_is_noop(endpoints_file, seed_endpoints):
    seed_endpoints([])
    assert update_endpoint("/api/unknown") is None
    assert saved(endpoints_file) == []


# ============================================================================
# Lookup
# ============================================================================


@pytest.mark.parametrize(
    "lookup, found",
    [
        ("/api/users", True),
        ("/api/users/", True),  # normalized on read as on write
        ("/api/nonexistent", False),
    ],
)
def test_get_dict_from_file(fake_project, seed_endpoints, lookup, found):
    seed_endpoints(seeded(("/api/users", "GET")))

    result = get_dict_from_file(lookup)

    assert (result is not None) is found
    if found:
        assert result["route"] == "/api/users"


def test_get_dict_from_file_without_file(fake_project):
    assert get_dict_from_file("/api/anything") is None


# ============================================================================
# Corrupt storage
# ============================================================================


@pytest.mark.parametrize(
    "content",
    ['{"route": "/a"}', '"just a string"', "{not json"],
    ids=["object-not-list", "string-not-list", "invalid-json"],
)
def test_corrupt_endpoints_file_raises(endpoints_file, content):
    endpoints_file.parent.mkdir(parents=True, exist_ok=True)
    endpoints_file.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError):  # json.JSONDecodeError is a ValueError
        get_dict_from_file("/a")
    assert endpoints_file.read_text(encoding="utf-8") == content  # left untouched


# ============================================================================
# Path variables
# ============================================================================


@pytest.mark.parametrize(
    "stored, request_path, expected",
    [
        # (stored routes shared by the group below)
        *[
            (
                ["/users", "/users/me", "/users/**var**", "/users/**var**/posts/**var**"],
                path,
                want,
            )
            for path, want in [
                ("/users/123", "/users/**var**"),
                ("/users/123/", "/users/**var**"),
                ("/users/7/posts/9", "/users/**var**/posts/**var**"),
                ("/users/me", None),  # stored literally: no variable match
                ("/users", None),
                ("/users/1/extra", None),
                ("/orders/1", None),
            ]
        ],
        # Most specific route wins: literals beat variables, earliest segment first.
        *[
            (
                ["/users/**var**/**var**", "/users/**var**/settings", "/users/me/**var**"],
                path,
                want,
            )
            for path, want in [
                ("/users/7/settings", "/users/**var**/settings"),
                ("/users/7/anything", "/users/**var**/**var**"),
                ("/users/me/7", "/users/me/**var**"),
                ("/users/9/7", "/users/**var**/**var**"),
            ]
        ],
    ],
)
def test_match_var_endpoints(fake_project, seed_endpoints, stored, request_path, expected):
    seed_endpoints([{"route": route, "method": "GET"} for route in stored])
    assert match_var_endpoints(request_path) == expected


def test_match_var_endpoints_without_file(fake_project):
    assert match_var_endpoints("/users/1") is None


def test_scanned_route_receives_live_traffic(endpoints_file):
    save_endpoints_to_file(["users/<int:pk>/"], method="GET")
    route = match_var_endpoints("/users/42") or "/users/42"
    update_endpoint(route, method="GET", observed_by={"live_traffic": True})

    (endpoint,) = saved(endpoints_file)
    assert route_key(endpoint["route"]) == "/users/**var**"
    assert endpoint["observed_by"]["source_code"] is True
    assert endpoint["observed_by"]["live_traffic"] is True


def test_openapi_and_source_routes_merge(endpoints_file):
    save_endpoints_to_file(["/items/<int:item_id>"], method="GET")
    save_imported_endpoints([{"route": "/items/{item_id}", "method": "GET"}])

    (endpoint,) = saved(endpoints_file)
    assert endpoint["observed_by"]["imported"] is True
    assert endpoint["observed_by"]["source_code"] is True


# --- Route normalization and record shape ---


@pytest.mark.parametrize(
    "scanned, stored",
    [
        ("products/", "/products"),
        ("products/<int:pk>/", "/products/**var**"),
        ("^articles/(?P<year>[0-9]{4})/$", "/articles/**var**"),
        ("/orders/<int:order_id>", "/orders/**var**"),
    ],
)
def test_scanned_routes_are_stored_normalized(endpoints_file, scanned, stored):
    save_endpoints_to_file([scanned])

    assert [e["route"] for e in saved(endpoints_file)] == [stored]


def test_scanned_record_carries_empty_documented_and_example_fields(endpoints_file):
    save_endpoints_to_file(["/users/<int:pk>"], method="GET")

    [record] = saved(endpoints_file)
    assert record["body_schema"] is None
    assert record["response_schema"] is None
    assert record["documented_status"] is None
    assert record["example_route"] is None


def pre_change_record(route: str) -> dict:
    """A record in the shape older versions of Milk-Man wrote."""
    return {
        "route": route,
        "method": "GET",
        "body": {},
        "observed_by": {"source_code": True, "live_traffic": False, "imported": False},
        "response_body": None,
        "response_status": None,
    }


def test_writing_fills_in_fields_missing_from_older_records(
    endpoints_file, seed_endpoints
):
    seed_endpoints([pre_change_record("/users/**var**")])

    clean_endpoints()

    [record] = saved(endpoints_file)
    added = {k: record[k] for k in ("body_schema", "response_schema", "documented_status", "example_route")}
    assert added == {
        "body_schema": None,
        "response_schema": None,
        "documented_status": None,
        "example_route": None,
    }


def test_writing_normalizes_routes_stored_by_older_versions(
    endpoints_file, seed_endpoints
):
    seed_endpoints([pre_change_record("products/**var**/")])

    clean_endpoints()

    assert [e["route"] for e in saved(endpoints_file)] == ["/products/**var**"]


def test_write_is_atomic_and_leaves_no_temp_files(endpoints_file, monkeypatch):
    """A write that fails at the swap must leave the previous file intact."""
    from milk_man.db import database

    save_endpoints_to_file(["/before"], method="GET")
    original = endpoints_file.read_text(encoding="utf-8")
    temp_files = []

    def failing_replace(source, target):
        temp_files.append(Path(source))
        assert Path(source).exists()
        raise OSError("disk full")

    monkeypatch.setattr(database.os, "replace", failing_replace)
    with pytest.raises(OSError):
        save_endpoints_to_file(["/after"], method="GET")

    assert temp_files, "the write never reached the swap"
    assert endpoints_file.read_text(encoding="utf-8") == original
    assert not any(path.exists() for path in temp_files)
    leftovers = [p.name for p in endpoints_file.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_concurrent_writers_do_not_lose_updates(endpoints_file):
    """The REPL and the proxy write from separate processes; the lock serialises them."""
    import multiprocessing

    context = multiprocessing.get_context("spawn")
    processes = [
        context.Process(target=_save_routes_in_child, args=(str(endpoints_file.parents[1]), i))
        for i in range(4)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0

    routes = {record["route"] for record in json.loads(endpoints_file.read_text(encoding="utf-8"))}
    assert routes == {f"/worker{i}/route{j}" for i in range(4) for j in range(10)}


def _save_routes_in_child(project: str, worker: int) -> None:
    from milk_man import work_path

    work_path.path = project
    for j in range(10):
        save_endpoints_to_file([f"/worker{worker}/route{j}"], method="GET")


def test_data_dir_gets_a_gitignore(endpoints_file):
    save_endpoints_to_file(["/a"], method="GET")

    gitignore = endpoints_file.parent / ".gitignore"
    assert gitignore.read_text(encoding="utf-8").splitlines()[-1] == "*"


def test_existing_gitignore_is_left_alone(endpoints_file):
    gitignore = endpoints_file.parent / ".gitignore"
    gitignore.write_text("tester.json\n", encoding="utf-8")

    save_endpoints_to_file(["/a"], method="GET")

    assert gitignore.read_text(encoding="utf-8") == "tester.json\n"

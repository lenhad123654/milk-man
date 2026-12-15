"""Tests for milk_man.db.compare: where traffic, spec and source code disagree."""

import pytest

from milk_man.db.compare import compare_endpoints
from milk_man.db.database import save_imported_endpoints, update_endpoint
from milk_man.db.model import new_endpoint

CLEAN = ["No inconsistencies found"]
SAMPLE_NOTE = "Note: traffic is judged by the last observed sample only"


def seen_everywhere(**fields):
    """A GET /users record that exists in all three sources."""
    return new_endpoint(
        "/users", "GET", source_code=True, live_traffic=True, imported=True, **fields
    )


def findings():
    """The finding lines reported for a lone GET /users record."""
    report = compare_endpoints()
    if report == CLEAN:
        return []
    assert (report[0], report[-1]) == ("GET /users", SAMPLE_NOTE)
    return [line.strip() for line in report[1:-1]]


def test_nothing_stored_returns_empty_list(fake_project):
    assert compare_endpoints() == []


def test_endpoint_present_in_every_source_is_clean(seed_endpoints):
    seed_endpoints(
        [new_endpoint("/users", "GET", source_code=True, live_traffic=True, imported=True)]
    )

    assert compare_endpoints() == CLEAN


def test_flags_route_missing_from_other_sources(seed_endpoints):
    everywhere = {"source_code": True, "live_traffic": True, "imported": True}
    seed_endpoints(
        [
            new_endpoint("/health", "GET", **everywhere),
            new_endpoint("/orders", "POST", source_code=True, live_traffic=True),
            new_endpoint("/users/{id}", "GET", imported=True),
        ]
    )

    assert compare_endpoints() == [
        "POST /orders",
        "  exists in code and traffic, not in spec",
        "GET /users/**var**",
        "  exists in spec, not in code or traffic",
    ]


@pytest.mark.parametrize(
    ("missing", "note"),
    [
        ("source_code", "Note: no source scan, so code checks were skipped"),
        ("live_traffic", "Note: no captured traffic, so traffic checks were skipped"),
        ("imported", "Note: no imported spec, so spec checks were skipped"),
    ],
)
def test_source_with_no_records_is_skipped_with_a_note(seed_endpoints, missing, note):
    seen = {"source_code": True, "live_traffic": True, "imported": True, missing: False}
    seed_endpoints([new_endpoint("/users", "GET", **seen)])

    assert compare_endpoints() == [note, *CLEAN]


def test_single_source_is_not_reported_as_clean(seed_endpoints):
    seed_endpoints([new_endpoint("/users", None, source_code=True)])

    assert compare_endpoints() == [
        "Note: no captured traffic, so traffic checks were skipped",
        "Note: no imported spec, so spec checks were skipped",
        "Nothing to compare: only one source has endpoints",
    ]


def test_methodless_code_route_covers_every_method(seed_endpoints):
    seed_endpoints(
        [
            new_endpoint("/users", None, source_code=True),
            new_endpoint("/users", "GET", live_traffic=True, imported=True),
            new_endpoint("/users", "POST", live_traffic=True, imported=True),
        ]
    )

    assert compare_endpoints() == CLEAN


def test_methodless_code_route_seen_nowhere_else_is_flagged(seed_endpoints):
    seed_endpoints(
        [
            new_endpoint("/legacy", None, source_code=True),
            new_endpoint("/users", "GET", source_code=True, live_traffic=True, imported=True),
        ]
    )

    assert compare_endpoints() == [
        "ANY /legacy",
        "  exists in code, not in traffic or spec",
    ]


def test_undocumented_method_on_a_documented_route_is_flagged(fake_project):
    save_imported_endpoints([new_endpoint("/orders", "GET", imported=True)])
    for method in ("GET", "POST"):
        update_endpoint("/orders", method=method, observed_by={"live_traffic": True})

    assert compare_endpoints() == [
        "Note: no source scan, so code checks were skipped",
        "POST /orders",
        "  exists in traffic, not in spec",
    ]


@pytest.mark.parametrize(
    ("observed", "documented", "expected"),
    [
        (200, 200, []),
        (201, 200, ["status: observed 201, documented 200"]),
        (404, 200, []),  # the spec only keeps its lowest 2xx, so others can't be judged
        (302, 200, []),
        (200, None, []),
        (None, 200, []),
    ],
)
def test_status_is_compared_only_when_observed_is_2xx(
    seed_endpoints, observed, documented, expected
):
    seed_endpoints([seen_everywhere(response_status=observed, documented_status=documented)])

    assert findings() == expected


def obj(properties, **extra):
    return {"type": "object", "properties": properties, **extra}


INTEGER = {"type": "integer"}
STRING = {"type": "string"}


@pytest.mark.parametrize(
    ("schema", "body", "expected"),
    [
        pytest.param(obj({"id": INTEGER}), {"id": 1}, [], id="match"),
        pytest.param(
            obj({"id": INTEGER}),
            {"id": "1"},
            ["response.id: expected integer, got string"],
            id="wrong type",
        ),
        pytest.param(
            obj({"id": INTEGER}),
            {"id": True},
            ["response.id: expected integer, got boolean"],
            id="boolean is not an integer",
        ),
        pytest.param(obj({"price": {"type": "number"}}), {"price": 3}, [], id="int is a number"),
        pytest.param(
            obj({"id": INTEGER, "email": STRING}, required=["email"]),
            {"nickname": "ada"},
            ["response.email: missing (required)", "response.nickname: not in spec"],
            id="missing required and extra, optional ignored",
        ),
        pytest.param({"type": "object"}, {"any": 1}, [], id="free-form object"),
        pytest.param(
            obj({"user": obj({"id": INTEGER})}),
            {"user": {"id": "x"}},
            ["response.user.id: expected integer, got string"],
            id="nested object",
        ),
        pytest.param(
            obj({"tags": {"type": "array", "items": STRING}}),
            {"tags": ["a", 1, 2]},
            ["response.tags[]: expected string, got integer"],
            id="array items reported once",
        ),
        pytest.param(
            obj({"state": {"type": "string", "enum": ["on", "off"]}}),
            {"state": "idle"},
            ["response.state: 'idle' is not one of 'on', 'off'"],
            id="enum",
        ),
        pytest.param(
            obj({"pet": {"oneOf": [INTEGER, STRING]}}),
            {"pet": []},
            ["response.pet: not checked (oneOf)"],
            id="combined schemas",
        ),
        pytest.param(
            obj({"a": {"type": "string", "nullable": True}, "b": {"type": ["string", "null"]}}),
            {"a": None, "b": None},
            [],
            id="nullable in OpenAPI 3.0 and 3.1",
        ),
        pytest.param(
            obj({"name": STRING}),
            {"name": None},
            ["response.name: expected string, got null"],
            id="unexpected null",
        ),
        pytest.param(
            obj({"token": {"type": "integer", "enum": [1]}}),
            {"token": "[REDACTED]"},
            [],
            id="redacted",
        ),
    ],
)
def test_response_shape(seed_endpoints, schema, body, expected):
    seed_endpoints(
        [seen_everywhere(response_status=200, response_body=body, response_schema=schema)]
    )

    assert findings() == expected


def test_error_response_is_not_checked_against_the_success_schema(seed_endpoints):
    seed_endpoints(
        [
            seen_everywhere(
                response_status=404,
                response_body={"detail": "gone"},
                response_schema=obj({"id": INTEGER}, required=["id"]),
            )
        ]
    )

    assert findings() == []


@pytest.mark.parametrize(
    ("schema", "observed", "expected"),
    [
        ({"type": "array", "items": INTEGER}, [1, 2], []),
        (
            {"type": "array", "items": INTEGER},
            ["a"],
            ["response[]: expected integer, got string"],
        ),
        (STRING, "plain text", []),
        (obj({"id": INTEGER}), "plain text", ["response: expected object, got string"]),
        (obj({"value": INTEGER}), {"value": 1}, []),
        # An empty list is stored as None, the same as no body at all.
        ({"type": "array", "items": INTEGER}, [], []),
    ],
)
def test_captured_non_object_responses(fake_project, schema, observed, expected):
    """Storage wraps lists and text in a dict; compare must see what was sent."""
    save_imported_endpoints(
        [new_endpoint("/users", "GET", imported=True, response_schema=schema)]
    )
    update_endpoint(
        "/users",
        method="GET",
        observed_by={"live_traffic": True, "source_code": True},
        response_status=200,
        response_body=observed,
    )

    assert findings() == expected


@pytest.mark.parametrize(
    ("schema", "body", "expected"),
    [
        pytest.param(
            obj({"name": STRING, "age": INTEGER}, required=["name"]),
            {"age": "42"},
            ["request.name: missing (required)", "request.age: expected integer, got string"],
            id="body schema",
        ),
        pytest.param(
            {"page": INTEGER, "id": INTEGER},
            {"page": "2", "sort": "name"},
            ["request.sort: not in spec"],
            id="parameter map compares names only",
        ),
        pytest.param(
            {"type": STRING, "properties": STRING},
            {"type": "cat", "properties": "all"},
            [],
            id="parameters named like schema keywords",
        ),
        pytest.param(
            {"properties": {"name": STRING}},
            {"name": 1},
            ["request.name: expected string, got integer"],
            id="body schema without a type",
        ),
        pytest.param(
            {"type": "array", "items": INTEGER},
            {"_json": ["a"]},
            ["request[]: expected integer, got string"],
            id="JSON array body",
        ),
        pytest.param(obj({"name": STRING}, required=["name"]), {}, [], id="nothing captured"),
        pytest.param(None, {"page": "2"}, [], id="nothing documented"),
    ],
)
def test_request_shape(seed_endpoints, schema, body, expected):
    seed_endpoints([seen_everywhere(body=body, body_schema=schema)])

    assert findings() == expected


def test_boolean_required_in_a_sloppy_spec_does_not_crash(seed_endpoints):
    schema = obj({"user": {"type": "object", "required": True}})
    seed_endpoints(
        [seen_everywhere(response_status=200, response_body={"user": {}}, response_schema=schema)]
    )

    assert findings() == []


@pytest.mark.parametrize("route", ["/users/{id}", "users/**var**/"])
def test_one_route_can_be_compared(seed_endpoints, route):
    seed_endpoints(
        [
            new_endpoint("/orders", "POST", live_traffic=True),
            new_endpoint("/users/{id}", "GET", imported=True),
        ]
    )

    assert compare_endpoints(route) == [
        "Note: no source scan, so code checks were skipped",
        "GET /users/**var**",
        "  exists in spec, not in traffic",
    ]


def test_unknown_route_returns_empty_list(seed_endpoints):
    seed_endpoints([seen_everywhere()])

    assert compare_endpoints("/nope") == []

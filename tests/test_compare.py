"""Tests for milk_man.db.compare: where traffic, spec and source code disagree."""

import pytest

from milk_man.db.compare import compare_endpoints
from milk_man.db.database import save_imported_endpoints, update_endpoint
from milk_man.db.model import new_endpoint

CLEAN = ["No inconsistencies found"]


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

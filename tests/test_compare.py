"""Tests for milk_man.db.compare: where traffic, spec and source code disagree."""

from milk_man.db.compare import compare_endpoints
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

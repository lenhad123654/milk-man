"""Merging and deduplication rules for endpoint records."""

from typing import Any

from milk_man.db.model import Endpoint, method_key, route_key

_EMPTY_VALUES: tuple[Any, ...] = (None, {}, [], "")
# Payloads and schemas are replaced as a whole, never merged key by key, so
# two different samples or two versions of a spec are never blended together.
_WHOLE_VALUE_FIELDS = {"body", "response_body", "body_schema", "response_schema"}


def merge_update(existing: dict[str, Any], updates: dict[str, Any]) -> None:
    """Apply a live-traffic update to an existing endpoint in place.

    Differs from merge_endpoint_data in that the latest observation wins:
    non-body fields are overwritten even with empty values, and observed_by
    flags are only OR-ed when both sides are booleans. Empty payload or
    schema values still never overwrite existing data, and nested
    dicts are merged recursively.
    """
    for key, value in updates.items():
        if key == "observed_by" and isinstance(value, dict):
            observed_by = existing.setdefault("observed_by", {})
            for source, observed in value.items():
                if isinstance(observed, bool) and isinstance(
                    observed_by.get(source), bool
                ):
                    observed_by[source] = observed_by[source] or observed
                else:
                    observed_by[source] = observed
        elif key in _WHOLE_VALUE_FIELDS:
            if value not in _EMPTY_VALUES or key not in existing:
                existing[key] = value
        elif isinstance(value, dict) and isinstance(existing.get(key), dict):
            merge_update(existing[key], value)
        else:
            existing[key] = value


def merge_endpoint_data(existing: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Merge an incoming endpoint record into an existing one in place.

    Used when combining records from different sources: route and method are
    left untouched, observed_by flags are OR-ed, and empty values never
    overwrite existing data.
    """
    for key, value in incoming.items():
        if key in {"route", "method"}:
            continue
        if key == "observed_by" and isinstance(value, dict):
            observed_by = existing.setdefault("observed_by", {})
            for source, observed in value.items():
                observed_by[source] = observed_by.get(source, False) or observed
        elif key in _WHOLE_VALUE_FIELDS:
            if value not in _EMPTY_VALUES or key not in existing:
                existing[key] = value
        elif isinstance(value, dict):
            current = existing.setdefault(key, {})
            if isinstance(current, dict):
                merge_endpoint_data(current, value)
        elif value not in _EMPTY_VALUES or key not in existing:
            existing[key] = value


def same_route(endpoints: list[Endpoint], route: str) -> list[Endpoint]:
    """Return every endpoint whose normalized route matches the given route."""
    key = route_key(route)
    return [
        endpoint
        for endpoint in endpoints
        if isinstance(endpoint.get("route"), str)
        and route_key(endpoint["route"]) == key
    ]


def find_endpoint(candidates: list[Endpoint], method: str | None) -> Endpoint | None:
    """Pick the endpoint for a method from records that share a route.

    An exact method match wins. Otherwise a methodless record is returned,
    and when a method is given that record claims it (its method is set).
    """
    if method is not None:
        exact = next(
            (e for e in candidates if method_key(e.get("method")) == method), None
        )
        if exact is not None:
            return exact

    methodless = next((e for e in candidates if not e.get("method")), None)
    if methodless is not None and method is not None:
        methodless["method"] = method
    return methodless


def deduplicate_endpoints(endpoints: list[Endpoint]) -> list[Endpoint]:
    """Collapse duplicate endpoints by (route, method) and fold methodless
    records into method-specific ones for the same route.
    """
    unique: list[Endpoint] = []
    by_identity: dict[tuple[str, str | None], Endpoint] = {}

    for endpoint in endpoints:
        route = endpoint.get("route")
        if not isinstance(route, str):
            unique.append(endpoint)
            continue

        method = method_key(endpoint.get("method"))
        identity = (route_key(route), method)
        existing = by_identity.get(identity)
        if existing is None:
            endpoint["method"] = method
            unique.append(endpoint)
            by_identity[identity] = endpoint
        else:
            merge_endpoint_data(existing, endpoint)

    by_route: dict[str, list[Endpoint]] = {}
    for endpoint in unique:
        route = endpoint.get("route")
        if isinstance(route, str):
            by_route.setdefault(route_key(route), []).append(endpoint)

    for route_endpoints in by_route.values():
        methodless = next(
            (endpoint for endpoint in route_endpoints if not endpoint.get("method")),
            None,
        )
        if methodless is None:
            continue

        method_specific = [
            endpoint for endpoint in route_endpoints if endpoint is not methodless
        ]
        if method_specific:
            for endpoint in method_specific:
                merge_endpoint_data(endpoint, methodless)
            unique.remove(methodless)

    return unique

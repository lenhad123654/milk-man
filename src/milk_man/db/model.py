"""Endpoint record shape and normalization helpers for endpoints.json."""

import json
import re
from typing import Any

Endpoint = dict[str, Any]

IGNORED_ROUTE_PREFIXES = ("/static/", "/media/")
VAR_SEGMENT = "**var**"
# Fields only an imported spec sets; live traffic never changes them.
DOCUMENTED_FIELDS = ("body_schema", "response_schema", "documented_status")
# Django/Flask "<int:pk>", regex "(?P<pk>...)", and FastAPI/OpenAPI "{id}" placeholders.
_PATH_VARIABLE = re.compile(r"<[^<>]+>|\{[^{}]+\}")


def variable_route(route: str) -> str:
    """Replace every path segment that holds a variable with "**var**".

    "users/<int:pk>/" becomes "users/**var**/", "/items/{item_id}" becomes
    "/items/**var**", and regex anchors from Django re_path ("^", "$") are dropped.
    """
    route = route.lstrip("^").rstrip("$")
    return "/".join(
        VAR_SEGMENT if _PATH_VARIABLE.search(segment) else segment
        for segment in route.split("/")
    )


def route_key(route: str) -> str:
    """Normalize a route to a single leading slash with no trailing slash,
    with variable segments replaced by "**var**".
    """
    normalized_route = variable_route(route).strip("/")
    return f"/{normalized_route}" if normalized_route else "/"


def method_key(method: str | None) -> str | None:
    """Return the HTTP method uppercased, or None if it is empty."""
    return method.upper() if method else None


def is_ignored_endpoint(endpoint: Endpoint) -> bool:
    """Return True for /static/ and /media/ routes, which are not stored."""
    route = endpoint.get("route")
    return isinstance(route, str) and route.startswith(IGNORED_ROUTE_PREFIXES)


def body_as_dict(value: Any) -> dict[str, Any] | None:
    """Coerce a body value into a dict (or None) so it is stored consistently.

    JSON strings are parsed; unparseable strings become {"raw": ...} and
    other non-dict values become {"value": ...}.
    """
    if value is None or isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {"raw": value}
        if isinstance(parsed, dict):
            return parsed
        return {"value": parsed}
    return {"value": value}


def new_endpoint(
    route: str,
    method: str | None,
    *,
    source_code: bool = False,
    live_traffic: bool = False,
    imported: bool = False,
    body: dict[str, Any] | None = None,
    response_body: dict[str, Any] | str | None = None,
    response_status: int | None = None,
    body_schema: dict[str, Any] | None = None,
    response_schema: dict[str, Any] | None = None,
    documented_status: int | None = None,
    example_route: str | None = None,
) -> Endpoint:
    """Build an endpoint record that follows the canonical endpoints.json schema.

    body/response_body/response_status hold the latest live-traffic sample;
    body_schema/response_schema/documented_status hold what an imported spec
    documents and are never changed by traffic. example_route is the latest
    concrete path seen for a "**var**" route.
    """
    return {
        "route": route_key(route),
        "method": method_key(method),
        "body": body if body is not None else {},
        "observed_by": {
            "source_code": source_code,
            "live_traffic": live_traffic,
            "imported": imported,
        },
        "response_body": response_body,
        "response_status": response_status,
        "body_schema": body_schema,
        "response_schema": response_schema,
        "documented_status": documented_status,
        "example_route": example_route,
    }

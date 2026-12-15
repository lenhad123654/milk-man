# This will be the file where the logic for the compare feature will be at

# the idea for this is that in order for endpoints to be accurate and allow them to match up

# the data that is gathered should all be the same so like for example the openapi spec should properly desiscribe and match the data that is gathered from the reverse proxy
# I was thinking that the main sources of truth for this are the traffic and the openapi because the source only descrives what ther is
# # and it isnt worth going through loads of source code to find the data

# ---------------------------------------------------------------------------
# Design decisions from the grilling session (2026-12-14)
# ---------------------------------------------------------------------------
#
# Goal: compare the sources of truth for each (route, method) and flag where
# they don't match. Read-only analysis of endpoints.json.
#
# Fields involved (see AGENTS.md 4.2):
#   observed   (proxy):  body, response_body, response_status  - latest sample only
#   documented (spec):   body_schema, response_schema, documented_status - lowest 2xx only
#   existence:           observed_by {source_code, live_traffic, imported}
#
# Facts that shape the design:
#   - Redacted values are stored as the string "[REDACTED]".
#   - Query params land in `body` as strings ("?page=2" -> "2").
#   - `body` mixes JSON payload, query params and form keys.
#   - `body_schema` is either a real request-body schema or a
#     {param_name: schema} map built from parameters.
#
# Round 1
#
# Q1. Does source code take part in the comparison at all?
#     (a) traffic vs spec only
#     (b) traffic vs spec for data, plus existence checks across all three
#     -> (b). Source code is only used for "does this route exist". Leave room
#        to gather data from the code later on.
#
# Q2. Which kinds of inconsistency count?
#     1. existence  - route/method in one source, missing from another
#     2. status     - observed response_status != documented_status
#     3. response shape - response_body doesn't fit response_schema
#     4. request shape  - body doesn't fit body_schema
#     -> All four, built in that order.
#
# Q3. Who is "right" when they disagree?
#     -> Nobody. Don't assume either side is wrong; just flag that they
#        don't match.
#
# Q4. Is comparing against a single sample good enough?
#     (a) yes for v1   (b) change the proxy to keep several samples first
#     -> (a). Word findings as "the last observed sample ..." so they don't
#        read as definitive.
#
# Q5. Where does the code live?
#     -> Move it to src/milk_man/db/compare.py and read through
#        milk_man.db.inspect.get_records(), since get_all() returns display
#        strings rather than records.
#
# Q6. Read-only report or persist the findings?
#     (a) compute on demand   (b) store a field / compare.json
#     -> (a). Recomputed each run, never written to endpoints.json.
#
# Round 2
#
# Q7. What happens when a source has zero records (no spec imported, proxy
#     never run, never scanned)?
#     (a) flag everything anyway
#     (b) skip the checks that need that source and print a note,
#         e.g. "no imported spec, so spec checks were skipped"
#     -> (b). Avoids a wall of noise on a fresh project.
#
# Q8. A code route with no method (`/users`) vs spec GET and POST /users?
#     (a) a methodless code route covers any method on that route
#     (b) flag a method mismatch
#     -> (a). A methodless code route only means "the route exists in code".
#
# Q9. Status comparison, given the spec only keeps the lowest 2xx?
#     (a) compare only when observed status is 2xx
#         (e.g. "observed 201, documented 200")
#     (b) also flag any non-2xx observed status
#     (c) extend the OpenAPI parser to keep every documented status
#         (changes the data contract)
#     -> (a) for v1. Also skip the response-shape check when the observed
#        status is not 2xx (an error body won't fit the success schema).
#        Follow-up: (c), the only way to judge non-2xx properly.
#
# Q10. How deep does the schema checking go?
#     -> Hand-rolled checker, no `jsonschema` dependency. Supports type,
#        properties, required, items, enum; recurses into nested objects;
#        reports oneOf/anyOf/allOf as "not checked". Messages like
#        "response.user.id: expected integer, got string".
#        Strictness: flag missing required keys, flag extra keys not in
#        `properties`, ignore missing optional keys, never type-check
#        "[REDACTED]" values.
#
# Q11. How does the request check handle the mixed `body`?
#     (a) real body schema: validate normally; parameter map: compare key
#         names only, no type checks
#     (b) coerce strings to the declared type ("2" -> 2) before checking
#     -> (a). Coercion breeds false positives and negatives.
#
# Q12. What does the command look like?
#     -> `compare` checks every endpoint, `compare <route>` checks one.
#        Returns list[str], grouped per endpoint:
#
#            GET /users/**var**
#              status: observed 201, documented 200
#              response.email: missing (required)
#            POST /orders
#              exists in traffic, not in spec
#
#        Clean run prints "No inconsistencies found". Add it to `help`.
#        No filters (e.g. `--only status`) in v1; add once real output
#        shows how noisy it is.

from typing import Any

from milk_man.db.inspect import get_records
from milk_man.db.merge import deduplicate_endpoints, same_route
from milk_man.db.model import Endpoint, method_key, route_key
from milk_man.discover.redact import REDACTED

# observed_by flag -> the name used in findings.
_SOURCES = {"source_code": "code", "live_traffic": "traffic", "imported": "spec"}
_MISSING_SOURCES = {
    "source_code": "no source scan",
    "live_traffic": "no captured traffic",
    "imported": "no imported spec",
}
_COMBINED_SCHEMAS = ("oneOf", "anyOf", "allOf")


def compare_endpoints(route: str | None = None) -> list[str]:
    """Report where the stored sources disagree, for one route or all of them.

    Returns [] if there is nothing stored to compare.
    """
    # Folds a methodless code route into every method stored for that route.
    records = deduplicate_endpoints(get_records())
    selected = records if route is None else same_route(records, route)
    if not selected:
        return []

    active = [s for s in _SOURCES if any(_seen_in(r, s) for r in records)]
    notes = [
        f"Note: {reason}, so {_SOURCES[source]} checks were skipped"
        for source, reason in _MISSING_SOURCES.items()
        if source not in active
    ]
    if len(active) < 2:
        return [*notes, "Nothing to compare: only one source has endpoints"]

    report: list[str] = []
    used_sample = False
    for record in selected:
        sample_findings = _check_sample(record)
        used_sample = used_sample or bool(sample_findings)
        findings = _check_existence(record, active) + sample_findings
        if findings:
            method = method_key(record.get("method")) or "ANY"
            report.append(f"{method} {route_key(record.get('route') or '')}")
            report.extend(f"  {finding}" for finding in findings)

    if used_sample:
        report.append("Note: traffic is judged by the last observed sample only")
    return notes + (report or ["No inconsistencies found"])


def _seen_in(record: Endpoint, source: str) -> bool:
    """Return True if the record was observed by the source."""
    return bool(record.get("observed_by", {}).get(source))


def _check_existence(record: Endpoint, active: list[str]) -> list[str]:
    """Flag a record that some of the active sources have and others lack."""
    present = [_SOURCES[s] for s in active if _seen_in(record, s)]
    missing = [_SOURCES[s] for s in active if not _seen_in(record, s)]
    if not present or not missing:
        return []
    return [f"exists in {' and '.join(present)}, not in {' or '.join(missing)}"]


def _check_sample(record: Endpoint) -> list[str]:
    """Flag where the last observed sample does not match the spec."""
    if not (_seen_in(record, "live_traffic") and _seen_in(record, "imported")):
        return []
    return _check_status(record) + _check_response(record) + _check_request(record)


def _is_success(status: int | None) -> bool:
    """Return True for a 2xx status, the only kind the spec record documents."""
    return status is not None and 200 <= status < 300


def _check_status(record: Endpoint) -> list[str]:
    """Flag an observed 2xx status that differs from the documented one."""
    observed = record.get("response_status")
    documented = record.get("documented_status")
    if not _is_success(observed) or documented is None or observed == documented:
        return []
    return [f"status: observed {observed}, documented {documented}"]


def _check_response(record: Endpoint) -> list[str]:
    """Flag a 2xx response body that does not fit the documented schema."""
    body = record.get("response_body")
    schema = record.get("response_schema")
    # An empty list or object is stored as None, so None says nothing.
    if body is None or not schema or not _is_success(record.get("response_status")):
        return []
    return _check_schema(_unwrap(body, schema), schema, "response")


def _check_request(record: Endpoint) -> list[str]:
    """Flag a captured request that does not fit the documented one.

    Parameters are compared by name only: query values are always captured as
    strings, so their types say nothing.
    """
    body = record.get("body")
    schema = record.get("body_schema")
    if not body or not schema:
        return []
    if _is_parameter_map(schema):
        return [f"request.{name}: not in spec" for name in body if name not in schema]
    # The proxy stores a JSON body that is not an object under "_json".
    if "_json" in body and "_json" not in (schema.get("properties") or {}):
        body = body["_json"]
    return _check_schema(body, schema, "request")


def _is_parameter_map(schema: dict[str, Any]) -> bool:
    """Return True if body_schema is a {parameter name: schema} map.

    Every value in a map is itself a schema, while a real schema has plain
    values such as "type": "object". The exception is a schema holding only
    "properties", whose value maps names to schemas.
    """
    if not all(isinstance(value, dict) for value in schema.values()):
        return False
    properties = schema.get("properties")
    return not properties or not all(isinstance(v, dict) for v in properties.values())


def _unwrap(body: Any, schema: dict[str, Any]) -> Any:
    """Undo the {"value": ...} / {"raw": ...} wrapper body_as_dict() adds to
    non-object bodies, unless the schema documents that key.
    """
    if isinstance(body, dict) and len(body) == 1:
        key = next(iter(body))
        if key in {"value", "raw"} and key not in (schema.get("properties") or {}):
            return body[key]
    return body


def _check_schema(value: Any, schema: Any, path: str) -> list[str]:
    """Return every way a value does not fit a schema, each prefixed by its path."""
    if not isinstance(schema, dict) or value == REDACTED:
        return []
    combined = next((key for key in _COMBINED_SCHEMAS if key in schema), None)
    if combined is not None:
        return [f"{path}: not checked ({combined})"]
    if value is None and schema.get("nullable"):
        return []

    expected = schema.get("type")
    types = expected if isinstance(expected, list) else [expected] if expected else []
    actual = _json_type(value)
    if types and actual not in types and not (actual == "integer" and "number" in types):
        return [f"{path}: expected {' or '.join(types)}, got {actual}"]

    options = schema.get("enum")
    if isinstance(options, list) and value not in options:
        return [f"{path}: {value!r} is not one of {', '.join(map(repr, options))}"]

    if isinstance(value, dict):
        return _check_object(value, schema, path)
    if isinstance(value, list):
        found = [
            finding
            for item in value
            for finding in _check_schema(item, schema.get("items"), f"{path}[]")
        ]
        # Items usually share a fault; report it once.
        return list(dict.fromkeys(found))
    return []


def _check_object(value: dict[str, Any], schema: dict[str, Any], path: str) -> list[str]:
    """Check an object's required, documented and undocumented keys."""
    required = schema.get("required")
    findings = [
        f"{path}.{key}: missing (required)"
        for key in (required if isinstance(required, list) else [])
        if key not in value
    ]
    properties = schema.get("properties")
    if not properties:
        return findings
    for key, item in value.items():
        if key in properties:
            findings += _check_schema(item, properties[key], f"{path}.{key}")
        else:
            findings.append(f"{path}.{key}: not in spec")
    return findings


def _json_type(value: Any) -> str:
    """Return the JSON Schema type name of a parsed JSON value."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int) or (isinstance(value, float) and value.is_integer()):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    return "array" if isinstance(value, list) else "object"

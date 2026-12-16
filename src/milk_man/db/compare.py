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
    if (
        types
        and actual not in types
        and not (actual == "integer" and "number" in types)
    ):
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


def _check_object(
    value: dict[str, Any], schema: dict[str, Any], path: str
) -> list[str]:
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

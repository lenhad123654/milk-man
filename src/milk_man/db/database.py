"""Read/write access to {work_path}/milk-man/endpoints.json.

Every feature that stores endpoints goes through the public functions here.
Normalization lives in milk_man.db.model and merge rules in milk_man.db.merge.
"""

import json
import os
import sys
import tempfile
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from milk_man.db.merge import (
    deduplicate_endpoints,
    find_endpoint,
    merge_endpoint_data,
    merge_update,
    same_route,
)
from milk_man.db.model import (
    DOCUMENTED_FIELDS,
    Endpoint,
    body_as_dict,
    is_ignored_endpoint,
    method_key,
    new_endpoint,
    route_key,
)
from milk_man import work_path


def match_var_endpoints(route1: str) -> str | None:
    """Return the stored route in endpoints.json that matches route1 via path variables.

    A "**var**" segment in a stored route matches any single segment. For example,
    if route1 is "/users/123" and endpoints.json contains "/users/**var**", this
    returns "/users/**var**". Returns None if route1 is stored literally or nothing
    matches.
    """
    route1 = route_key(route1)
    stored_routes = {
        route_key(e["route"]) for e in _read_endpoints(work_path.endpoints_file())
    }
    if route1 in stored_routes:
        return None

    split_route1 = route1.split("/")

    def specificity(stored_route: str) -> tuple[tuple[bool, ...], str]:
        # Literal segments beat "**var**", earliest segment first, so
        # "/users/**var**/settings" wins over "/users/**var**/**var**".
        return tuple(s == "**var**" for s in stored_route.split("/")), stored_route

    for stored_route in sorted(stored_routes, key=specificity):
        split_endpoint = stored_route.split("/")
        if "**var**" not in split_endpoint or len(split_endpoint) != len(split_route1):
            continue
        if all(
            stored == "**var**" or stored == actual
            for stored, actual in zip(split_endpoint, split_route1)
        ):
            return stored_route

    return None


def _read_endpoints(endpoints_file: Path) -> list[Endpoint]:
    """Load the endpoint list from the file; return [] if it does not exist."""
    if not endpoints_file.exists():
        return []
    with endpoints_file.open("r", encoding="utf-8") as file:
        endpoints = json.load(file)
    if not isinstance(endpoints, list):
        raise ValueError(f"Expected a list of endpoints in {endpoints_file}.")
    return endpoints


def _write_endpoints(endpoints_file: Path, endpoints: list[Endpoint]) -> None:
    """Write endpoints to the file as JSON, skipping ignored routes,
    normalizing body/response_body to dicts, and bringing records written by
    older versions up to date (route_key() routes, every field present).
    """
    endpoints_file.parent.mkdir(parents=True, exist_ok=True)
    for endpoint in endpoints:
        if isinstance(endpoint.get("route"), str):
            endpoint["route"] = route_key(endpoint["route"])
    endpoints = [
        endpoint for endpoint in endpoints if not is_ignored_endpoint(endpoint)
    ]
    for endpoint in endpoints:
        for field in ("body", "response_body"):
            if field in endpoint:
                endpoint[field] = body_as_dict(endpoint[field])
        for field in (*DOCUMENTED_FIELDS, "example_route"):
            endpoint.setdefault(field, None)
    _atomic_write_text(endpoints_file, json.dumps(endpoints, indent=4) + "\n")


def _atomic_write_text(target: Path, text: str) -> None:
    """Write text to a temporary file beside target, then swap it into place.

    Readers see either the old file or the new one, never a half-written one.
    """
    fd, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        _replace_with_retry(temp_name, target)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def _replace_with_retry(source: str, target: Path) -> None:
    """os.replace, retried briefly on Windows.

    Windows refuses to replace a file another process has open, and readers
    (inspect, the proxy's route lookup) open endpoints.json without the lock.
    """
    attempts = 20 if sys.platform == "win32" else 1
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


@contextmanager
def _file_lock(lock_path: Path) -> Iterator[None]:
    """Hold an exclusive lock on lock_path, shared by every milk-man process.

    The lock lives in its own file because _atomic_write_text replaces
    endpoints.json, and a lock on a replaced file protects nothing.
    Not reentrant: never nest two locks on the same path in one process.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock_file:
        if sys.platform == "win32":
            import msvcrt

            lock_file.seek(0)
            # LK_LOCK retries for about 10 seconds, then raises OSError.
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


@contextmanager
def _endpoint_store() -> Iterator[list[Endpoint]]:
    """Load deduplicated endpoints, let the caller change the list in place,
    then deduplicate and save it.

    The REPL and the proxy are separate processes, so the whole
    read-modify-write holds a file lock. After the block exits the list holds
    the deduplicated records that were saved.
    """
    endpoints_file = work_path.endpoints_file()
    with _file_lock(endpoints_file.with_name(endpoints_file.name + ".lock")):
        endpoints = deduplicate_endpoints(_read_endpoints(endpoints_file))
        yield endpoints
        endpoints[:] = deduplicate_endpoints(endpoints)
        _write_endpoints(endpoints_file, endpoints)


def _upsert_source_endpoint(
    endpoints: list[Endpoint], route: str, method: str | None
) -> None:
    """Record a route discovered in source code, merging with existing records.

    A methodless route is merged into a matching methodless record, or marks
    every record for that route as seen in source code. A method-specific
    route merges into its exact match or claims a methodless record.
    """
    endpoint = new_endpoint(route, method, source_code=True)
    candidates = same_route(endpoints, route)
    matching = find_endpoint(candidates, method)

    if matching is not None:
        merge_endpoint_data(matching, endpoint)
    elif method is None and candidates:
        for existing in candidates:
            existing.setdefault("observed_by", {})["source_code"] = True
    else:
        endpoints.append(endpoint)


def clean_endpoints() -> None:
    """Deduplicate endpoints.json and drop ignored static/media routes."""
    with _endpoint_store():
        pass


def save_source_endpoints(entries: Iterable[tuple[str, str | None]]) -> None:
    """Save (route, method) pairs discovered in source code."""
    with _endpoint_store() as endpoints:
        for route, method in entries:
            _upsert_source_endpoint(endpoints, route, method_key(method))


def save_endpoints_to_file(routes: Iterable[str], method: str | None = None) -> None:
    """Save routes discovered in source code, all with the same (optional) method."""
    save_source_endpoints((route, method) for route in routes)


def save_fastapi_endpoints_to_file(routes: Iterable[dict[str, Any]]) -> None:
    """Save FastAPI routes (dicts with 'route' and 'method') discovered in source code."""
    save_source_endpoints(
        (info["route"], info.get("method"))
        for info in routes
        if isinstance(info.get("route"), str)
    )


def save_imported_endpoints(endpoints: Iterable[dict[str, Any]]) -> None:
    """Persist endpoint records discovered from an API specification."""
    with _endpoint_store() as existing_data:
        for imported in endpoints:
            route = imported.get("route")
            if not isinstance(route, str):
                raise ValueError("Imported endpoints must have a string route.")

            endpoint = new_endpoint(route, imported.get("method"), imported=True)
            merge_endpoint_data(endpoint, imported)
            endpoint["observed_by"]["imported"] = True
            _apply_import_to_existing(existing_data, endpoint)
            existing_data.append(endpoint)


def _apply_import_to_existing(endpoints: list[Endpoint], imported: Endpoint) -> None:
    """Prepare the records an imported operation will merge into.

    A spec is a snapshot, so the documented fields are replaced outright,
    including with None when the spec no longer documents a detail (merging
    never lets an empty value overwrite). Records never seen in live traffic
    also have their observed fields emptied: anything there can only be spec
    data written before the documented fields existed.
    """
    method = method_key(imported.get("method"))
    for existing in same_route(endpoints, imported["route"]):
        if method_key(existing.get("method")) != method:
            continue
        for field in DOCUMENTED_FIELDS:
            existing[field] = imported.get(field)
        if not existing.get("observed_by", {}).get("live_traffic", False):
            existing["body"] = {}
            existing["response_body"] = None
            existing["response_status"] = None


def get_dict_from_file(route: str) -> Endpoint | None:
    """Return the first stored endpoint matching the route, or None if not found."""
    matches = same_route(_read_endpoints(work_path.endpoints_file()), route)
    return matches[0] if matches else None


def update_endpoint(route: str, **updates: Any) -> Endpoint | None:
    """Update (or create) the endpoint for a route with the given fields.

    Used by the traffic proxy. Returns None when no endpoint matches and no
    method was given to create one; otherwise returns the saved endpoint.
    """
    method = method_key(updates.get("method"))
    if method is None and not same_route(
        _read_endpoints(work_path.endpoints_file()), route
    ):
        return None

    with _endpoint_store() as endpoints:
        candidates = same_route(endpoints, route)
        endpoint = find_endpoint(candidates, method)
        if endpoint is None and method is None and candidates:
            endpoint = candidates[0]

        if endpoint is None:
            # method is set here: a methodless update with no match returned above.
            endpoint = new_endpoint(
                route,
                method,
                live_traffic=True,
                source_code=any(
                    e.get("observed_by", {}).get("source_code", False)
                    for e in candidates
                ),
                imported=any(
                    e.get("observed_by", {}).get("imported", False) for e in candidates
                ),
            )
            endpoints.append(endpoint)

        normalized_updates = dict(updates)
        if "method" in normalized_updates:
            normalized_updates["method"] = method
        merge_update(endpoint, normalized_updates)

    return next(
        (
            saved
            for saved in endpoints
            if saved.get("route") == endpoint.get("route")
            and method_key(saved.get("method")) == method
        ),
        endpoint,
    )

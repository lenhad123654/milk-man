import json

from milk_man import work_path
from milk_man.db.merge import same_route
from milk_man.db.model import Endpoint, method_key

# /inspect command logic


def get_records() -> list[Endpoint]:
    """Return every stored endpoint record, sorted by route and method."""
    endpoints_file = work_path.endpoints_file()
    if not endpoints_file.exists():
        return []

    with endpoints_file.open("r", encoding="utf-8") as file:
        data = json.load(file)
    # .get() returns None for "method": null, so fall back explicitly.
    data.sort(key=lambda x: (x.get("route") or "", x.get("method") or ""))
    return data


def get_all() -> list[str]:
    """Return a sorted, formatted summary line for every stored endpoint."""
    return [
        f"'{endpoint.get('route')}' [{endpoint.get('method') or 'ANY'}]"
        for endpoint in get_records()
    ]


def get_details(route: str, method: str | None = None) -> Endpoint | None:
    """Return the stored endpoint for a route, or None if not found.

    Without a method, the route's first endpoint by method name is returned.
    """
    for endpoint in same_route(get_records(), route):
        if method is None or method_key(endpoint.get("method")) == method_key(method):
            return endpoint
    return None

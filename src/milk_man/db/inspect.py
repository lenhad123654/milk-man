import json

from milk_man import work_path
from milk_man.db.model import Endpoint, route_key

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


def get_details(args: list) -> dict | None:
    """Return the details of a specific endpoint, or None if not found."""
    endpoints_file = work_path.endpoints_file()
    if not endpoints_file.exists():
        return None

    with endpoints_file.open("r", encoding="utf-8") as file:
        data = json.load(file)
        for endpoint in data:
            if endpoint.get("route") == args[0] and endpoint.get("method") == args[1]:
                return endpoint
    return None

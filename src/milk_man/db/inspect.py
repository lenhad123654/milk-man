import json

from milk_man import work_path
from milk_man.db.model import route_key

# /inspect command logic


def get_all() -> list[str]:
    """Return a sorted, formatted summary line for every stored endpoint."""
    endpoints_file = work_path.endpoints_file()
    if not endpoints_file.exists():
        return []

    with endpoints_file.open("r", encoding="utf-8") as file:
        data = json.load(file)
        # sort the data by route and method for consistent output
        # .get() returns None for "method": null, so fall back explicitly.
        data.sort(key=lambda x: (x.get("route") or "", x.get("method") or ""))

        return [
            f"'{endpoint.get('route')}' [{endpoint.get('method') or 'ANY'}]"
            for endpoint in data
        ]


def get_details(route: str) -> dict | None:
    """Return the stored endpoint matching the route, or None if not found."""
    endpoints_file = work_path.endpoints_file()
    if not endpoints_file.exists():
        return None

    with endpoints_file.open("r", encoding="utf-8") as file:
        data = json.load(file)
        for endpoint in data:
            endpoint_route = endpoint.get("route")
            if (
                isinstance(endpoint_route, str)
                and route_key(endpoint_route) == route_key(route)
            ):
                return endpoint
    return None

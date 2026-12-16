from milk_man.commands.registry import Result, register
from milk_man.db.database import (
    save_endpoints_to_file,
    save_fastapi_endpoints_to_file,
)
from milk_man.discover.scanner import django_scan, fastapi_scan, flask_scan

USAGE = """Usage: scan [django] [--resolve]
       scan <flask|fastapi> [file]

Scans the active project for API routes (Django urls.py, Flask routes, \
or FastAPI endpoints) and saves them to endpoints.json. Scans only \
parse the source and never run it. 'discover' is an alias for \
'scan'.

  file       The one Python file to read for Flask or FastAPI. Without \
it, Milk-Man picks a file itself, so name it if routes are missing.
  --resolve  Ask Django's own URL resolver instead, falling back to \
parsing urls.py. This imports the project's settings and URL \
modules with the project's interpreter, which RUNS PROJECT CODE: \
only use it on projects you trust."""


def run(args: list[str]) -> Result:
    framework = args[0].lower() if args else "django"
    if framework == "django":
        # The resolver imports the project's settings and URL modules, so
        # it runs project code: only on an explicit --resolve.
        url_patterns = django_scan(resolve="--resolve" in args[1:])
    elif framework == "flask":
        url_patterns = flask_scan(args[1:] if len(args) > 1 else "")
    elif framework == "fastapi":
        url_patterns = fastapi_scan(args[1:] if len(args) > 1 else "")
    else:
        return f"Error: Unknown framework: {args[0]}. Use django, flask or fastapi."

    if isinstance(url_patterns, list) and not url_patterns:
        return []
    if isinstance(url_patterns, list) and isinstance(url_patterns[0], dict):
        save_fastapi_endpoints_to_file(url_patterns)
        return url_patterns
    if isinstance(url_patterns, list) and isinstance(url_patterns[0], str):
        save_endpoints_to_file(url_patterns)
        return url_patterns

    if isinstance(url_patterns, str) and url_patterns.startswith("Error"):
        return url_patterns
    return f"Error: {url_patterns}"


register(["scan", "discover"], run, USAGE)

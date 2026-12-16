from milk_man.commands.registry import Result, register
from milk_man.discover.openapi import import_openapi

USAGE = """Usage: import <file>

Imports an OpenAPI 3.0 or 3.1 JSON or YAML specification. \
'openapi' is an alias for 'import'."""


def run(args: list[str]) -> Result:
    if not args:
        return "Error: No specification path provided."
    try:
        imported = import_openapi(args[0])
    except (OSError, ValueError) as error:
        return f"Error: {error}"
    return [f"{endpoint['method']} {endpoint['route']}" for endpoint in imported]


register(["import", "openapi"], run, USAGE)

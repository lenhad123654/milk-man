from milk_man.commands.registry import Result, register
from milk_man.db.compare import compare_endpoints

USAGE = """Usage: compare [route]

  compare          Check every stored endpoint.
  compare <route>  Check one route.

Shows endpoints missing from the code, traffic or spec, and \
statuses, requests and responses that do not match the spec. \
It does not say which side is wrong. Only the last observed \
sample is checked, and nothing is saved."""


def run(args: list[str]) -> Result:
    if not args:
        return compare_endpoints()
    return (
        compare_endpoints(args[0]) or f"Error: No endpoint found for route '{args[0]}'."
    )


register(["compare"], run, USAGE)

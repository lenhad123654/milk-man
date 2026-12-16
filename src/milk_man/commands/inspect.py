from milk_man.commands.registry import Result, register
from milk_man.db.inspect import get_all, get_details

USAGE = """Usage: inspect [all|details <route> [method]]

  inspect                           List all discovered endpoints.
  inspect details <route> [method]  Show one endpoint's stored details.

Without a method, the route's first method alphabetically is shown."""


def show_details(args: list[str]) -> Result:
    if not args:
        return "Error: No route provided for 'inspect details'."
    details = get_details(args[0], args[1] if len(args) > 1 else None)
    if details is None:
        return f"Error: No endpoint found for route '{args[0]}'."
    return details


def run(args: list[str]) -> Result:
    if not args or args[0].lower() == "all":
        return get_all()
    if args[0].lower() == "details":
        return show_details(args[1:])
    return f"Error: Unknown inspect command: {args[0]}"


register(["inspect"], run, USAGE)

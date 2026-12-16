from milk_man.commands.registry import Result, register
from milk_man.config import set_client_port

USAGE = """Usage: set port <port>

Sets the port your API runs on (8000 by default). 'traffic open' \
forwards to it and 'test make' uses it in URLs. A proxy that is \
already running keeps its old port until it is reopened."""


def set_port(args: list[str]) -> Result:
    try:
        port = int(args[0])
        set_client_port(port)
        return f"Client port set to {port}."
    except (IndexError, ValueError):
        return "Error: Invalid port specified for 'set port'."


def run(args: list[str]) -> Result:
    if not args:
        return "Error: No args provided for 'set'."
    if args[0].lower() == "port":
        return set_port(args[1:])
    return f"Error: Unknown setting: {args[0]}"


register(["set"], run, USAGE)

from milk_man.commands.registry import Result, register
from milk_man.config import get_client_port
from milk_man.discover.traffic import app_choices, proxy_is_listening, proxy_port

USAGE = """Usage: traffic <open [port]|status|close>

  traffic open [port]  Start the proxy and forward requests to port.
  traffic status       Show whether the proxy is running.
  traffic close        Stop the proxy.

Without a port, requests go to the one from 'set port' (8000 by \
default). Send your requests to the proxy, at 127.0.0.1:12345 \
unless MILK_MAN_PROXY_PORT is set, to have them recorded."""


def open_proxy(args: list[str]) -> Result:
    try:
        client_port = int(args[0]) if args else get_client_port()
    except ValueError:
        return "Error: Invalid client port specified."

    listening_port = proxy_port()

    # check if a previous proxy process is already running on the listening port
    if proxy_is_listening(listening_port):
        return (
            f"Traffic proxy is already running on port {listening_port}; "
            f"forwarding to port {client_port}."
        )

    app_choices("open", client_port)
    return (
        f"Traffic proxy opened on port {listening_port}, "
        f"forwarding to port {client_port}."
    )


def run(args: list[str]) -> Result:
    if not args:
        return "Error: No subcommand provided for 'traffic'."
    if args[0] == "open":
        return open_proxy(args[1:])
    if args[0] == "close":
        app_choices("close", 0)
        return "Traffic proxy closed."
    if args[0] == "status":
        return app_choices("status", 0)
    return f"Error: Unknown traffic command: {args[0]}"


register(["traffic"], run, USAGE)

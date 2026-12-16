# Command definitions and dispatch.


def main(command: str, args: list[str]) -> str | list[str] | dict | None:
    """Dispatch a command and its arguments to the matching feature.

    Returns a string, list, or dict for display; errors start with 'Error:'.
    """
    return f"Error: Unknown command: {command}"

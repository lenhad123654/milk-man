from milk_man.commands.registry import Result, register
from milk_man.db.database import clean_endpoints

USAGE = """Usage: file clean

Removes routes beginning with '/static/' or '/media/' \
from endpoints.json."""


def run(args: list[str]) -> Result:
    if not args:
        return "Error: No args provided for 'file'."
    if args[0].lower() == "clean":
        try:
            clean_endpoints()
            return "Endpoints cleaned."
        except Exception as e:
            return f"Error cleaning endpoints: {e}"
    return f"Error: Unknown file command: {args[0]}"


register(["file"], run, USAGE)

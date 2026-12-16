import importlib
import pkgutil

from milk_man.commands.registry import Result, commands

for module in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{module.name}")


def main(command: str, args: list[str]) -> Result:
    if command not in commands:
        return f"Error: Unknown command: {command}"
    return commands[command].run(args)

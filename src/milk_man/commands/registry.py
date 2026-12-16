from collections.abc import Callable
from dataclasses import dataclass

Result = str | list[str] | dict | None  # Result types


@dataclass
class Command:
    run: Callable[[list[str]], Result]
    usage: str
    summary: str | None = None


commands: dict[str, Command] = {}


def register(names: list[str], run: Callable[[list[str]], Result], usage: str) -> None:
    for name in names:
        commands[name] = Command(run, usage)

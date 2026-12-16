"""Tests for the command registry: registering, loading and dispatching commands."""

import importlib
import pkgutil

import pytest

from milk_man import commands
from milk_man.commands import registry

COMMAND_MODULES = [
    module.name
    for module in pkgutil.iter_modules(commands.__path__)
    if module.name != "registry"
]


@pytest.fixture
def empty_registry(monkeypatch):
    """Swap in an empty registry so test commands never reach the real one."""
    entries: dict[str, registry.Command] = {}
    monkeypatch.setattr(registry, "commands", entries)
    monkeypatch.setattr(commands, "commands", entries)
    return entries


def test_register_stores_the_function_and_usage(empty_registry):
    def run(args: list[str]) -> registry.Result:
        return "hi"

    registry.register(["greet"], run, "Usage: greet")

    assert list(empty_registry) == ["greet"]
    assert empty_registry["greet"].run is run
    assert empty_registry["greet"].usage == "Usage: greet"


def test_register_adds_every_alias(empty_registry):
    registry.register(["greet", "hello"], lambda args: "hi", "Usage: greet")

    assert commands.main("greet", []) == "hi"
    assert commands.main("hello", []) == "hi"


@pytest.mark.parametrize("result", ["text", ["a", "b"], {"key": 1}, [], None])
def test_main_passes_args_and_returns_the_result_unchanged(empty_registry, result):
    received = []

    def run(args: list[str]) -> registry.Result:
        received.append(args)
        return result

    registry.register(["greet"], run, "Usage: greet")

    assert commands.main("greet", ["a", "b c"]) is result
    assert received == [["a", "b c"]]


def test_main_with_empty_registry_returns_error(empty_registry):
    assert commands.main("scan", []) == "Error: Unknown command: scan"


@pytest.mark.parametrize("name", ["nope", "", "registry", "import_"])
def test_main_unknown_command_returns_error(name):
    assert commands.main(name, []) == f"Error: Unknown command: {name}"


@pytest.mark.parametrize("name", COMMAND_MODULES)
def test_every_command_file_registers_itself(name):
    module = importlib.import_module(f"milk_man.commands.{name}")

    assert module.run in [entry.run for entry in registry.commands.values()]


def test_expected_names_and_aliases_are_registered():
    # A fixed list, so a lost command or alias is noticed. Extend it when adding one.
    assert set(registry.commands) == {
        "compare",
        "discover",
        "file",
        "help",
        "import",
        "inspect",
        "openapi",
        "path",
        "scan",
        "set",
        "test",
        "traffic",
    }


@pytest.mark.parametrize(("alias", "name"), [("discover", "scan"), ("openapi", "import")])
def test_aliases_run_the_same_function(alias, name):
    assert registry.commands[alias].run is registry.commands[name].run


@pytest.mark.parametrize("name", sorted(registry.commands))
def test_help_shows_the_registered_usage(name):
    usage = registry.commands[name].usage

    assert usage.startswith("Usage: ")
    assert commands.main("help", [name]) == usage
    assert commands.main("help", [name.upper()]) == usage

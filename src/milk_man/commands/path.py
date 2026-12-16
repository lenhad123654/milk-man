from milk_man import work_path
from milk_man.commands.registry import Result, register

USAGE = """Usage: path [directory]

With no directory, shows the active project path. \
Otherwise changes the active project path."""


def run(args: list[str]) -> Result:
    if not args:
        return work_path.path
    return work_path.change_path(" ".join(args))


register(["path"], run, USAGE)

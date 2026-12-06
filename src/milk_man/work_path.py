import os
import sys
from pathlib import Path


# The proxy subprocess does not run in the project directory, so it is told
# the project through this variable.
PROJECT_PATH_ENV = "MILK_MAN_PROJECT_PATH"

path = os.environ.get(PROJECT_PATH_ENV) or os.getcwd()

DATA_DIR_NAME = "milk-man"


def data_dir() -> Path:
    """Return the active project's milk-man data directory."""
    return Path(path) / DATA_DIR_NAME


GITIGNORE_TEXT = (
    "# Created by milk-man. Captured traffic can hold tokens and personal data,\n"
    "# so nothing in this folder is committed. Delete this file to opt out.\n"
    "*\n"
)


def ensure_data_dir() -> Path:
    """Create the data directory, with a .gitignore that keeps it out of git, and return it."""
    directory = data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    gitignore = directory / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(GITIGNORE_TEXT, encoding="utf-8")
    return directory


def endpoints_file() -> Path:
    """Return the path of the active project's endpoints.json."""
    return data_dir() / "endpoints.json"


def tester_file() -> Path:
    """Return the path of the active project's tester.json."""
    return data_dir() / "tester.json"


def proxy_pid_file() -> Path:
    """Return the path of the file that stores the traffic proxy's process ID."""
    return data_dir() / ".proxy.pid"


def change_path(new_path: str) -> str:
    """Change the active project directory; return the path, or an error string on failure."""
    try:
        expanded = os.path.expanduser(new_path)
        os.chdir(expanded)
        global path
        path = os.getcwd()
        return new_path
    except OSError as e:
        return f"Error changing path: {e}"


# to get the path of the python executble in the working directory
# fallback to the global python executable if not found
def get_exec_path() -> str:
    venv_dirs = [".venv", "venv"]
    candidates: list[str] = []

    if sys.platform == "win32":
        for vdir in venv_dirs:
            candidates.extend(
                [
                    os.path.join(path, vdir, "Scripts", "python.exe"),
                    os.path.join(path, vdir, "Scripts", "python"),
                    os.path.join(path, vdir, "bin", "python.exe"),
                    os.path.join(path, vdir, "bin", "python"),
                ]
            )
    else:
        for vdir in venv_dirs:
            candidates.extend(
                [
                    os.path.join(path, vdir, "bin", "python"),
                    os.path.join(path, vdir, "bin", "python3"),
                    os.path.join(path, vdir, "Scripts", "python.exe"),
                    os.path.join(path, vdir, "Scripts", "python"),
                ]
            )

    for venv_python in candidates:
        if os.path.exists(venv_python):
            return venv_python

    return sys.executable

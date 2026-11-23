import os
import sys
from pathlib import Path


path = os.getcwd()

DATA_DIR_NAME = "milk-man"


def data_dir() -> Path:
    """Return the active project's milk-man data directory."""
    return Path(path) / DATA_DIR_NAME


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

"""Find the routes a project declares in its source code.

The Flask, FastAPI and default Django scans parse files with ast in this
process and never run the project's code. Only the opt-in Django resolver
(scan django --resolve) starts the project's own interpreter and imports its
URL configuration, which runs project code.
"""

import json
import pathlib
import subprocess
from collections.abc import Callable
from typing import Any

from milk_man import work_path
from milk_man.discover.scripts import (
    DJANGO_RESOLVER_SEARCH,
    django_ast_routes,
    fastapi_ast_routes,
    flask_ast_routes,
)


def _find_target_file(pattern: str) -> pathlib.Path | None:
    """Find the first file matching the pattern, skipping virtualenv, git, and build folders."""
    root = pathlib.Path(work_path.path)
    ignored = {".venv", "venv", ".git", "__pycache__", "build", "dist"}
    for candidate in root.rglob(pattern):
        if any(part in ignored for part in candidate.parts):
            continue
        return candidate
    return None


def _parse_routes(
    file_path: pathlib.Path, extract: Callable[[str], list[Any]]
) -> list[Any] | str:
    """Run an AST extractor on a file; return its routes, or an error string."""
    try:
        source = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return f"Error: Could not read {file_path}: {error}"
    try:
        return extract(source)
    except (SyntaxError, ValueError, RecursionError) as error:
        return f"Error: Could not parse {file_path}: {error}"


def _django_resolver_routes() -> list[str] | str:
    """Ask the project's Django resolver for its URL patterns.

    This imports the project's settings and URL modules, so it runs project
    code. Isolated mode (-I) keeps planted modules such as ast.py or json.py
    in the project directory from shadowing the standard library.
    """
    try:
        result = subprocess.run(
            [str(work_path.get_exec_path()), "-I", "-c", DJANGO_RESOLVER_SEARCH],
            cwd=work_path.path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as error:
        stderr = getattr(error, "stderr", None)
        detail = f"\n{stderr.strip()}" if stderr else ""
        return f"Error: The Django resolver failed: {error}{detail}"

    try:
        url_patterns = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        return f"Error decoding JSON output: {error}"
    return url_patterns


def django_scan(resolve: bool = False) -> list[str] | str:
    """Find Django URL patterns by AST-parsing urls.py.

    With resolve=True, first asks the project's own Django resolver (which runs
    project code) and falls back to the AST scan if it fails.
    Returns a list of route strings, or an error string.
    """
    url_file_path = _find_target_file("urls.py")
    if url_file_path is None:
        try:
            url_file_path = list(pathlib.Path(work_path.path).rglob("urls.py"))[0]
        except IndexError:
            return "Error: No urls.py file found in the project directory."

    if resolve:
        resolved = _django_resolver_routes()
        if isinstance(resolved, list):
            return resolved

    return _parse_routes(url_file_path, django_ast_routes)


def _resolve_scan_file(path: str | list[str] | tuple[str, ...] | None) -> pathlib.Path | str:
    """Return the file a Flask/FastAPI scan should read, or an error string."""
    if isinstance(path, (list, tuple)):
        path = " ".join(path).strip() if path else ""
    if not path:
        url_file_path = _find_target_file("*.py")
        if url_file_path is None:
            try:
                url_file_path = list(pathlib.Path(work_path.path).rglob("*.py"))[0]
            except IndexError:
                return "Error: No .py file found in the specified directory."
        return url_file_path

    url_file_path = pathlib.Path(path)
    if not url_file_path.is_absolute():
        url_file_path = pathlib.Path(work_path.path) / url_file_path
    return url_file_path


def flask_scan(path: str | list[str] | None = None) -> list[str] | str:
    """Find Flask routes by AST-parsing a given .py file (or the first one found).

    Returns a list of routes, or an error string.
    """
    url_file_path = _resolve_scan_file(path)
    if isinstance(url_file_path, str):
        return url_file_path
    return _parse_routes(url_file_path, flask_ast_routes)


def fastapi_scan(path: str | list[str] | None = None) -> list[dict[str, str]] | str:
    """Find FastAPI routes by AST-parsing a given .py file (or the first one found).

    Returns a list of route dicts, or an error string.
    """
    url_file_path = _resolve_scan_file(path)
    if isinstance(url_file_path, str):
        return url_file_path
    return _parse_routes(url_file_path, fastapi_ast_routes)

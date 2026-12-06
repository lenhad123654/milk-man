"""Route extraction for each framework.

The AST functions only parse source text with ast.parse, which never runs
it, so they are safe on untrusted projects and run in the milk-man process.
DJANGO_RESOLVER_SEARCH is different: it imports the project's settings and
URL modules, so it runs project code and is only used when asked for.
"""

import ast

HTTP_METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "trace"}


def _string_value(node: ast.AST | None) -> str | None:
    """Return the value of a string literal node, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    """Return the value of a call's keyword argument, or None."""
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _route_decorators(tree: ast.AST) -> list[ast.Call]:
    """Return every call-style decorator on an attribute, like @app.get(...)."""
    return [
        decorator
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        for decorator in node.decorator_list
        if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
    ]


def django_ast_routes(source: str) -> list[str]:
    """Return the string routes passed to path() and re_path() in a urls.py source."""
    url_routes = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id not in {"path", "re_path"} or not node.args:
            continue
        route = _string_value(node.args[0])
        if route is not None:
            url_routes.append(route)
    return list(dict.fromkeys(url_routes))


def flask_ast_routes(source: str) -> list[str]:
    """Return the routes of @app.route() / @blueprint.route() decorators in a source."""
    url_routes = []
    for decorator in _route_decorators(ast.parse(source)):
        if decorator.func.attr != "route" or not decorator.args:  # type: ignore[attr-defined]
            continue
        route = _string_value(decorator.args[0])
        if route is not None:
            url_routes.append(route)
    return list(dict.fromkeys(url_routes))


def fastapi_ast_routes(source: str) -> list[dict[str, str]]:
    """Return {"route", "method"} dicts for FastAPI route decorators in a source."""
    url_routes = []
    for decorator in _route_decorators(ast.parse(source)):
        decorator_name = decorator.func.attr.lower()  # type: ignore[attr-defined]
        if decorator_name not in HTTP_METHODS | {"api_route"}:
            continue

        route_node = (
            decorator.args[0] if decorator.args else _keyword(decorator, "path")
        )
        route = _string_value(route_node or _keyword(decorator, "url"))
        if route is None:
            continue

        if decorator_name == "api_route":
            methods_node = _keyword(decorator, "methods")
            methods = []
            if isinstance(methods_node, (ast.List, ast.Tuple, ast.Set)):
                methods = [
                    value.upper()
                    for value in map(_string_value, methods_node.elts)
                    if value
                ]
            methods = methods or ["GET"]
        else:
            methods = [decorator_name.upper()]

        url_routes.extend({"route": route, "method": method} for method in methods)

    # Remove duplicates while preserving order.
    return list({(r["route"], r["method"]): r for r in url_routes}.values())


# Run with "python -I", which leaves the project directory off sys.path. The
# project root is appended rather than prepended, so the standard library
# and installed packages always win over same-named files in the project.
DJANGO_RESOLVER_SEARCH = (
    ""
    "import os\n"
    "import sys\n"
    "sys.path.append(os.getcwd())\n"
    "from django.urls import get_resolver\n"
    "import json\n"
    "url_patterns = [str(pattern) for pattern in get_resolver().url_patterns]\n"
    "print(json.dumps(url_patterns))"
)

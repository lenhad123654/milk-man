# AGENTS.md — AI Developer & Agent Integration Guide for Milk-Man

> **Target Audience:** All AI coding agents (and human engineers) implementing features, bug fixes, refactors, or extensions in the `milk-man` codebase.
> **Objective:** Ensure all features integrate flawlessly with existing architecture, data schemas, CLI UX, and test suites.

---

## 1. Project Mission & Core Concept

**Milk-Man** is a developer-facing CLI tool designed to discover, capture, and inspect API endpoints for web applications

```mermaid
flowchart TD
    User["Developer CLI / REPL (`src/milk_man/app.py`)"] --> Dispatch["Command Dispatcher (`src/milk_man/commands/`)"]
    
    subgraph Discovery ["Discovery Engines"]
        Scan["Static & Resolver Scanner (`src/milk_man/discover/scanner.py`)"]
        Proxy["Live Traffic Proxy (`src/milk_man/discover/traffic.py`)"]
        Importer["Spec Importer (`src/milk_man/discover/openapi.py`)"]
    end
    
    subgraph State ["Global State & Config"]
        WP["Target Directory (`src/milk_man/work_path.py`)"]
        CFG["Port Configuration (`src/milk_man/config.py`)"]
    end

    subgraph Storage ["Canonical Persistence"]
        DB["Data Layer & Merger (`src/milk_man/db/database.py`)"]
        File[("`{work_path}/milk-man/endpoints.json`")]
        Inspect["Inspector (`src/milk_man/db/inspect.py`)"]
        Compare["Comparer (`src/milk_man/db/compare.py`)"]
    end

    subgraph Testing ["Request Tests"]
        Sender["Test Runner & Templates (`src/milk_man/sender/sending.py`)"]
        Tester[("`{work_path}/milk-man/tester.json`")]
    end

    Dispatch --> Scan
    Dispatch --> Proxy
    Dispatch --> Importer
    Dispatch --> Inspect
    Dispatch --> Compare
    Dispatch --> Sender
    Dispatch --> WP
    Dispatch --> CFG

    Scan --> DB
    Proxy --> DB
    Importer --> DB
    DB <--> File
    File --> Inspect
    Inspect --> Compare
    File --> Sender
    Sender <--> Tester
```

The tool unifies three views of an API:
1. **Declared API**: What is declared in source code routing (discovered via AST / resolver).
2. **Observed API**: What actually flows over HTTP during runtime (captured via FastAPI proxy).
3. **Documented API**: What is specified in contracts (imported from OpenAPI / Swagger).

---

## 2. Workspace & Environment Conventions

- **Python Version:** Python >= 3.10 (see `pyproject.toml`).
- **Package Manager & Runner:** `uv`.
- **Command Runner:** Always run tests and scripts using `uv run` (e.g., `uv run pytest`).
- **Dependencies:** Managed in `pyproject.toml`. Do not introduce heavyweight dependencies (like massive ORMs or external databases) without explicit need. Core libraries: `fastapi`, `httpx`, `python-multipart`, `pyyaml`, `rich`, `uvicorn`. Development tools: `pytest`, `pytest-cov`, `ruff`.

### Essential Commands
```bash
# Run the complete test suite
uv run pytest

# Run a specific test file with verbose output
uv run pytest tests/test_database.py -v

# Lint (CI runs this too)
uv run ruff check src tests

# Launch interactive REPL locally
uv run milk-man
```

---

## 3. Architecture & Repository Layout

```
milk-man/
├── pyproject.toml              # Project metadata & dependencies (uv build backend)
├── AGENTS.md                   # This integration guide
├── README.md                   # User documentation
├── TESTER.md                   # Automated testing format documentation
├── src/
│   └── milk_man/               # The one installed package
│       ├── __init__.py         # CLI entry point (`main()`)
│       ├── app.py              # Interactive Rich REPL & input tokenizer
│       ├── commands/           # One file per command, each registering itself
│       │   ├── __init__.py     # Imports every command file; `main()` dispatcher
│       │   ├── registry.py     # `Command`, the `commands` dictionary & `register()`
│       │   ├── help.py         # Help overview & `help <command>`
│       │   └── ...             # compare, file, import_, inspect, path, scan, set, test, traffic
│       ├── config.py           # Config state (client target port)
│       ├── work_path.py        # Active project directory, data dir & cross-platform venv resolver
│       ├── discover/           # API discovery & capture layer
│       │   ├── openapi.py      # OpenAPI 3.0 & 3.1 JSON/YAML specification parser
│       │   ├── redact.py       # Masks secret-looking keys in captured traffic
│       │   ├── scanner.py      # Framework URL scanners (Django AST/resolver, Flask, FastAPI)
│       │   ├── scripts.py      # In-process AST route extractors & the Django resolver script
│       │   └── traffic.py      # Cross-platform FastAPI reverse proxy capturing live HTTP traffic
│       ├── db/                 # Data persistence & query layer
│       │   ├── compare.py      # Read-only report of where code, traffic and spec disagree
│       │   ├── database.py     # endpoints.json locked, atomic read/write & public save/update API
│       │   ├── merge.py        # Merge, lookup & deduplication rules
│       │   ├── model.py        # Endpoint factory & route/method normalization
│       │   └── inspect.py      # Formatted query & retrieval for REPL
│       └── sender/             # HTTP request execution and test-template generation
│           └── sending.py      # Tester runner and template generator
└── tests/                      # Pytest suite with isolated fixtures
    ├── conftest.py             # Shared fixtures (fake_project, seed_endpoints)
    ├── test_app.py
    ├── test_commands.py
    ├── test_compare.py
    ├── test_config.py
    ├── test_database.py
    ├── test_db_helpers.py
    ├── test_inspect.py
    ├── test_openapi.py
    ├── test_redact.py
    ├── test_registry.py
    ├── test_scanner.py
    ├── test_sender.py
    ├── test_traffic.py
    └── test_work_path.py
```

### Packaging & Module Distribution Note
`src/` holds a single package, `milk_man`; `db`, `discover` and `sender` are subpackages of it.
- Always import through it: `from milk_man.db.database import ...`, `from milk_man.discover.scanner import ...`, `from milk_man.sender.sending import ...`. Never add a new top-level package: generic names such as `db` clash with packages in the target project's venv.
- `pyproject.toml` sets `[tool.uv.build-backend] module-name = "milk_man"`.
- The proxy runs as `uvicorn milk_man.discover.traffic:app` with its working directory set to the directory holding `milk_man`, never the target project, and learns the project from `MILK_MAN_PROJECT_PATH`.
- Virtual environment detection in `work_path.py` and traffic proxy process management in `traffic.py` are cross-platform (supporting Linux, macOS, and Windows).

### Running untrusted projects
Treat the target project as untrusted. Scans parse source with `ast` in-process and never run it; only `scan django --resolve` runs project code, through the project interpreter with `-I`. Do not add code that imports, executes or starts a subprocess from the project directory without an explicit opt-in.

---

## 4. The Canonical Data Contract (`endpoints.json`)

All features that create, update, or read endpoints **MUST** adhere strictly to the storage contract defined in `db/model.py` (record shape) and `db/database.py` (persistence).

### 4.1 Storage Location Rule
> [!IMPORTANT]
> The database file is **NEVER** stored directly at the Milk-Man repository root!  
> It is stored relative to the active target workspace directory:  
> `Path(work_path.path) / "milk-man" / "endpoints.json"`  
> Always resolve it with `work_path.endpoints_file()` (likewise `work_path.tester_file()`, `work_path.proxy_pid_file()`, `work_path.data_dir()`).

### 4.2 Canonical Endpoint Schema
Each record in `endpoints.json` is a JSON object conforming strictly to this structure:

```python
{
    "route": str,  # route_key() form, e.g. "/customer/categories" or "/users/**var**"
    "method": str
    | None,  # Uppercase HTTP method: "GET", "POST", etc., or None if unspecified
    "observed_by": {
        "source_code": bool,  # True if discovered through AST or runtime code scan
        "live_traffic": bool,  # True if captured through reverse proxy
        "imported": bool,  # True if imported from OpenAPI/Swagger or external schema
    },
    # Observed: the latest live-traffic sample. Never written by import.
    "body": dict,  # Request payload, query parameters or form keys
    "response_body": dict | None,  # Response payload, wrapped if not an object (see below)
    "response_status": int | None,  # Observed HTTP status code
    # Documented: what an imported spec says. Never changed by live traffic.
    "body_schema": dict | None,  # Request schema (or path/query parameter schemas)
    "response_schema": dict | None,  # Schema of the lowest documented 2xx response
    "documented_status": int | None,  # That lowest documented 2xx status code
    # Latest concrete path seen by the proxy; only set on "**var**" routes.
    "example_route": str | None,  # e.g. "/users/42" (no query string)
}
```

`new_endpoint` writes every field (`body` defaults to `{}`, the rest to `None`),
and every write to `endpoints.json` adds fields missing from older records and
rewrites their routes to `route_key()` form. Readers should still use `.get()`,
because a file that has not been written since an upgrade keeps its old shape.

Payloads are always stored as objects. A response that is not a JSON object is
wrapped: `{"value": ...}` for other JSON values and `{"raw": "..."}` for text.
The proxy stores a JSON request body that is not an object under `"_json"`.

When records merge, a non-empty payload or schema replaces the old value as a
whole and is never blended key by key; an empty value never overwrites. An
import is the exception: it sets the documented fields outright, so a detail
the spec no longer documents goes back to `None`.

### 4.3 Route & Method Normalization
- **Routes:** Handled via `milk_man.db.model.route_key(route)`. Strips leading and trailing slashes and guarantees a leading slash (unless root `"/"`). Any segment holding a path variable (`<int:pk>`, `{id}`, `(?P<year>...)`) becomes `**var**`, and `re_path` anchors (`^`, `$`) are dropped. `new_endpoint` stores routes in this form.
- **Variable matching:** The proxy uses `milk_man.db.database.match_var_endpoints(path)` to record `/users/42` against a stored `/users/**var**`. A fixed route (`/users/me`) wins over a variable one.
- **Methods:** Handled via `milk_man.db.model.method_key(method)`. Returns uppercase (e.g. `"GET"`) or `None`.
- **Identity:** An endpoint is uniquely identified by `(route_key(route), method_key(method))`.
- **Methodless Merging:** When an endpoint is discovered via code scanning without a method (`method=None`), and later observed via live traffic with `method="GET"`, the deduplication logic in `db/merge.py` merges the records into the method-specific endpoint.

### 4.4 Storage Safety
- Writes go through `_endpoint_store()`, which holds a cross-process file lock (`endpoints.json.lock`) for the whole read-modify-write and swaps the file in atomically. The REPL and the proxy are separate processes, so never write `endpoints.json` any other way. The lock is not reentrant: never nest `_endpoint_store()`.
- Call `work_path.ensure_data_dir()` before creating files in the data dir; it adds a `.gitignore` that keeps captured data out of git.
- The proxy masks secret-looking keys (`milk_man.discover.redact`) in request bodies, query values and JSON responses before storing them.

### 4.5 Data Access Rules
Do **not** implement custom ad-hoc JSON file writing routines in new modules. Instead:
- Use `milk_man.db.model.new_endpoint(route, method, ...)` to build a record; never write the dict literal by hand.
- Use `milk_man.db.database.save_source_endpoints(pairs)` (or the `save_endpoints_to_file(routes, method=None)` wrapper) for routes found in source code.
- Use `milk_man.db.database.save_imported_endpoints(endpoints)` for spec imports.
- Use `milk_man.db.database.update_endpoint(route, **updates)` for updating endpoint details (such as observed traffic, response status, payloads).
- Use `milk_man.db.inspect.get_records()` for full records, or `get_all()` / `get_details(route, method=None)` for display.

---

## 5. REPL & Command Dispatch Integration

When adding new commands or flags, update the complete REPL lifecycle:

### 5.1 Step 1: Input Parsing (`src/milk_man/app.py`)
- `execute_request(request: str)` splits user input via `shlex.split`.
- Strips leading slashes (`/inspect` and `inspect` behave identically).
- Handles natural language aliases if helpful (e.g., `scan this project` -> `scan django`).

### 5.2 Step 2: Command File (`src/milk_man/commands/<name>.py`)
- Create one file per command holding a `USAGE` string, `run(args: list[str]) -> Result`, and a closing `register(["name", "alias"], run, USAGE)`. `commands/__init__.py` imports every file in the folder, so `main()` needs no change.
- If the name is a Python keyword, add an underscore to the file name (`import_.py`).
- Keep only argument handling and messages here; the real work belongs in `discover/`, `db/` or `sender/`.
- Respect return type contracts handled by `app.py`:
  - `list[str]`: Rendered line-by-line with clean spacing; an empty list prints "No endpoints found."
  - `dict`: Formatted using `rich.pretty.Pretty` with indent guides.
  - `str`: Displayed directly; ordinary messages use `markup=False`, while test pass/fail messages use Rich markup.
  - `None`: Silent success.
  - Errors: Return a string starting with `"Error: <details>"`.

  The `file clean` command removes `/static/` and `/media/` routes from the
  active project's `endpoints.json` file.

### 5.3 Step 3: Help Documentation (`src/milk_man/commands/help.py`)
- `help <command>` shows the `USAGE` text the command registered; no extra code is needed.
- Add the new command to the handwritten `OVERVIEW` in `help.py`.
- `exit` is handled by the REPL loop in `app.py` and is not registered; its help text lives in `help.py`.

### 5.4 Step 4: Tests
- Add the command's names to the fixed list in `tests/test_registry.py` and test its behavior in `tests/test_commands.py`.
- Patch dependencies where the command file uses them, e.g. `milk_man.commands.scan.django_scan`.

---

## 6. Quality Standards & Python 3 Conventions

### 6.1 Python Syntax & Typing Rules
- **Type Annotations:** All new functions and public methods must have complete type hints (e.g., `def run(path: Path) -> list[str]:`).
- **Union Types:** Use modern union syntax `str | None` instead of `Optional[str]` or `Union[str, None]`.
- **File Encodings:** Always specify `encoding="utf-8"` when calling `.open()` or `read_text()`.
- **String Formatting:** Use f-strings for error messages and output formatting.

### 6.2 Safety & Defensive Programming
- **Binary Payloads:** In the proxy or HTTP handlers, never blindly call `.decode("utf-8")` without `errors="replace"` or binary guards (to prevent `UnicodeDecodeError` on images/files).
- **Subprocesses:** Always pass `check=True` (or handle `CalledProcessError`), set explicit `timeout`s, and capture both `stdout` and `stderr`.
- **Unbound Variables:** Ensure all loops or try-blocks guarantee variable assignment before referencing (e.g., initialize `result = None` before subprocess execution).

---

## 7. Testing Guidelines & Fixtures

The test suite must stay reliable and run in a few seconds.

### 7.1 The Fixture Contract (`tests/conftest.py`)
Never touch real files or the current directory in tests! Always use the existing fixtures:

```python
def test_my_feature(fake_project, seed_endpoints):
    # 1. Arrange: seed data into fake_project/milk-man/endpoints.json
    seed_endpoints([{"route": "/api/users", "method": "GET", "body": {}}])

    # 2. Act: Call your function
    result = get_details("/api/users")

    # 3. Assert: Validate return types and data integrity
    assert result is not None
    assert result["method"] == "GET"
```

### 7.2 Testing Checklist for Every Pull Request / Feature
- [ ] Unit tests for new logic (use `@pytest.mark.parametrize` for input variations and edge cases).
- [ ] Test the empty state (no file, empty directory, missing endpoint).
- [ ] Test return types and error strings (`assert isinstance(...)`).
- [ ] If adding a command, follow the test steps in section 5.4.
- [ ] Verify that `uv run pytest` and `uv run ruff check src tests` both pass before completing work.

# Milk-Man

<p align="center">
  <strong>A CLI for discovering, capturing, inspecting, and reconciling web APIs.</strong>
</p>

<p align="center">
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10%20|%203.11%20|%203.12%20|%203.13%20|%203.14-blue.svg?style=flat-square" alt="Python Versions"></a>
  <a href="https://github.com/astral-sh/uv"><img src="https://img.shields.io/badge/packaging-uv-purple.svg?style=flat-square" alt="uv"></a>
  <a href="#"><img src="https://img.shields.io/badge/platform-Linux%20|%20macOS%20|%20Windows-lightgrey.svg?style=flat-square" alt="Cross Platform"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg?style=flat-square" alt="License: MIT"></a>
</p>

---

> **DISCLAIMER:** Milk-Man is actively developed and is not yet a finished,
> production-ready product. Features and interfaces may change, and unexpected
> behavior is still possible. Please test it against your own projects and
> report issues or suggestions through GitHub.

## Problem and Approach

In modern software development, web APIs live in three fragmented realities:

1. **Declared API:** What routes are registered in application source code (Django, Flask, FastAPI).
2. **Observed API:** What requests actually travel across the wire at runtime with live payloads and HTTP statuses.
3. **Documented API:** What contracts are written in OpenAPI / Swagger specifications.

These three views constantly drift apart. Developers build endpoints that remain undocumented, schemas change without contract updates, and dead routes clutter codebases.

**Milk-Man** stores these perspectives in a shared endpoint database
(`milk-man/endpoints.json`). It can scan codebases, proxy HTTP traffic, import
OpenAPI contracts, inspect endpoint state in an interactive REPL, and generate
API test templates.

```text
       Declared API                Observed API               Documented API
  (Django / Flask / FastAPI)     (Live HTTP Traffic)      (OpenAPI 3.0 / 3.1 Specs)
               │                          │                           │
               └────────────────────── milk-man ──────────────────────┘
                                          │
                                   endpoints.json
                                          │
                     ┌────────────────────┴────────────────────┐
                     ▼                                         ▼
           Interactive REPL Inspector                  Automated Test Runner
            (`inspect`, `inspect details`)             (`test`, `test make`)
```

---

## Features

- **Multi-framework route discovery:** Scans **Django**, **Flask**, and **FastAPI** applications using AST and framework resolver methods.
- **Traffic reverse proxy:** Uses FastAPI and HTTPX to capture request and response payloads plus status codes while filtering hop-by-hop headers.
- **OpenAPI 3.0 and 3.1 importer:** Reads JSON or YAML contracts, resolves local `$ref` pointers, and extracts request and response schemas.
- **Endpoint deduplication:** Merges declared routes, live traffic observations, and imported specifications.
- **HTTP test runner:** Generates test templates from the endpoint database with `test make` and runs configured tests.
- **Captured data stays private:** Values of secret-looking keys (`password`, `token`, `api_key`, `session`, ...) in request bodies, query strings and JSON responses are stored as `[REDACTED]`. The `milk-man/` folder gets a `.gitignore` containing `*`, so `endpoints.json` and `tester.json` are not committed; delete that file if you want to commit them.
- **Cross-platform support:** Supports Linux, macOS, and Windows, including platform-specific virtual environment and process handling.
- **Interactive REPL:** Provides command-line inspection, formatted output, and a small set of natural-language aliases.

---

## Quickstart

### 1. Installation

Install globally or as a developer tool with [`uv`](https://docs.astral.sh/uv/):

```bash
uv tool install milk-man
```

Or install with `pip`:

```bash
pip install milk-man
```

For local development or cloning the repository:

```bash
git clone https://github.com/lenhad123654/milk-man.git
cd milk-man
uv run milk-man
```

---

### 2. Basic Workflow

Navigate to the target project directory and launch Milk-Man:

```bash
cd my-web-app
milk-man
```

You are greeted by the interactive REPL:

```text
Milk man
Use 'help' for assistance.

milk-man › 
```

#### Step 1: Scan Source Code
Automatically extract declared routes from your framework:

```text
milk-man › scan django
  /api/users/
  /api/auth/login/
  /health/
```

*(You can also scan Flask or FastAPI apps with `scan flask` or `scan fastapi`.)*

Scans parse your source files and never run them. `scan django --resolve` asks
Django's own URL resolver instead; that imports your settings and URL modules
with the project's interpreter, so it runs project code. Only use it on
projects you trust.

#### Step 2: Import an OpenAPI Contract
Merge your OpenAPI documentation into the endpoint database:

```text
milk-man › import openapi.yaml
  GET /api/users
  POST /api/users
  GET /api/products/**var**
```

#### Step 3: Capture Live Traffic
Start the transparent reverse proxy (default listening on port `12345`, forwarding to your app on port `8000`):

```text
milk-man › traffic open 8000
Traffic proxy opened on port 12345, forwarding to port 8000.
```

Direct your frontend, test client, or curl requests to `http://127.0.0.1:12345`. Every request and response payload is recorded and merged into `endpoints.json`.

Check proxy health or stop it at any time:

```text
milk-man › traffic status
Proxy is open

milk-man › traffic close
Traffic proxy closed.
```

#### Step 4: Inspect Unified Endpoints
List all endpoints or view detailed payload schemas and observation sources:

```text
milk-man › inspect
  '/api/users' [GET]
  '/api/users' [POST]
  '/health' [GET]

milk-man › inspect details /api/users
```

```json
{
    "route": "/api/users",
    "method": "POST",
    "body": {
        "name": "Ada Lovelace",
        "email": "ada@example.com"
    },
    "observed_by": {
        "source_code": true,
        "live_traffic": true,
        "imported": true
    },
    "response_body": {
        "id": 1,
        "status": "created"
    },
    "response_status": 201
}
```

If scans include framework-generated static or media routes, remove them with:

```text
milk-man › file clean
Endpoints cleaned.
```

#### Step 5: Generate & Run API Tests
Automatically scaffold test cases from your observed endpoints and execute assertions:

```text
milk-man › test make
Test templates created in /path/to/my-web-app/milk-man/tester.json. Please edit them as needed.

milk-man › test
PASSED 'api-users-post'. Response matched expected result.
PASSED 'health-get'. Response matched expected result.
```

---

## Command Reference

| Command | Arguments | Description |
| :--- | :--- | :--- |
| **`scan`** | `[django \| flask \| fastapi] [file]` | Discovers routes by parsing project source code (Django, Flask, or FastAPI). `scan django --resolve` uses Django's resolver, which runs project code. |
| **`import`** *(or `openapi`)* | `<file>` | Imports OpenAPI 3.0/3.1 JSON or YAML specification and extracts schemas. |
| **`traffic open`** | `[client_port]` | Starts the reverse proxy on port `12345` and forwards requests to the target port. |
| **`traffic status`** | — | Displays whether the background traffic proxy is currently listening. |
| **`traffic close`** | — | Stops the traffic proxy and releases the port. |
| **`inspect`** *(or `inspect all`)* | — | Lists all discovered endpoints with HTTP methods and routes. |
| **`inspect details`** | `<route>` | Displays the complete JSON record (payloads, status, sources) for a route. |
| **`test`** | — | Runs all test definitions configured in `milk-man/tester.json`. |
| **`test`** | `<name>` | Runs a specific named test case. |
| **`test make`** | — | Generates `milk-man/tester.json` starter templates from `endpoints.json`. |
| **`file clean`** | — | Removes `/static/` and `/media/` routes from `endpoints.json`. |
| **`path`** | — | Prints the active project directory path. |
| **`path`** | `<directory>` | Switches the active project directory (supports `~` expansion). |
| **`set port`** | `<port>` | Configures the default target API port (default: `8000`). |
| **`help`** | `[command]` | Displays interactive help reference or details for a specific command. |
| **`exit`** *(or `quit`)* | — | Exits the interactive Milk-Man REPL. |

---

## The Endpoint Data Contract (`endpoints.json`)

Features write to and read from an endpoint database stored in the target project:
`<target-project>/milk-man/endpoints.json`

```json
[
  {
    "route": "/api/v1/users",
    "method": "POST",
    "body": {
      "username": "ada",
      "email": "ada@example.com"
    },
    "observed_by": {
      "source_code": true,
      "live_traffic": true,
      "imported": true
    },
    "response_body": {
      "id": 42,
      "username": "ada"
    },
    "response_status": 201,
    "body_schema": {
      "type": "object",
      "properties": {"username": {"type": "string"}, "email": {"type": "string"}}
    },
    "response_schema": {
      "type": "object",
      "properties": {"id": {"type": "integer"}, "username": {"type": "string"}}
    },
    "documented_status": 201,
    "example_route": null
  }
]
```

- `body`, `response_body` and `response_status` hold the latest **observed** live-traffic sample.
- `body_schema`, `response_schema` and `documented_status` hold what an imported spec **documents**; traffic never changes them, and a re-import replaces them (clearing any detail the spec no longer documents).
- Path variables are stored as `**var**` (`/users/<int:pk>/` and `/users/{id}` both become `/users/**var**`). For those routes, `example_route` keeps the latest concrete path the proxy saw (e.g. `/users/42`), which `test make` uses as the template URL.

### Route & Method Normalization
- **Unique Identification:** An endpoint is uniquely keyed by `(normalized_route, method)`.
- **Methodless Merging:** A route discovered via static scanning without a method (`method: None`) is automatically merged into method-specific entries (`GET`, `POST`, etc.) when observed in live traffic or specs.
- **Traceability:** The `observed_by` flags track exactly where each piece of information originated.

---

## Automated Testing with `tester.json`

Milk-Man includes a lightweight testing engine built for API validation. The test configuration is stored at `<target-project>/milk-man/tester.json`.

```json
{
  "create-user": {
    "url": "http://127.0.0.1:8000/api/users/",
    "method": "POST",
    "headers": {
      "Content-Type": "application/x-www-form-urlencoded"
    },
    "body": {
      "name": "Ada",
      "email": "ada@example.com"
    },
    "expected": 201
  },
  "health-check": {
    "url": "http://127.0.0.1:8000/health/",
    "method": "GET",
    "expected": {
      "status_code": 200,
      "body": {
        "status": "ok"
      }
    }
  }
}
```

- **Status Check:** Set `"expected": <int>` to assert status code.
- **Body Validation:** Set `"expected": { "status_code": <int>, "body": { ... } }` for exact JSON response validation.

For advanced usage and headers, see [TESTER.md](./TESTER.md).

---

## Architecture and System Design

```mermaid
flowchart TD
    User["Developer CLI / REPL (`src/milk_man/app.py`)"] --> Dispatch["Command Dispatcher (`src/milk_man/commands.py`)"]
    
    subgraph Discovery ["Discovery Engines"]
        Scan["Code Scanner (`src/milk_man/discover/scanner.py`)<br/>Django • Flask • FastAPI"]
        Proxy["Live Traffic Proxy (`src/milk_man/discover/traffic.py`)<br/>FastAPI • HTTPX • Starlette"]
        Importer["Spec Importer (`src/milk_man/discover/openapi.py`)<br/>OpenAPI 3.0 / 3.1 • JSON • YAML"]
    end
    
    subgraph State ["Global State & Config"]
        WP["Target Directory & Venv Resolver (`src/milk_man/work_path.py`)"]
        CFG["Port Configuration (`src/milk_man/config.py`)"]
    end

    subgraph Storage ["Canonical Persistence & Verification"]
        DB["Data Layer & Merger (`src/milk_man/db/database.py`)"]
        File[("`{work_path}/milk-man/endpoints.json`")]
        Inspect["Inspector (`src/milk_man/db/inspect.py`)"]
        Sender["Automated Test Runner (`src/milk_man/sender/sending.py`)"]
    end

    Dispatch --> Scan
    Dispatch --> Proxy
    Dispatch --> Importer
    Dispatch --> Inspect
    Dispatch --> Sender
    Dispatch --> WP
    Dispatch --> CFG

    Scan --> DB
    Proxy --> DB
    Importer --> DB
    DB <--> File
    Inspect <--> File
    Sender <--> File
```

### Cross-Platform Engineering
Milk-Man includes platform-specific support for Windows, macOS, and Linux:
- **Virtualenv Resolution:** Dynamically inspects `.venv/bin/python` on Unix and `.venv\Scripts\python.exe` on Windows.
- **Proxy Socket Inspection:** Automatically utilizes `ss` on Linux, `lsof` on macOS, and `netstat` on Windows, coupled with background `.proxy.pid` tracking.
- **Path Escaping:** Tokenizer guards against backslash stripping on Windows shells while preserving POSIX ergonomics on macOS/Linux.

---

## Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `MILK_MAN_PROXY_PORT` | `12345` | Port on which the Milk-Man reverse proxy listens. |
| `MILK_MAN_CLIENT_PORT` | `8000` | Target service port to which live requests are forwarded. |
| `MILK_MAN_PROJECT_PATH` | current directory | Project directory to start in. Milk-Man sets it for the proxy, which does not run inside the project. |

---

## Development and Contributing

Milk-Man requires Python 3.10+ and uses [`uv`](https://docs.astral.sh/uv/) for dependency resolution and packaging:

```bash
# Clone the repository
git clone https://github.com/lenhad123654/milk-man.git
cd milk-man

# Install dependencies and sync virtual environment
uv sync

# Run the complete test suite (95 unit and integration tests)
uv run pytest

# Run tests with verbose output
uv run pytest -v

# Build the distributable wheel and source archive
uv build
```

Agents should use [AGENTS.md](./AGENTS.md) for architectural guidelines, canonical data schemas, and integration patterns.

---

## License

Milk-Man is open-source software licensed under the [MIT License](./LICENSE).

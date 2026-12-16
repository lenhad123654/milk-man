# Milk-Man

Milk-Man is a small command-line tool for getting a rough list of the HTTP
endpoints a Python web project has, and for keeping what it finds in one JSON
file you can look through.

**This is a personal learning project, not a professional product.** It is
unfinished, it has not been tested much outside its own test suite, and its
commands and file formats may change. Don't rely on it for anything important.

## What it is for

When you work on a web API, the list of endpoints lives in a few places at
once: the routes declared in the code, the requests that actually get sent
while the app runs, and the OpenAPI file (if there is one). Milk-Man collects
endpoints from those three places into `milk-man/endpoints.json` inside your
project, and records which of the three each endpoint came from.

It does that with these tools, all run from an interactive prompt:

- **scan**: reads route definitions from Django, Flask or FastAPI source files.
- **traffic**: a local proxy that forwards requests to your app and records what
  went through it.
- **import**: reads an OpenAPI 3.0 or 3.1 file (JSON or YAML).
- **compare**: shows where those three sources disagree.
- **test**: generates simple request templates from the stored endpoints and
  checks each response's status code, or its status code and exact body.

## Installing

Milk-Man needs Python 3.10 or newer and [uv](https://docs.astral.sh/uv/).
Run it from a clone of this repository:

```bash
git clone https://github.com/lenhad123654/milk-man.git
cd milk-man
uv run milk-man
```

## Using it

Start it from your project's directory (or use `path <directory>` once it is
running). Type `help` for the full command list.

```text
milk-man › scan django
milk-man › import openapi.yaml
milk-man › traffic open 8000
milk-man › inspect
milk-man › inspect details /api/users
milk-man › compare
milk-man › test make
milk-man › test
milk-man › exit
```

| Command | What it does |
| :--- | :--- |
| `scan [django]` | Reads routes from a Django `urls.py`. |
| `scan <flask\|fastapi> [file]` | Reads routes from one Python file. Without `file`, Milk-Man picks one itself. |
| `scan django --resolve` | Asks Django's own URL resolver instead. This **runs your project's code**. |
| `import <file>` | Imports an OpenAPI 3.0/3.1 JSON or YAML file. |
| `traffic open [port]` | Starts the proxy on `127.0.0.1:12345`, forwarding to `127.0.0.1:<port>` (default 8000). |
| `traffic status` / `traffic close` | Shows or stops the proxy. |
| `inspect` / `inspect details <route> [method]` | Lists the stored endpoints, or shows one stored record. |
| `compare [route]` | Shows where the code, the observed traffic and the spec disagree, for every endpoint or one route. |
| `test make` | Writes `milk-man/tester.json` from the stored endpoints. |
| `test` / `test <name>` | Runs every test in `tester.json`, or one of them. |
| `file clean` | Removes routes under `/static/` and `/media/`. |
| `path [directory]` | Shows or changes the project directory. |
| `set port <port>` | Sets the port of your app (default 8000). |

`discover` is an alias for `scan`, `openapi` for `import` and `quit` for `exit`.

The proxy port and app port can also be set with the `MILK_MAN_PROXY_PORT` and
`MILK_MAN_CLIENT_PORT` environment variables. [TESTER.md](./TESTER.md)
describes the `tester.json` format.

## Where it stores things

Everything goes in a `milk-man/` folder inside your project:
`endpoints.json`, `tester.json`, a lock file and the proxy's process ID.
Milk-Man adds a `.gitignore` containing `*` to that folder, so none of it is
committed unless you delete that file.

Each record keeps only the **latest** request and response the proxy saw for
that endpoint, not a history.

## Development

```bash
uv sync
uv run pytest
uv run ruff check src tests
```

[AGENTS.md](./AGENTS.md) describes the code layout and the `endpoints.json`
format in more detail.

## License

[MIT](./LICENSE)

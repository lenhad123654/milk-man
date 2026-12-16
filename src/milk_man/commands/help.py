from milk_man.commands.registry import Result, commands, register

USAGE = """Usage: help [command]

With no command, lists every command. \
Otherwise shows details for that command."""

# The REPL loop in app.py handles exit itself, so it is not a registered command.
EXIT_USAGE = """Usage: exit

Quits Milk-Man. 'quit' is an alias for 'exit'."""

OVERVIEW = """Milk-Man command reference

Discovery:
  scan [django|flask|fastapi] [file]  Find API routes in the source code
  scan django --resolve               Ask Django itself (runs project code)
  import <file>                       Import an OpenAPI JSON or YAML file

Traffic:
  traffic open [port]                 Start the traffic proxy
  traffic status                      Show the proxy status
  traffic close                       Stop the traffic proxy

Inspection:
  inspect                             List all discovered endpoints
  inspect details <route> [method]    Show details for one endpoint
  compare [route]                     Show where code, traffic and spec disagree

Testing:
  test                                Run every test in tester.json
  test <name>                         Run one named test
  test make                           Create tester.json templates

File management:
  file clean                          Remove static and media routes

Configuration:
  path                                Show the active project path
  path <directory>                    Change the active project path
  set port <port>                     Set the target API port

Other:
  help [command]                      Show this help or command details
  exit                                Quit Milk-Man

Run 'help <command>' for more information."""


def run(args: list[str]) -> Result:
    if not args:
        return OVERVIEW
    topic = args[0].lower()
    if topic in {"exit", "quit"}:
        return EXIT_USAGE
    if topic in commands:
        return commands[topic].usage
    return f"Error: Unknown help topic: {args[0]}"


register(["help"], run, USAGE)

# Command definitions and dispatch.


def main(command: str, args: list[str]) -> str | list[str] | dict | None:
    """Dispatch a command and its arguments to the matching feature.

    Returns a string, list, or dict for display; errors start with 'Error:'.
    """
    if command == "help":
        if not args:
            return (
                "Milk-Man command reference\n"
                "\n"
                "Discovery:\n"
                "  scan [django|flask|fastapi] [file]  Find API routes in the source code\n"
                "  scan django --resolve               Ask Django itself (runs project code)\n"
                "  import <file>                       Import an OpenAPI JSON or YAML file\n"
                "\n"
                "Traffic:\n"
                "  traffic open [port]                 Start the traffic proxy\n"
                "  traffic status                      Show the proxy status\n"
                "  traffic close                       Stop the traffic proxy\n"
                "\n"
                "Inspection:\n"
                "  inspect                             List all discovered endpoints\n"
                "  inspect details <route> [method]    Show details for one endpoint\n"
                "  compare [route]                     Show where code, traffic and spec disagree\n"
                "\n"
                "Testing:\n"
                "  test                                Run every test in tester.json\n"
                "  test <name>                         Run one named test\n"
                "  test make                           Create tester.json templates\n"
                "\n"
                "File management:\n"
                "  file clean                          Remove static and media routes\n"
                "\n"
                "Configuration:\n"
                "  path                                Show the active project path\n"
                "  path <directory>                    Change the active project path\n"
                "  set port <port>                     Set the target API port\n"
                "\n"
                "Other:\n"
                "  help [command]                      Show this help or command details\n"
                "  exit                                Quit Milk-Man\n"
                "\n"
                "Run 'help <command>' for more information."
            )
        topic = args[0].lower()
        if topic == "help":
            return (
                "Usage: help [command]\n"
                "\n"
                "With no command, lists every command. "
                "Otherwise shows details for that command."
            )
        elif topic in {"exit", "quit"}:
            return (
                "Usage: exit\n"
                "\n"
                "Quits Milk-Man. 'quit' is an alias for 'exit'."
            )
        return f"Error: Unknown help topic: {args[0]}"
    else:
        return f"Error: Unknown command: {command}"

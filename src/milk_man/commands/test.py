from milk_man.commands.registry import Result, register
from milk_man.sender.sending import make_templates, send_all_tests, send_test

USAGE = """Usage: test [make|<name>]

  test          Run every test in milk-man/tester.json.
  test <name>   Run one named test.
  test make     Create tester.json templates from endpoints.json,
                replacing any existing file.

See TESTER.md for the tester.json format."""


def run(args: list[str]) -> Result:
    if not args:
        return send_all_tests()
    if args[0].lower() == "make":
        return make_templates()
    if args[0]:
        return send_test(args[0])
    return None


register(["test"], run, USAGE)

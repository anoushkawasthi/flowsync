"""The `buildberry` command. Each command is one file in `commands/`, so there's no list to keep here."""

import sys
from importlib import import_module

import typer

from . import discover


def main() -> None:
    arguments = sys.argv[1:]
    commands = discover.commands()
    if not arguments or arguments[0] in ("-h", "--help"):
        print("Usage: buildberry <command> [options]\n\nCommands:")
        width = max(map(len, commands))
        for name, command in commands.items():
            print(f"  {name:<{width}}  {command.summary}")
        print("\n`buildberry <command> --help` says more about one of them.")
        return
    name = arguments[0]
    if name not in commands:
        raise SystemExit(f"There's no command `{name}`. The commands are: {', '.join(commands)}.")
    # Only this one is loaded, so a command works without the libraries that others need.
    module = import_module(commands[name].module)
    app = typer.Typer(add_completion=False, pretty_exceptions_enable=False)
    app.command(help=module.__doc__)(module.run)
    app(args=arguments[1:], prog_name=f"buildberry {name}")


if __name__ == "__main__":
    main()

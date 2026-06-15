"""CLI entry point for mkdocstrings.

Running ``python -m mkdocstrings`` prints environment debug information.

Running ``python -m mkdocstrings snapshot [path/to/mkdocs.yml]`` loads the
given MkDocs configuration (defaulting to ``mkdocs.yml`` in the current
directory), initializes mkdocstrings, and prints a full diagnostic snapshot
suitable for pasting into a bug report.
"""

from __future__ import annotations

import sys

from mkdocstrings._internal.debug import _print_debug_info


def _print_snapshot(config_path: str) -> None:
    """Load an MkDocs config, initialize the plugin, and print a snapshot.

    Parameters:
        config_path: Path to the ``mkdocs.yml`` file.
    """
    from mkdocs.config import load_config

    mkdocs_config = load_config(config_path)
    mkdocs_config["plugins"].run_event("startup", command="build", dirty=False)
    try:
        plugin = mkdocs_config["plugins"]["mkdocstrings"]
        # on_config initializes handlers and the extension.
        plugin.on_config(mkdocs_config)  # type: ignore[arg-type]
        snapshot = plugin.get_snapshot()
        print(snapshot.format())
    finally:
        mkdocs_config["plugins"].run_event("shutdown")


def main(args: list[str] | None = None) -> None:
    """Run the CLI.

    Parameters:
        args: Command-line arguments (defaults to ``sys.argv[1:]``).
    """
    argv = args if args is not None else sys.argv[1:]

    if not argv or argv[0] in {"-h", "--help", "help"}:
        print(
            "Usage:\n"
            "  python -m mkdocstrings                  Print environment debug info\n"
            "  python -m mkdocstrings snapshot [FILE]   Print full plugin snapshot\n"
            "                                           (FILE defaults to mkdocs.yml)\n",
        )
        return

    if argv[0] == "snapshot":
        config_path = argv[1] if len(argv) > 1 else "mkdocs.yml"
        _print_snapshot(config_path)
    else:
        print(f"Unknown command: {argv[0]}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

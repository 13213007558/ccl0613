"""Functions related to discovering paths."""
from __future__ import annotations

import logging
import os.path
from collections.abc import Callable
from collections.abc import Generator
from collections.abc import Sequence

from flake8 import utils

LOG = logging.getLogger(__name__)


def _filenames_from(
    arg: str,
    *,
    predicate: Callable[[str], bool],
) -> Generator[str]:
    """Generate filenames from an argument.

    :param arg:
        Parameter from the command-line.
    :param predicate:
        Predicate to use to filter out filenames. If the predicate
        returns ``True`` we will exclude the filename, otherwise we
        will yield it. By default, we include every filename
        generated.
    :returns:
        Generator of paths
    """
    if predicate(arg):
        return

    if os.path.isdir(arg):
        for root, sub_directories, files in os.walk(arg):
            # NOTE(sigmavirus24): os.walk() will skip a directory if you
            # remove it from the list of sub-directories.
            for directory in tuple(sub_directories):
                joined = os.path.join(root, directory)
                if predicate(joined):
                    sub_directories.remove(directory)

            for filename in files:
                joined = os.path.join(root, filename)
                if not predicate(joined):
                    yield joined
    else:
        yield arg


def expand_paths(
    *,
    paths: Sequence[str],
    stdin_display_name: str,
    filename_patterns: Sequence[str],
    exclude: Sequence[str],
) -> Generator[str]:
    """Expand out ``paths`` from commandline to the lintable files."""
    if not paths:
        paths = ["."]

    # an empty (or unset) stdin display name behaves like the default and
    # means "just read from stdin" -- this mirrors processor.FileProcessor
    stdin_name = stdin_display_name or "stdin"

    def is_excluded(arg: str) -> bool:
        if arg == "-":
            # if the stdin display name is the default, always include it
            if stdin_name == "stdin":
                return False
            # otherwise filter the display name like a real filename
            arg = stdin_name

        return utils.matches_filename(
            arg,
            patterns=exclude,
            log_message='"%(path)s" has %(whether)sbeen excluded',
            logger=LOG,
        )

    def is_included(path: str, filename: str) -> bool:
        if filename == "-":
            # the default stdin display name is always linted
            if stdin_name == "stdin":
                return True
            # otherwise filter the display name against `--filename`
            return utils.fnmatch(stdin_name, filename_patterns)
        # always lint explicitly passed (even if not matching filter)
        if path == filename:
            return True
        # otherwise, check the file against filtered patterns
        return utils.fnmatch(filename, filename_patterns)

    return (
        filename
        for path in paths
        for filename in _filenames_from(path, predicate=is_excluded)
        if is_included(path, filename)
    )

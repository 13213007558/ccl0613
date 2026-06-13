#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2016-07-25 14:57:36 +0100 (Mon, 25 Jul 2016)
#
#  https://github.com/HariSekhon/Nagios-Plugins
#
#  License: see accompanying Hari Sekhon LICENSE file
#
#  If you're using my code you're welcome to connect with me on LinkedIn
#  and optionally send me feedback to help steer this or other code I publish
#
#  https://www.linkedin.com/in/HariSekhon
#

"""

Nagios Plugin to check a Git working copy doesn't have untracked files

Written for environments where deployment servers are running off Git checkouts
to ensure that any new or changed config or code has been backported to Git

Checks:

- uncommitted unstaged changes
- untracked files
- if neither of the above are detected
  - then checks for staged but uncommitted changes to catch this final edge condition

Supports --ignore / -i (repeatable) glob patterns to exclude build artifacts
such as *.pyc, dist/*, .cache/* etc. from the check. Patterns are matched via
fnmatch against both the full relative path and the basename, so '*.pyc' will
exclude 'lib/foo.pyc' as well as 'foo.pyc'.

Requires the 'git' command in the $PATH, otherwise you can set the path to the git
executable using the environment variable GIT_PYTHON_GIT_EXECUTABLE

See also check_git_checkout_branch.py
         check_git_checkout_dirty.py

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
#from __future__ import unicode_literals

import fnmatch
import os
import sys
import traceback
import git
srcdir = os.path.abspath(os.path.dirname(__file__))
libdir = os.path.join(srcdir, 'pylib')
sys.path.append(libdir)
try:
    # pylint: disable=wrong-import-position
    from harisekhon.utils import CriticalError, validate_directory, plural
    from harisekhon import NagiosPlugin
except ImportError:
    print(traceback.format_exc(), end='')
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.2.0'


def _matches_any_pattern(path, patterns):
    """Return True if *path* matches any of the fnmatch *patterns*.

    Matches are checked against both the full relative path and the
    basename so that a pattern like '*.pyc' catches 'lib/foo.pyc' and
    'foo.pyc', while a pattern like 'dist/*' catches everything under
    the dist directory.
    """
    basename = os.path.basename(path)
    for pattern in patterns:
        if fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(basename, pattern):
            return True
    return False


def _partition_files(file_list, patterns):
    """Split *file_list* into (matched, unmatched) by ignore *patterns*."""
    if not patterns:
        return [], file_list
    matched = []
    unmatched = []
    for path in file_list:
        if _matches_any_pattern(path, patterns):
            matched.append(path)
        else:
            unmatched.append(path)
    return matched, unmatched


class CheckGitUncommittedChanges(NagiosPlugin):

    def __init__(self):
        # Python 2.x
        super(CheckGitUncommittedChanges, self).__init__()
        # Python 3.x
        # super().__init__()
        self.msg = 'CheckGitUncommittedChanges msg not defined'
        self.ok()
        self.ignore_patterns = []

    def add_options(self):
        self.add_opt('-d', '--directory', action='store', help='Path to git checkout directory')
        self.add_opt('-i', '--ignore', action='append', metavar='PATTERN',
                     help='Glob pattern of files/directories to ignore (repeatable). '
                          'Uses fnmatch; matches against both the full relative path '
                          "and the basename, e.g. '*.pyc', 'dist/*', '__pycache__/*'. "
                          'May be specified multiple times.')

    def run(self):
        directory = self.get_opt('directory')
        validate_directory(directory)
        directory = os.path.abspath(directory)

        raw_patterns = self.get_opt('ignore') or []
        # Strip whitespace but keep empty patterns out
        self.ignore_patterns = [p.strip() for p in raw_patterns if p and p.strip()]

        try:
            repo = git.Repo(directory)
        except git.InvalidGitRepositoryError as _:
            raise CriticalError("directory '{}' does not contain a valid Git repository!".format(directory))
        try:
            raw_untracked_files = repo.untracked_files
            raw_changed_files = [item.a_path for item in repo.index.diff(None)]
            raw_changed_files = [
                filename for filename in raw_changed_files if filename not in raw_untracked_files
            ]
        except git.InvalidGitRepositoryError as _:
            raise CriticalError(_)
        except TypeError as _:
            raise CriticalError(_)

        ignored_untracked, untracked_files = _partition_files(raw_untracked_files, self.ignore_patterns)
        ignored_changed, changed_files = _partition_files(raw_changed_files, self.ignore_patterns)

        num_untracked_files = len(untracked_files)
        num_changed_files = len(changed_files)
        num_ignored_untracked = len(ignored_untracked)
        num_ignored_changed = len(ignored_changed)
        num_ignored = num_ignored_untracked + num_ignored_changed

        self.msg = '{} changed file{}'.format(num_changed_files, plural(num_changed_files))
        self.msg += ', {} untracked file{}'.format(num_untracked_files, plural(num_untracked_files))
        if num_ignored:
            self.msg += ', {} ignored file{}'.format(num_ignored, plural(num_ignored))
        self.msg += " in Git checkout at directory '{}'".format(directory)

        uncommitted_staged_changes = 0
        if changed_files or untracked_files:
            self.critical()
            if self.verbose:
                if changed_files:
                    self.msg += ' (changed files: {})'.format(', '.join(changed_files))
                if untracked_files:
                    self.msg += ' (untracked files: {})'.format(', '.join(untracked_files))
                if ignored_untracked or ignored_changed:
                    self.msg += ' (ignored files: {})'.format(
                        ', '.join(ignored_changed + ignored_untracked))
        elif repo.is_dirty():
            self.msg += ', uncommitted staged changes detected!'
            self.critical()
            uncommitted_staged_changes = 1
        elif self.verbose and num_ignored:
            self.msg += ' (ignored files: {})'.format(
                ', '.join(ignored_changed + ignored_untracked))

        self.msg += ' | changed_files={};0;0 untracked_files={};0;0'.format(num_changed_files, num_untracked_files)
        self.msg += ' ignored_files={} uncommitted_staged_changes={};0;0'.format(
            num_ignored, uncommitted_staged_changes)


if __name__ == '__main__':
    CheckGitUncommittedChanges().main()

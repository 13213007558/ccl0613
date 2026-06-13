# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_runpipe
~~~~~~~~~~~~~~~~~~

CLI regression tests for the ``runpipe`` command.

These tests invoke ``bin/runpipe`` as a subprocess so they exercise the real
command-line entry point end to end. They lock in that a local ``workflow``
file is found whether or not the ``.py`` extension is supplied (e.g. both
``runpipe flow`` and ``runpipe flow.py``), while the ``examples`` fallback,
stdin ``pipeid``, ``--test`` and ``--async`` keep working.
"""
import os
import subprocess
import sys

from os import path as p

import pytest

try:
    from riko.bado import _isasync
except ImportError:
    _isasync = False

REPO = p.abspath(p.dirname(p.dirname(__file__)))
RUNPIPE = p.join(REPO, "bin", "runpipe")

# `examples/demo.py` reads bundled (offline) data, so its output is stable.
DEMO_TEXT = "Deadline to clear up health law eligibility near 682"

# The ``flow.py`` workflow documented in the README. It only uses the offline
# ``itembuilder`` source, so its output is deterministic with or without
# ``--test``.
FLOW_OUT = "https://google.co.uk"
FLOW_SRC = """\
from __future__ import print_function
from riko.collections import SyncPipe

conf1 = {'attrs': [{'value': 'https://google.com', 'key': 'content'}]}
conf2 = {'rule': [{'find': 'com', 'replace': 'co.uk'}]}


def pipe(test=False):
    kwargs = {'conf': conf1, 'test': test}
    flow = SyncPipe('itembuilder', **kwargs).strreplace(conf=conf2)
    stream = flow.output

    for i in stream:
        print(i)
"""


def run_cli(args, cwd, stdin=None):
    """Run ``bin/runpipe`` with *args* from *cwd*.

    ``REPO`` is placed on ``PYTHONPATH`` so both ``import riko`` and the
    ``examples`` package resolve regardless of the working directory.
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([REPO, env.get("PYTHONPATH", "")])
    cmd = [sys.executable, RUNPIPE] + list(args)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        input=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )


@pytest.fixture
def flow_dir(tmp_path):
    """A working directory containing a local ``flow.py`` workflow."""
    (tmp_path / "flow.py").write_text(FLOW_SRC)
    return tmp_path


def test_local_flow_without_extension(flow_dir):
    """``runpipe flow`` loads the local ``flow.py`` (the reported bug)."""
    result = run_cli(["flow"], cwd=flow_dir)
    assert result.returncode == 0, result.stderr
    assert FLOW_OUT in result.stdout


def test_local_flow_with_extension(flow_dir):
    """``runpipe flow.py`` keeps loading the local ``flow.py``."""
    result = run_cli(["flow.py"], cwd=flow_dir)
    assert result.returncode == 0, result.stderr
    assert FLOW_OUT in result.stdout


def test_examples_fallback(tmp_path):
    """A pipeid with no local file falls back to the ``examples`` package."""
    # tmp_path has no demo.py, so this can only resolve via examples.demo.
    result = run_cli(["demo"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert DEMO_TEXT in result.stdout


def test_stdin_pipeid(tmp_path):
    """The pipeid may be read from stdin (trailing newline tolerated)."""
    result = run_cli([], cwd=tmp_path, stdin="demo\n")
    assert result.returncode == 0, result.stderr
    assert DEMO_TEXT in result.stdout


def test_stdin_local_flow(flow_dir):
    """A local workflow also resolves when its name comes from stdin."""
    result = run_cli([], cwd=flow_dir, stdin="flow\n")
    assert result.returncode == 0, result.stderr
    assert FLOW_OUT in result.stdout


def test_test_flag(flow_dir):
    """``--test`` runs the local workflow in test mode."""
    result = run_cli(["flow", "--test"], cwd=flow_dir)
    assert result.returncode == 0, result.stderr
    assert FLOW_OUT in result.stdout


def test_missing_pipe_errors(tmp_path):
    """An unknown pipeid fails with a helpful message and non-zero status."""
    result = run_cli(["does_not_exist"], cwd=tmp_path)
    assert result.returncode != 0
    assert "not found" in (result.stdout + result.stderr)


@pytest.mark.skipif(not _isasync, reason="async backend not installed")
def test_async_flag():
    """``--async`` runs the async pipe of an examples workflow."""
    result = run_cli(["demo", "-a"], cwd=REPO)
    assert result.returncode == 0, result.stderr
    assert DEMO_TEXT in result.stdout

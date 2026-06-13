#!/usr/bin/env python
# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab

"""
tests.test_cli
~~~~~~~~~~~~~~

Provides pytest-based CLI regression tests for ``bin/runpipe``.

Covers:
- Loading a local workflow by name (``runpipe flow``)
- Loading a local workflow by filename (``runpipe flow.py``)
- Falling back to the ``examples`` package (``runpipe simple2``)
- Reading the pipeid from stdin (``echo flow | runpipe``)
- The ``--test`` flag with local and example workflows
- Error handling for a nonexistent pipeid
"""

import os
import subprocess
import sys

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
RUNPIPE = os.path.join(REPO_ROOT, "bin", "runpipe")

EXPECTED_FLOW_OUTPUT = (
    "{'author': 'ABC', 'link': 'www.google.com', 'title': 'google'}\n"
)
EXPECTED_DEMO_OUTPUT = (
    "Deadline to clear up health law eligibility near 682\n"
)


def _run(*extra_args, stdin_text=None):
    """Run ``bin/runpipe`` with *extra_args* and return the CompletedProcess."""
    cmd = [sys.executable, RUNPIPE] + list(extra_args)
    return subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        input=stdin_text,
        timeout=30,
    )


# -- Local workflow loading --------------------------------------------------


class TestLocalWorkflow:
    """Regression tests for loading a local ``flow.py`` file."""

    def test_runpipe_flow(self):
        """``runpipe flow`` should load ./flow.py from cwd."""
        result = _run("flow")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout

    def test_runpipe_flow_dot_py(self):
        """``runpipe flow.py`` should load ./flow.py from cwd."""
        result = _run("flow.py")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout

    def test_runpipe_flow_test_mode(self):
        """``runpipe flow --test`` should pass test=True to pipe()."""
        result = _run("flow", "--test")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout

    def test_runpipe_flow_test_short_flag(self):
        """``runpipe flow -t`` should pass test=True to pipe()."""
        result = _run("flow", "-t")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout


# -- Examples fallback -------------------------------------------------------


class TestExamplesFallback:
    """Ensure the ``examples`` package fallback still works."""

    def test_runpipe_example_simple2(self):
        """``runpipe simple2`` should load examples/simple2.py."""
        result = _run("simple2")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout

    def test_runpipe_example_demo(self):
        """``runpipe demo`` should load examples/demo.py."""
        result = _run("demo")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_DEMO_OUTPUT in result.stdout

    def test_runpipe_example_test_mode(self):
        """``runpipe simple2 --test`` should work with examples too."""
        result = _run("simple2", "--test")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout


# -- Stdin pipeid ------------------------------------------------------------


class TestStdinPipeid:
    """Ensure reading the pipeid from stdin still works."""

    def test_stdin_local_flow(self):
        """``echo flow | runpipe`` should load ./flow.py."""
        result = _run(stdin_text="flow\n")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout

    def test_stdin_example(self):
        """``echo simple2 | runpipe`` should load examples/simple2.py."""
        result = _run(stdin_text="simple2\n")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout

    def test_stdin_with_whitespace(self):
        """Stdin pipeid with trailing whitespace should be stripped."""
        result = _run(stdin_text="  flow  \n")
        assert result.returncode == 0, result.stderr
        assert EXPECTED_FLOW_OUTPUT in result.stdout


# -- Error handling ----------------------------------------------------------


class TestErrorHandling:
    """Ensure proper error messages for nonexistent pipes."""

    def test_nonexistent_pipe(self):
        """``runpipe nonexistent`` should exit with error."""
        result = _run("nonexistent")
        assert result.returncode != 0

    def test_nonexistent_pipe_message(self):
        """Error message should mention the pipe was not found."""
        result = _run("nonexistent_xyz")
        assert "not found" in result.stdout or "not found" in result.stderr

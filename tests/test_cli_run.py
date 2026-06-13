"""Tests for the ``mara_pipelines run`` command line argument parsing.

These tests focus on how ``--path`` and ``--nodes`` are parsed into a pipeline
and a set of nodes to run, and on the fact that the ``--with_upstreams`` flag is
forwarded correctly. ``cli.run_pipeline`` is mocked so that no pipeline is
actually executed; we only assert on how it would be called.
"""

import pathlib

import pytest
from unittest.mock import patch, MagicMock

from click.testing import CliRunner

import mara_pipelines
import mara_pipelines.config as config
from mara_pipelines import cli, pipelines

# Guard against the editable install shadowing the repo under test: make sure the
# imported package actually comes from this checkout, otherwise these tests would
# silently validate a different copy of the code.
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
assert str(pathlib.Path(mara_pipelines.__file__).resolve()).startswith(str(_REPO_ROOT)), (
    f"mara_pipelines was imported from {mara_pipelines.__file__!r}, not from the "
    f"repository under test ({_REPO_ROOT}). Run pytest with this repo on PYTHONPATH."
)


def _build_pipeline() -> pipelines.Pipeline:
    """A small deterministic pipeline used as the patched root pipeline.

    Structure::

        root
        ├── first
        ├── second   (upstream: first)
        ├── third    (upstream: second)
        └── sub
            ├── alpha
            └── beta (upstream: alpha)
    """
    root = pipelines.Pipeline(id='root', description='root pipeline')
    root.add(pipelines.Task(id='first', description='first task'))
    root.add(pipelines.Task(id='second', description='second task'), ['first'])
    root.add(pipelines.Task(id='third', description='third task'), ['second'])

    sub = pipelines.Pipeline(id='sub', description='sub pipeline')
    sub.add(pipelines.Task(id='alpha', description='alpha task'))
    sub.add(pipelines.Task(id='beta', description='beta task'), ['alpha'])
    root.add(sub, ['third'])
    return root


def _invoke(args, root: pipelines.Pipeline = None):
    """Invoke the ``run`` command with ``cli.run_pipeline`` mocked.

    When ``root`` is given, ``config.root_pipeline`` is patched to return it.
    Returns a ``(result, run_pipeline_mock)`` tuple.
    """
    run_pipeline_mock = MagicMock(return_value=True)
    patches = [patch.object(cli, 'run_pipeline', run_pipeline_mock)]
    if root is not None:
        patches.append(patch.object(config, 'root_pipeline', return_value=root))

    for p in patches:
        p.start()
    try:
        result = CliRunner().invoke(cli.run, args)
    finally:
        for p in patches:
            p.stop()
    return result, run_pipeline_mock


def _called_pipeline(mock):
    return mock.call_args.args[0]


def _selected_ids(mock):
    """The set of node ids that the run command selected."""
    return {node.id for node in mock.call_args.args[1]}


def _with_upstreams(mock):
    return mock.call_args.args[2]


# --- whole-pipeline / root resolution -----------------------------------------

def test_run_without_nodes_runs_whole_pipeline():
    result, mock = _invoke([], root=_build_pipeline())

    assert result.exit_code == 0, result.output
    mock.assert_called_once()
    assert _called_pipeline(mock).id == 'root'
    # an empty selection means "run all nodes of the pipeline"
    assert _selected_ids(mock) == set()
    assert _with_upstreams(mock) is False


@pytest.mark.parametrize('path_arg', ['', '  ', ' , ', ',', ',,'])
def test_run_empty_or_blank_path_resolves_to_root(path_arg):
    result, mock = _invoke(['--path', path_arg], root=_build_pipeline())

    assert result.exit_code == 0, result.output
    assert _called_pipeline(mock).id == 'root'
    assert _selected_ids(mock) == set()


# --- node selection robustness ------------------------------------------------

@pytest.mark.parametrize('nodes_arg', [
    'first,second',          # plain
    'first, second',         # space after comma
    ' first , second ',      # surrounding spaces
    'first,,second',         # duplicate comma
    ',first,second',         # leading comma
    'first,second,',         # trailing comma
    ' first , , second ,',   # everything at once
])
def test_run_node_selection_is_robust_to_messy_input(nodes_arg):
    result, mock = _invoke(['--nodes', nodes_arg], root=_build_pipeline())

    assert result.exit_code == 0, result.output
    assert _called_pipeline(mock).id == 'root'
    assert _selected_ids(mock) == {'first', 'second'}
    assert _with_upstreams(mock) is False


def test_run_single_node_selection():
    result, mock = _invoke(['--nodes', 'second'], root=_build_pipeline())

    assert result.exit_code == 0, result.output
    assert _selected_ids(mock) == {'second'}


# --- with_upstreams passthrough -----------------------------------------------

@pytest.mark.parametrize('args, expected', [
    (['--nodes', 'second'], False),
    (['--nodes', 'second', '--with_upstreams'], True),
    (['--nodes', ' first , second ', '--with_upstreams'], True),
])
def test_run_forwards_with_upstreams_flag(args, expected):
    result, mock = _invoke(args, root=_build_pipeline())

    assert result.exit_code == 0, result.output
    assert _with_upstreams(mock) is expected


# --- sub-pipeline path resolution ---------------------------------------------

@pytest.mark.parametrize('path_arg', ['sub', 'sub,', ' sub ', ',sub,'])
def test_run_resolves_sub_pipeline_path(path_arg):
    result, mock = _invoke(['--path', path_arg], root=_build_pipeline())

    assert result.exit_code == 0, result.output
    assert _called_pipeline(mock).id == 'sub'
    assert _selected_ids(mock) == set()


def test_run_selects_nodes_within_sub_pipeline():
    result, mock = _invoke(['--path', 'sub', '--nodes', 'alpha, beta'],
                           root=_build_pipeline())

    assert result.exit_code == 0, result.output
    assert _called_pipeline(mock).id == 'sub'
    assert _selected_ids(mock) == {'alpha', 'beta'}


# --- error handling / reliable messages ---------------------------------------

def test_run_unknown_node_fails_with_clean_id():
    result, mock = _invoke(['--nodes', 'first, nope'], root=_build_pipeline())

    assert result.exit_code != 0
    mock.assert_not_called()
    # the reported id is the cleaned token, not the raw " nope" with whitespace
    assert 'Node "nope" not found' in result.output
    assert 'Node " nope"' not in result.output


def test_run_unknown_path_fails_without_running():
    result, mock = _invoke(['--path', 'does_not_exist'], root=_build_pipeline())

    assert result.exit_code != 0
    mock.assert_not_called()
    assert 'does_not_exist' in result.output


# --- against the real default (demo) pipeline ---------------------------------

def test_run_against_real_demo_pipeline_sub_selection():
    """Exercise the real ``config.root_pipeline`` / ``find_node`` path."""
    result, mock = _invoke(
        ['--path', 'sub_pipeline', '--nodes', 'ping_google, ping_amazon'])

    assert result.exit_code == 0, result.output
    assert _called_pipeline(mock).id == 'sub_pipeline'
    assert _selected_ids(mock) == {'ping_google', 'ping_amazon'}
    assert _with_upstreams(mock) is False

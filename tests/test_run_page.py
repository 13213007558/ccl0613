"""Regression tests for run_page.py – ids parsing and error handling.

Covers:
  - _parse_node_ids helper: None, empty, trailing slashes, valid ids
  - run_page  (HTML entry point): 200 / 404 for various ids shapes
  - do_run    (SSE entry point):   same semantics – must match run_page
"""

import pytest
from unittest.mock import patch as mock_patch

from mara_app.monkey_patch import patch

import mara_db.config
patch(mara_db.config.databases)(lambda: {})

import mara_pipelines.config
from mara_pipelines.pipelines import Pipeline, Task
from mara_pipelines.commands.python import RunFunction


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_test_pipeline() -> Pipeline:
    """A minimal pipeline for testing, with two known task ids."""
    pipeline = Pipeline(id='test_pipeline', description='Test pipeline')
    pipeline.add(Task(id='task_a', description='Task A',
                       commands=[RunFunction(function=lambda: True)]))
    pipeline.add(Task(id='task_b', description='Task B',
                       commands=[RunFunction(function=lambda: True)]))
    return pipeline


@pytest.fixture(scope='module')
def app():
    """Create a MaraApp instance with a patched root_pipeline and disabled DB."""
    import mara_pipelines  # noqa: F811 – ensure blueprint is discoverable
    pipeline = _make_test_pipeline()
    patch(mara_pipelines.config.root_pipeline)(lambda: pipeline)

    from mara_app.app import MaraApp
    application = MaraApp()
    application.config['TESTING'] = True
    return application


@pytest.fixture(scope='module')
def client(app):
    return app.test_client()


# ---------------------------------------------------------------------------
# Unit tests for _parse_node_ids
# ---------------------------------------------------------------------------

class TestParseNodeIds:
    def test_none(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids(None) == []

    def test_empty_string(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('') == []

    def test_single_slash(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('/') == []

    def test_double_slash(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('//') == []

    def test_trailing_slash(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('task_a/') == ['task_a']

    def test_leading_slash(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('/task_a') == ['task_a']

    def test_single_id(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('task_a') == ['task_a']

    def test_multiple_ids(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('task_a/task_b') == ['task_a', 'task_b']

    def test_ids_with_empty_segments(self):
        from mara_pipelines.ui.run_page import _parse_node_ids
        assert _parse_node_ids('task_a//task_b') == ['task_a', 'task_b']


# ---------------------------------------------------------------------------
# Integration tests: run_page (HTML entry point)
# ---------------------------------------------------------------------------

class TestRunPage:
    """GET /pipelines/run-* endpoints."""

    def test_no_ids(self, client):
        """/run- with no ids → 200"""
        resp = client.get('/pipelines/run-')
        assert resp.status_code == 200

    def test_empty_ids_trailing_slash(self, client):
        """/run-/ (trailing slash, ids='') → 200, NOT 404/500.

        This is the main regression: previously ids='' produced [''] after split,
        causing a spurious 404 for node ''.
        Flask may redirect the trailing-slash URL; after redirect it must land on 200.
        """
        resp = client.get('/pipelines/run-/', follow_redirects=True)
        assert resp.status_code == 200

    def test_valid_single_id(self, client):
        """/run-/task_a → 200"""
        resp = client.get('/pipelines/run-/task_a')
        assert resp.status_code == 200

    def test_valid_multiple_ids(self, client):
        """/run-/task_a/task_b → 200"""
        resp = client.get('/pipelines/run-/task_a/task_b')
        assert resp.status_code == 200

    def test_nonexistent_id(self, client):
        """/run-/no_such_node → 404"""
        resp = client.get('/pipelines/run-/no_such_node')
        assert resp.status_code == 404

    def test_mixed_valid_and_invalid_id(self, client):
        """/run-/task_a/no_such → 404 (first bad id triggers abort)"""
        resp = client.get('/pipelines/run-/task_a/no_such')
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Integration tests: do_run (SSE execution entry point)
# ---------------------------------------------------------------------------

class TestDoRun:
    """GET /pipelines/do-run-* endpoints – must behave identically to run_page."""

    def test_no_ids(self, client):
        """/do-run with no ids → 200 (SSE stream starts)."""
        with mock_patch('mara_pipelines.execution.run_pipeline', return_value=iter([])):
            resp = client.get('/pipelines/do-run')
            assert resp.status_code == 200

    def test_empty_ids_trailing_slash(self, client):
        """/do-run/ → 200, NOT 500.

        This is the key regression for do_run: previously pipeline.nodes['']
        raised KeyError → 500.
        Flask may redirect the trailing-slash URL; after redirect it must land on 200.
        """
        with mock_patch('mara_pipelines.execution.run_pipeline', return_value=iter([])):
            resp = client.get('/pipelines/do-run/', follow_redirects=True)
            assert resp.status_code == 200

    def test_valid_single_id(self, client):
        """/do-run/task_a → 200"""
        with mock_patch('mara_pipelines.execution.run_pipeline', return_value=iter([])):
            resp = client.get('/pipelines/do-run/task_a')
            assert resp.status_code == 200

    def test_valid_multiple_ids(self, client):
        """/do-run/task_a/task_b → 200"""
        with mock_patch('mara_pipelines.execution.run_pipeline', return_value=iter([])):
            resp = client.get('/pipelines/do-run/task_a/task_b')
            assert resp.status_code == 200

    def test_nonexistent_id_returns_404(self, client):
        """/do-run/no_such_node → 404, NOT 500.

        Previously do_run used pipeline.nodes[id] (KeyError → 500).
        Now it must match run_page's 404 behaviour.
        """
        resp = client.get('/pipelines/do-run/no_such_node')
        assert resp.status_code == 404

    def test_mixed_valid_and_invalid_id(self, client):
        """/do-run/task_a/no_such → 404"""
        resp = client.get('/pipelines/do-run/task_a/no_such')
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Consistency tests: run_page and do_run must agree
# ---------------------------------------------------------------------------

class TestConsistency:
    """Ensure both entry points return the same status for the same input."""

    @pytest.mark.parametrize('url_suffix,expected_status', [
        ('',                200),
        ('/task_a',         200),
        ('/task_a/task_b',  200),
        ('/no_such_node',   404),
    ])
    def test_run_page_and_do_run_agree(self, client, url_suffix, expected_status):
        with mock_patch('mara_pipelines.execution.run_pipeline', return_value=iter([])):
            run_resp = client.get(f'/pipelines/run-{url_suffix}')
            do_resp = client.get(f'/pipelines/do-run{url_suffix}')
            assert run_resp.status_code == expected_status, \
                f'run_page returned {run_resp.status_code} for {url_suffix!r}'
            assert do_resp.status_code == expected_status, \
                f'do_run returned {do_resp.status_code} for {url_suffix!r}'

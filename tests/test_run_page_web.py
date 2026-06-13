"""Flask-level regression tests for the "run pipeline" web UI entry points.

These tests drive both the page entry (``/run-``) and the SSE execution entry
(``/do-run``) through a Flask test client and make sure they parse the ``ids`` url
segment and handle errors in exactly the same way.

Regression: visiting a run url whose ``ids`` segment contained empty parts (e.g. from
a stray separator ``a//b``, a trailing slash, or percent-encoded ``%2F``) used to make
the page abort with 404 while the SSE endpoint raised ``KeyError`` -> HTTP 500, and a
non-existent node id behaved the same way (404 on the page, 500 on the stream).
"""

import os
import sys

import flask
import pytest

# Make sure the copy of ``mara_pipelines`` from this repository is imported (and not a
# globally installed one), so the tests exercise the code under development.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import mara_pipelines  # noqa: E402
import mara_pipelines.ui  # noqa: E402  -- importing the package registers the routes
from mara_pipelines import execution  # noqa: E402
from mara_pipelines.ui import views  # noqa: E402
from mara_page import response  # noqa: E402

assert os.path.abspath(mara_pipelines.__file__).startswith(REPO_ROOT + os.sep), \
    f'tests must import mara_pipelines from {REPO_ROOT}, got {mara_pipelines.__file__}'


# Node ids that exist in the default demo pipeline (mara_pipelines.config.root_pipeline).
EXISTING = 'ping_localhost'
EXISTING_2 = 'sleep'
MISSING = 'does-not-exist'


@pytest.fixture
def run_calls(monkeypatch):
    """Replaces ``execution.run_pipeline`` with a spy that records the selected nodes
    and yields no events, so hitting the SSE endpoint never starts a real pipeline."""
    calls = []

    def fake_run_pipeline(pipeline, nodes=None, with_upstreams=False, *args, **kwargs):
        calls.append({
            'pipeline_id': pipeline.id,
            'node_ids': sorted(node.id for node in (nodes or [])),
            'with_upstreams': with_upstreams,
        })
        return iter(())

    monkeypatch.setattr(execution, 'run_pipeline', fake_run_pipeline)
    return calls


@pytest.fixture
def client():
    app = flask.Flask(__name__)
    app.register_blueprint(views.blueprint)

    @app.after_request
    def _render_mara_response(r):
        # ``mara_page.response.Response`` is a flask.Response whose body is a list of
        # html elements; render it to a string so the test client can read the body.
        # (The real app does this via mara_app's page-layout ``after_request``.)
        if isinstance(r, response.Response):
            r.set_data(''.join(str(element) for element in r.response))
        return r

    return app.test_client()


def _page_url(ids):
    return '/pipelines/run-' if ids is None else f'/pipelines/run-/{ids}'


def _stream_url(ids):
    return '/pipelines/do-run' if ids is None else f'/pipelines/do-run/{ids}'


# (ids segment, expected http status) -- covers normal selections as well as the
# empty-segment / missing-id cases that used to diverge between the two entry points.
STATUS_CASES = [
    (None, 200),                              # no selection -> run the whole pipeline
    (EXISTING, 200),                          # single node
    (f'{EXISTING}/{EXISTING_2}', 200),        # several nodes
    (f'{EXISTING}//{EXISTING_2}', 200),       # stray separator in the middle
    (f'{EXISTING}%2F%2F{EXISTING_2}', 200),   # percent-encoded double separator
    (f'{EXISTING}%2F', 200),                  # trailing separator
    (MISSING, 404),                           # unknown node id
    (f'{EXISTING}/{MISSING}', 404),           # unknown id mixed with a valid one
]


@pytest.mark.parametrize('ids, expected_status', STATUS_CASES)
def test_page_and_sse_entries_agree_on_status(client, run_calls, ids, expected_status):
    """The page entry and the SSE execution entry must return the same status code for
    the same url -- in particular both 404 for a bad id instead of one 404 and one 500."""
    page_status = client.get(_page_url(ids)).status_code
    stream_status = client.get(_stream_url(ids)).status_code

    assert page_status == stream_status, \
        f'page {page_status} != stream {stream_status} for ids={ids!r}'
    assert page_status == expected_status


# (ids segment, expected resolved node ids) for the cases that should run successfully.
NODE_CASES = [
    (None, []),
    (EXISTING, [EXISTING]),
    (f'{EXISTING}/{EXISTING_2}', sorted([EXISTING, EXISTING_2])),
    (f'{EXISTING}//{EXISTING_2}', sorted([EXISTING, EXISTING_2])),
    (f'{EXISTING}%2F%2F{EXISTING_2}', sorted([EXISTING, EXISTING_2])),
    (f'{EXISTING}%2F', [EXISTING]),
]


@pytest.mark.parametrize('ids, expected_node_ids', NODE_CASES)
def test_do_run_executes_expected_nodes(client, run_calls, ids, expected_node_ids):
    """Empty ``ids`` segments are ignored, so the SSE endpoint runs exactly the nodes
    named in the url (and the whole pipeline when nothing is selected)."""
    status = client.get(_stream_url(ids)).status_code

    assert status == 200
    assert len(run_calls) == 1
    assert run_calls[0]['node_ids'] == expected_node_ids


@pytest.mark.parametrize('ids', [MISSING, f'{EXISTING}/{MISSING}', f'{MISSING}/{EXISTING}'])
def test_missing_node_id_aborts_with_404_and_does_not_run(client, run_calls, ids):
    """A non-existent node id is a 404 on both entries, and the pipeline is never run."""
    assert client.get(_page_url(ids)).status_code == 404
    assert client.get(_stream_url(ids)).status_code == 404
    assert run_calls == []

"""Tests for output redirection, buffering and password masking in `logger`.

These tests drive `OutputRedirector` instances directly and route their output
into a `FakeQueue` (via the module-level globals that `log` consults). This avoids
depending on pytest's own stdout/stderr capture, which replaces `sys.stdout` /
`sys.stderr` between the fixture-setup and test-call phases.
"""

import sys

import pytest

import mara_pipelines.config
from mara_pipelines.logging import logger, pipeline_events

Format = pipeline_events.Output.Format

# A clearly fake value used to verify masking - never put real credentials in tests.
FAKE_SECRET = 'super-secret-fake-password'


class FakeQueue:
    """
    A minimal stand-in for `multiprocessing.Queue` that simply records everything
    that gets `put` on it, so tests can inspect the emitted events.
    """

    def __init__(self):
        self.events = []

    def put(self, item):
        self.events.append(item)


@pytest.fixture
def fake_queue():
    """
    Points the logger's globals at a `FakeQueue` (as `redirect_output` would) for the
    duration of a test and restores the global logging state afterwards.
    """
    original_stdout, original_stderr = sys.stdout, sys.stderr
    original_queue = logger._event_queue
    original_path = getattr(logger, '_node_path', None)

    queue = FakeQueue()
    logger._event_queue = queue
    logger._node_path = ['pipeline', 'task']
    try:
        yield queue
    finally:
        sys.stdout, sys.stderr = original_stdout, original_stderr
        logger._event_queue = original_queue
        logger._node_path = original_path


def _messages(queue):
    return [event.message for event in queue.events]


def test_multiline_output_is_split_into_clean_lines(fake_queue):
    """A multi-line write should become one event per line, not one fragmented blob."""
    out = logger.OutputRedirector(is_error=False)
    out.write('line 1\nline 2\nline 3\n')

    assert _messages(fake_queue) == ['line 1', 'line 2', 'line 3']
    for event in fake_queue.events:
        assert isinstance(event, pipeline_events.Output)
        assert event.format == Format.VERBATIM
        assert event.is_error is False
        assert event.node_path == ['pipeline', 'task']


def test_partial_writes_are_joined_into_a_single_line(fake_queue):
    """Output written in several `write` calls without newlines must be reassembled."""
    out = logger.OutputRedirector(is_error=False)
    out.write('Hello, ')
    out.write('world')

    # nothing has been terminated by a newline yet, so nothing should be emitted
    assert _messages(fake_queue) == []

    out.write('!\n')

    assert _messages(fake_queue) == ['Hello, world!']


def test_secret_split_across_writes_is_masked(fake_queue, monkeypatch):
    """A secret split across two writes is masked once the full line is buffered."""
    monkeypatch.setattr(mara_pipelines.config, 'password_masks', lambda: [FAKE_SECRET])

    out = logger.OutputRedirector(is_error=False)
    # write the secret in two halves across separate `write` calls
    out.write('connecting with pass=super-secret')
    out.write('-fake-password now\n')

    assert _messages(fake_queue) == ['connecting with pass=*** now']
    assert FAKE_SECRET not in _messages(fake_queue)[0]


def test_secret_on_its_own_line_is_fully_masked(fake_queue, monkeypatch):
    monkeypatch.setattr(mara_pipelines.config, 'password_masks', lambda: [FAKE_SECRET])

    out = logger.OutputRedirector(is_error=False)
    out.write('super-secret')
    out.write('-fake-password\n')

    assert _messages(fake_queue) == ['***']


def test_redirector_flush_emits_trailing_partial_line(fake_queue):
    """Output without a trailing newline must be emitted on flush, not dropped."""
    out = logger.OutputRedirector(is_error=False)
    out.write('no newline at the end')
    assert _messages(fake_queue) == []

    out.flush()
    assert _messages(fake_queue) == ['no newline at the end']

    # flushing again must not re-emit the already flushed content
    out.flush()
    assert _messages(fake_queue) == ['no newline at the end']


def test_flush_output_flushes_redirected_streams(fake_queue):
    """`flush_output` emits whatever the redirected streams have buffered."""
    out = logger.OutputRedirector(is_error=False)
    err = logger.OutputRedirector(is_error=True)
    sys.stdout, sys.stderr = out, err  # flush_output inspects sys.stdout / sys.stderr

    out.write('half a stdout line')
    err.write('half a stderr line')
    assert _messages(fake_queue) == []

    logger.flush_output()

    assert sorted(_messages(fake_queue)) == ['half a stderr line', 'half a stdout line']


def test_redirect_output_flushes_previous_buffer(fake_queue):
    """Switching the target node path must not drop a half-written line."""
    out = logger.OutputRedirector(is_error=False)
    sys.stdout = out
    out.write('partial from first node')

    # re-redirect to a different node path (as the executor does around parallel tasks)
    logger.redirect_output(fake_queue, ['pipeline', 'other'])

    assert _messages(fake_queue) == ['partial from first node']
    # the buffered line is attributed to the node that produced it, not the new one
    assert fake_queue.events[0].node_path == ['pipeline', 'task']

    # fresh redirectors are installed and the global state is updated
    assert isinstance(sys.stdout, logger.OutputRedirector)
    assert isinstance(sys.stderr, logger.OutputRedirector)
    assert logger._event_queue is fake_queue
    assert logger._node_path == ['pipeline', 'other']


def test_stderr_writes_are_marked_as_errors(fake_queue):
    err = logger.OutputRedirector(is_error=True)
    err.write('something went wrong\n')

    assert len(fake_queue.events) == 1
    event = fake_queue.events[0]
    assert event.message == 'something went wrong'
    assert event.is_error is True


def test_empty_writes_are_ignored(fake_queue):
    out = logger.OutputRedirector(is_error=False)
    out.write('')
    out.flush()
    assert _messages(fake_queue) == []

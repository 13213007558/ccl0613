"""Tests for the output-redirection buffering and masking logic in logger.py"""

import sys
from unittest import mock

import pytest

from mara_app.monkey_patch import patch

import mara_db.config
patch(mara_db.config.databases)(lambda: {})


# ---------------------------------------------------------------------------
# Fake queue – a plain list that mimics the subset of multiprocessing.Queue
# we actually use (``put`` only).  No real IPC, no real secrets.
# ---------------------------------------------------------------------------

class FakeQueue:
    """Minimal stand-in for ``multiprocessing.Queue`` that records events."""

    def __init__(self):
        self.events = []

    def put(self, event):
        self.events.append(event)

    def get_messages(self):
        """Return the message strings from all queued Output events."""
        return [e.message for e in self.events]

    def clear(self):
        self.events.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _redirect(fake_queue, node_path=None):
    """Call ``redirect_output`` with a fake queue and return (stdout, stderr) redirectors."""
    from mara_pipelines.logging import logger
    logger.redirect_output(fake_queue, node_path or ['test'])
    return sys.stdout, sys.stderr


# ---------------------------------------------------------------------------
# Line-buffering tests
# ---------------------------------------------------------------------------

class TestLineBuffering:
    """Verify that OutputRedirector assembles complete lines before logging."""

    def setup_method(self):
        self.fake_queue = FakeQueue()

    def test_single_complete_line(self):
        """A write ending with '\\n' produces exactly one event."""
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('hello world\n')
        msgs = self.fake_queue.get_messages()
        assert msgs == ['hello world']

    def test_text_then_newline_separate_writes(self):
        """print() often calls write() twice: once for text, once for '\\n'."""
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('hello')
        assert self.fake_queue.get_messages() == []  # not emitted yet
        stdout.write(' world\n')
        assert self.fake_queue.get_messages() == ['hello world']

    def test_multi_line_single_write(self):
        """A write containing embedded newlines produces multiple events."""
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('line1\nline2\nline3\n')
        assert self.fake_queue.get_messages() == ['line1', 'line2', 'line3']

    def test_partial_line_stays_in_buffer(self):
        """Text without a trailing newline stays buffered until more arrives."""
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('partial')
        assert self.fake_queue.get_messages() == []
        stdout.write(' continued\n')
        assert self.fake_queue.get_messages() == ['partial continued']

    def test_empty_write_is_ignored(self):
        """An empty string should not create events or disturb the buffer."""
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('')
        stdout.write('hello\n')
        assert self.fake_queue.get_messages() == ['hello']

    def test_multiple_blank_lines(self):
        """Consecutive newlines produce one event per blank line."""
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('a\n\nb\n')
        # 'a', '' (blank), 'b'
        msgs = self.fake_queue.get_messages()
        assert 'a' in msgs
        assert 'b' in msgs

    def test_write_returns_length(self):
        """write() should return the number of characters accepted."""
        stdout, _ = _redirect(self.fake_queue)
        assert stdout.write('abc\n') == 4
        assert stdout.write('xy') == 2


class TestFlush:
    """flush() must emit any buffered partial line."""

    def setup_method(self):
        self.fake_queue = FakeQueue()

    def test_flush_emits_partial_line(self):
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('no newline here')
        assert self.fake_queue.get_messages() == []
        stdout.flush()
        assert self.fake_queue.get_messages() == ['no newline here']

    def test_flush_empty_buffer_is_noop(self):
        stdout, _ = _redirect(self.fake_queue)
        stdout.flush()
        assert self.fake_queue.get_messages() == []

    def test_flush_clears_buffer(self):
        stdout, _ = _redirect(self.fake_queue)
        stdout.write('abc')
        stdout.flush()
        stdout.flush()  # second flush should not duplicate
        assert self.fake_queue.get_messages() == ['abc']


# ---------------------------------------------------------------------------
# Masking tests – no real secrets, only synthetic test tokens
# ---------------------------------------------------------------------------

class TestMasking:
    """Sensitive strings listed in ``password_masks()`` must be replaced."""

    def setup_method(self):
        self.fake_queue = FakeQueue()

    def test_mask_in_single_write(self):
        """A secret fully contained in one write is masked."""
        with mock.patch('mara_pipelines.config.password_masks',
                        return_value=['s3cret_t0ken']):
            stdout, _ = _redirect(self.fake_queue)
            stdout.write('Connecting with s3cret_t0ken to db\n')
        msgs = self.fake_queue.get_messages()
        assert msgs == ['Connecting with *** to db']
        assert 's3cret_t0ken' not in msgs[0]

    def test_mask_assembled_from_fragments(self):
        """A secret split across two write() calls is still masked.

        This is the key regression test: before buffering, the two fragments
        were masked independently and the secret leaked through.
        """
        with mock.patch('mara_pipelines.config.password_masks',
                        return_value=['s3cret_t0ken']):
            stdout, _ = _redirect(self.fake_queue)
            # The secret "s3cret_t0ken" is split: first write ends mid-secret
            stdout.write('password=s3cret')
            stdout.write('_t0ken\n')
        msgs = self.fake_queue.get_messages()
        assert msgs == ['password=***']
        assert 's3cret' not in msgs[0]
        assert '_t0ken' not in msgs[0]

    def test_mask_in_flushed_partial_line(self):
        """A secret in a partial line emitted by flush() is masked."""
        with mock.patch('mara_pipelines.config.password_masks',
                        return_value=['h1dd3n']):
            stdout, _ = _redirect(self.fake_queue)
            stdout.write('token=h1dd3n')
            stdout.flush()
        msgs = self.fake_queue.get_messages()
        assert msgs == ['token=***']
        assert 'h1dd3n' not in msgs[0]

    def test_multiple_masks(self):
        """More than one secret in the same line are all masked."""
        with mock.patch('mara_pipelines.config.password_masks',
                        return_value=['pw_alpha', 'pw_beta']):
            stdout, _ = _redirect(self.fake_queue)
            stdout.write('a=pw_alpha b=pw_beta\n')
        msgs = self.fake_queue.get_messages()
        assert msgs == ['a=*** b=***']

    def test_no_masks_configured(self):
        """When password_masks() returns an empty list, output passes through."""
        with mock.patch('mara_pipelines.config.password_masks', return_value=[]):
            stdout, _ = _redirect(self.fake_queue)
            stdout.write('nothing to hide\n')
        assert self.fake_queue.get_messages() == ['nothing to hide']


# ---------------------------------------------------------------------------
# Stderr vs stdout separation
# ---------------------------------------------------------------------------

class TestStderrSeparation:
    """stdout and stderr must produce events with the correct is_error flag."""

    def setup_method(self):
        self.fake_queue = FakeQueue()

    def test_stdout_is_not_error(self):
        _, _ = _redirect(self.fake_queue)
        sys.stdout.write('info\n')
        assert self.fake_queue.events[0].is_error is False

    def test_stderr_is_error(self):
        _, _ = _redirect(self.fake_queue)
        sys.stderr.write('warn\n')
        assert self.fake_queue.events[0].is_error is True

    def test_stdout_and_stderr_have_independent_buffers(self):
        """Partial writes on stdout must not mix with stderr."""
        _redirect(self.fake_queue)
        sys.stdout.write('out-')
        sys.stderr.write('err-')
        sys.stdout.write('put\n')
        sys.stderr.write('or\n')
        msgs = self.fake_queue.get_messages()
        # Both complete lines should appear, independently assembled
        assert 'out-put' in msgs
        assert 'err-or' in msgs

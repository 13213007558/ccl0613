"""Text output logging with redirection to queues"""

from datetime import datetime
import multiprocessing
import sys
from typing import List

from ..logging import pipeline_events
import mara_pipelines.config

Format = pipeline_events.Output.Format


def log(message: str, format: pipeline_events.Output.Format = Format.STANDARD,
        is_error: bool = False) -> None:
    """
    Logs text messages.

    When run inside a pipeline, this will send a log message to the parent process.
    Otherwise, messages will be printed to `sys.stdout` and `sys.stderr`.

    Any string in `mara_pipelines.config.password_masks()` will be replaced by '***'.

    Args:
        message: The message to display
        format: How to format the message
        is_error: Whether the message is considered an error message
    """
    message = message.rstrip()
    masks = mara_pipelines.config.password_masks()
    if masks:
        for mask in masks:
            message = message.replace(mask, '***')
    if message:
        if _event_queue:
            _event_queue.put(pipeline_events.Output(_node_path, message, format, is_error))
        elif is_error:
            sys.stderr.write(message + '\n')
        else:
            sys.stdout.write(message + '\n')


_event_queue: multiprocessing.Queue = None
"""When running in a forked process, this will be bound to a queue for sending events to the parent process."""

_current_node_path = None
"""When running in a forked task process, this will be bound to the path of the currently running pipeline node"""


class OutputRedirector():
    """
    A file-like object that replaces `sys.stdout` / `sys.stderr` while a pipeline
    node is running and forwards everything written to it to the `log` function.

    Writes are buffered and only emitted once a full line (terminated by a newline)
    is available. This prevents multi-line output from being fragmented into many
    separate events and - because the password masking in `log` runs on whole lines -
    ensures that secrets are still masked when they happen to be split across several
    `write` calls. Use `flush` (or `flush_output`) to emit a trailing partial line.
    """

    def __init__(self, is_error: bool) -> None:
        self.is_error = is_error
        self._buffer = ''

    def write(self, message: str) -> None:
        if not message:
            return
        self._buffer += message
        while '\n' in self._buffer:
            line, self._buffer = self._buffer.split('\n', 1)
            log(message=line, format=Format.VERBATIM, is_error=self.is_error)

    def flush(self) -> None:
        if self._buffer:
            line, self._buffer = self._buffer, ''
            log(message=line, format=Format.VERBATIM, is_error=self.is_error)


def flush_output() -> None:
    """
    Emits any output that the redirected `sys.stdout` / `sys.stderr` have buffered
    but not yet sent (i.e. a line that has not been terminated by a newline yet).

    Safe to call when output is not currently redirected.
    """
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, OutputRedirector):
            stream.flush()


def redirect_output(event_queue: multiprocessing.Queue, node_path: List[str]):
    """
    Redirects the output of the `log` function as well as `sys.stdout` and `sys.stderr` to `event_queue`
    Args:
        event_queue: The queue where to redirect messages to
        node_path: The id and parent ids of the currently running tasks
    """
    # flush whatever a previously installed redirector still holds so that switching
    # the target node path (or queue) does not drop a half-written line
    flush_output()

    global _event_queue
    _event_queue = event_queue

    global _node_path
    _node_path = node_path

    sys.stdout = OutputRedirector(is_error=False)
    sys.stderr = OutputRedirector(is_error=True)


def format_time_difference(t1: datetime, t2: datetime):
    """
    Displays the time difference from t1 to t2 in a human - readable form.
    Inspired by https://stackoverflow.com/a/11157649/243519
    """
    import dateutil.relativedelta

    difference = dateutil.relativedelta.relativedelta(t2, t1)
    return ', '.join([str(getattr(difference, attr)) + ' ' + attr for attr in
                      ['years', 'months', 'days', 'hours', 'minutes', 'seconds']
                      if getattr(difference, attr) or attr == 'seconds'])


if __name__ == "__main__":
    # normal case when not run from a pipeline execution
    log(message='hello world')  # -> stdout
    log(message='oops', is_error=True)  # -> stderr

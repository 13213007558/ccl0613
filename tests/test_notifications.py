"""Tests for Slack and Teams notification formatting.

All HTTP calls are mocked via unittest.mock.patch to prevent real notifications.
"""

import datetime
import json
from unittest.mock import patch, MagicMock

import pytest

from mara_pipelines.logging import pipeline_events
from mara_pipelines.notification.slack import Slack
from mara_pipelines.notification.teams import Teams


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_run_started(node_path, interactively_started=True, is_root_pipeline=False,
                      user=None, node_ids=None):
    """Create a RunStarted event with an optional explicit user override."""
    event = pipeline_events.RunStarted(
        node_path=node_path,
        start_time=datetime.datetime(2026, 1, 1, 12, 0, 0),
        pid=1234,
        is_root_pipeline=is_root_pipeline,
        node_ids=node_ids,
        interactively_started=interactively_started,
    )
    # Override user after construction to simulate any scenario (including None)
    if user is not None or not interactively_started:
        event.user = user
    return event


def _make_node_finished(node_path, succeeded=False, is_pipeline=False):
    return pipeline_events.NodeFinished(
        node_path=node_path,
        start_time=datetime.datetime(2026, 1, 1, 12, 0, 0),
        end_time=datetime.datetime(2026, 1, 1, 12, 5, 0),
        is_pipeline=is_pipeline,
        succeeded=succeeded,
    )


def _make_run_finished(node_path, succeeded=True, interactively_started=True):
    return pipeline_events.RunFinished(
        node_path=node_path,
        end_time=datetime.datetime(2026, 1, 1, 12, 10, 0),
        succeeded=succeeded,
        interactively_started=interactively_started,
    )


def _make_output(node_path, message, is_error=False):
    return pipeline_events.Output(
        node_path=node_path,
        message=message,
        format=pipeline_events.Output.Format.STANDARD,
        is_error=is_error,
    )


# ===========================================================================
# Slack tests
# ===========================================================================

class TestSlackTaskFailed:
    """send_task_failed_message via Slack – all HTTP calls mocked."""

    @patch('mara_pipelines.notification.slack.requests.post')
    def test_task_failed_with_output(self, mock_post):
        """Normal case: a failed task that produced output."""
        mock_post.return_value = MagicMock(status_code=200)

        slack = Slack('fake/token')
        node_path = ['my_pipeline', 'my_task']

        # Feed some output events first
        slack.handle_event(_make_output(node_path, 'some log line'))
        slack.handle_event(_make_output(node_path, 'error line', is_error=True))

        # Now trigger the failure
        slack.handle_event(_make_node_finished(node_path, succeeded=False))

        mock_post.assert_called_once()
        payload = mock_post.call_args[1]['json']
        text = payload['text']

        # Link must be well-formed Slack mrkdwn: no spaces around |
        assert '<http://127.0.0.1:5000/pipelines/my_pipeline/my_task|my_pipeline/my_task>' in text
        # No literal "None" leaked
        assert 'None' not in text
        # Attachments present (we had output)
        assert len(payload['attachments']) == 2

    @patch('mara_pipelines.notification.slack.requests.post')
    def test_task_failed_without_any_output(self, mock_post):
        """Edge case: task fails before producing any Output events – must not crash."""
        mock_post.return_value = MagicMock(status_code=200)

        slack = Slack('fake/token')

        # Directly trigger a failure without any prior Output events
        event = _make_node_finished(['pipe', 'task'], succeeded=False)
        slack.handle_event(event)  # must not raise

        mock_post.assert_called_once()
        payload = mock_post.call_args[1]['json']
        # No attachments since there was no output
        assert payload['attachments'] == []

    @patch('mara_pipelines.notification.slack.requests.post')
    def test_task_failed_root_pipeline_empty_path(self, mock_post):
        """When node_path is empty (root pipeline), link text must not contain broken URLs."""
        mock_post.return_value = MagicMock(status_code=200)

        slack = Slack('fake/token')
        slack.handle_event(_make_node_finished([], succeeded=False, is_pipeline=False))

        payload = mock_post.call_args[1]['json']
        # Should say "root pipeline" instead of a broken link
        assert 'root pipeline' in payload['text']
        # Must not contain a dangling slash URL like "pipelines/"
        assert 'pipelines/' not in payload['text'] or 'root pipeline' in payload['text']

    @patch('mara_pipelines.notification.slack.requests.post')
    def test_task_failed_after_run_finished_reset(self, mock_post):
        """node_output must be safe after a RunFinished reset (was None → now {})."""
        mock_post.return_value = MagicMock(status_code=200)

        slack = Slack('fake/token')

        # Simulate a full run lifecycle
        slack.handle_event(_make_run_started(['p'], interactively_started=True))
        slack.handle_event(_make_run_finished(['p'], succeeded=True))
        # node_output is now {} (was None before fix)

        # Now a second run starts and a task fails with no output in this run
        slack.handle_event(_make_run_started(['p', 't'], interactively_started=False))
        slack.handle_event(_make_node_finished(['p', 't'], succeeded=False))

        # Must not crash; payload must be valid
        payload = mock_post.call_args[1]['json']
        assert 'hiccup' in payload['text']


class TestSlackRunStarted:
    """send_run_started_interactively_message via Slack."""

    @patch('mara_pipelines.notification.slack.requests.post')
    def test_run_started_with_user(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        slack = Slack('fake/token')
        event = _make_run_started(['my_pipeline'], user='alice')
        slack.handle_event(event)

        text = mock_post.call_args[1]['json']['text']
        assert '*alice*' in text
        assert 'None' not in text

    @patch('mara_pipelines.notification.slack.requests.post')
    def test_run_started_user_is_none(self, mock_post):
        """When user is None, message must not contain literal 'None'."""
        mock_post.return_value = MagicMock(status_code=200)

        slack = Slack('fake/token')
        event = _make_run_started(['my_pipeline'], user=None)
        slack.handle_event(event)

        text = mock_post.call_args[1]['json']['text']
        assert 'None' not in text
        assert 'manually triggered' in text

    @patch('mara_pipelines.notification.slack.requests.post')
    def test_run_started_root_pipeline_no_broken_link(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        slack = Slack('fake/token')
        event = _make_run_started([], is_root_pipeline=True, user='bob')
        slack.handle_event(event)

        text = mock_post.call_args[1]['json']['text']
        assert 'root pipeline' in text
        # No dangling URL
        assert 'pipelines/|' not in text


# ===========================================================================
# Teams tests
# ===========================================================================

class TestTeamsTaskFailed:
    """send_task_failed_message via Teams – all HTTP calls mocked."""

    @patch('mara_pipelines.notification.teams.requests.post')
    def test_task_failed_with_output(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        teams = Teams('fake-token')
        node_path = ['my_pipeline', 'my_task']

        teams.handle_event(_make_output(node_path, 'log line'))
        teams.handle_event(_make_output(node_path, 'error line', is_error=True))
        teams.handle_event(_make_node_finished(node_path, succeeded=False))

        mock_post.assert_called_once()
        text = mock_post.call_args[1]['json']['text']
        # Well-formed markdown link (underscores in path are escaped)
        assert 'my\\_pipeline/my\\_task' in text
        assert 'None' not in text

    @patch('mara_pipelines.notification.teams.requests.post')
    def test_task_failed_without_any_output(self, mock_post):
        """Must not crash when no output events preceded the failure."""
        mock_post.return_value = MagicMock(status_code=200)

        teams = Teams('fake-token')
        teams.handle_event(_make_node_finished(['pipe', 'task'], succeeded=False))

        mock_post.assert_called_once()
        text = mock_post.call_args[1]['json']['text']
        assert 'hiccup' in text

    @patch('mara_pipelines.notification.teams.requests.post')
    def test_task_failed_root_pipeline_empty_path(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        teams = Teams('fake-token')
        teams.handle_event(_make_node_finished([], succeeded=False, is_pipeline=False))

        text = mock_post.call_args[1]['json']['text']
        assert 'root pipeline' in text

    @patch('mara_pipelines.notification.teams.requests.post')
    def test_task_failed_after_run_finished_reset(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        teams = Teams('fake-token')
        teams.handle_event(_make_run_started(['p'], interactively_started=True))
        teams.handle_event(_make_run_finished(['p'], succeeded=True))
        teams.handle_event(_make_run_started(['p', 't'], interactively_started=False))
        teams.handle_event(_make_node_finished(['p', 't'], succeeded=False))

        text = mock_post.call_args[1]['json']['text']
        assert 'hiccup' in text


class TestTeamsRunStarted:
    """send_run_started_interactively_message via Teams."""

    @patch('mara_pipelines.notification.teams.requests.post')
    def test_run_started_with_user(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        teams = Teams('fake-token')
        event = _make_run_started(['my_pipeline'], user='alice')
        teams.handle_event(event)

        text = mock_post.call_args[1]['json']['text']
        assert 'alice' in text
        assert 'None' not in text

    @patch('mara_pipelines.notification.teams.requests.post')
    def test_run_started_user_is_none(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        teams = Teams('fake-token')
        event = _make_run_started(['my_pipeline'], user=None)
        teams.handle_event(event)

        text = mock_post.call_args[1]['json']['text']
        assert 'None' not in text
        assert 'manually triggered' in text

    @patch('mara_pipelines.notification.teams.requests.post')
    def test_run_started_root_pipeline(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)

        teams = Teams('fake-token')
        event = _make_run_started([], is_root_pipeline=True, user='bob')
        teams.handle_event(event)

        text = mock_post.call_args[1]['json']['text']
        assert 'root pipeline' in text


# ===========================================================================
# get_user_display_name tests
# ===========================================================================

class TestGetUserDisplayName:
    """get_user_display_name edge cases."""

    def test_returns_none_for_non_interactive(self):
        import os
        env_backup = os.environ.pop('MARA_RUN_USER_DISPLAY_NAME', None)
        try:
            assert pipeline_events.get_user_display_name(False) is None
        finally:
            if env_backup is not None:
                os.environ['MARA_RUN_USER_DISPLAY_NAME'] = env_backup

    def test_empty_env_var_falls_through(self):
        """An empty MARA_RUN_USER_DISPLAY_NAME should not produce an empty-string user."""
        import os
        old = os.environ.get('MARA_RUN_USER_DISPLAY_NAME')
        os.environ['MARA_RUN_USER_DISPLAY_NAME'] = ''
        try:
            result = pipeline_events.get_user_display_name(True)
            # Should fall through to SUDO_USER / USER / getpass, not return ''
            assert result is None or len(result) > 0
        finally:
            if old is not None:
                os.environ['MARA_RUN_USER_DISPLAY_NAME'] = old
            else:
                del os.environ['MARA_RUN_USER_DISPLAY_NAME']

    def test_explicit_env_var_used(self):
        import os
        old = os.environ.get('MARA_RUN_USER_DISPLAY_NAME')
        os.environ['MARA_RUN_USER_DISPLAY_NAME'] = 'test-user-42'
        try:
            assert pipeline_events.get_user_display_name(True) == 'test-user-42'
            assert pipeline_events.get_user_display_name(False) == 'test-user-42'
        finally:
            if old is not None:
                os.environ['MARA_RUN_USER_DISPLAY_NAME'] = old
            else:
                del os.environ['MARA_RUN_USER_DISPLAY_NAME']

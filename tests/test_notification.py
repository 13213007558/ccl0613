"""
Tests for the Slack / Teams chat notifiers.

All HTTP traffic is mocked: ``requests`` is patched inside each notifier module so
that no real notification is ever sent. The tests focus on the message formatting,
the handling of the (possibly ``None``) user field and the link construction for
root pipelines, nested pipelines and failed nodes.
"""

import datetime
from unittest import mock

import pytest

from mara_pipelines import config
from mara_pipelines.logging import pipeline_events
from mara_pipelines.notification.notifier import UNKNOWN_USER
from mara_pipelines.notification.slack import Slack
from mara_pipelines.notification.teams import Teams


# --- fixtures ---------------------------------------------------------------

@pytest.fixture
def slack_requests():
    """Patch ``requests`` in the slack module and pretend every POST succeeds."""
    with mock.patch('mara_pipelines.notification.slack.requests') as requests_mock:
        requests_mock.post.return_value.status_code = 200
        yield requests_mock


@pytest.fixture
def teams_requests():
    """Patch ``requests`` in the teams module and pretend every POST succeeds."""
    with mock.patch('mara_pipelines.notification.teams.requests') as requests_mock:
        requests_mock.post.return_value.status_code = 200
        yield requests_mock


# --- helpers ----------------------------------------------------------------

def _run_started(node_path, is_root_pipeline, user, node_ids=None):
    event = pipeline_events.RunStarted(
        node_path=node_path,
        start_time=datetime.datetime.now(),
        pid=1,
        is_root_pipeline=is_root_pipeline,
        node_ids=node_ids,
        interactively_started=True)
    # the user is normally derived from the environment; pin it for the test
    event.user = user
    return event


def _run_finished(succeeded, interactively_started=True):
    return pipeline_events.RunFinished(
        node_path=[],
        end_time=datetime.datetime.now(),
        succeeded=succeeded,
        interactively_started=interactively_started)


def _node_finished(node_path, succeeded=False, is_pipeline=False):
    return pipeline_events.NodeFinished(
        node_path=node_path,
        start_time=datetime.datetime.now(),
        end_time=datetime.datetime.now(),
        is_pipeline=is_pipeline,
        succeeded=succeeded)


def _posted_text(requests_mock):
    """The ``text`` of the single message that was posted."""
    assert requests_mock.post.call_count == 1
    return requests_mock.post.call_args[1]['json']['text']


# --- Slack: interactively started runs --------------------------------------

def test_slack_run_started_root_pipeline(slack_requests):
    Slack('T/B/c').send_run_started_interactively_message(
        _run_started(node_path=[], is_root_pipeline=True, user='alice'))

    text = _posted_text(slack_requests)
    assert 'alice' in text
    assert text.endswith('root pipeline')
    assert 'http' not in text          # no link is rendered for the root pipeline
    assert 'None' not in text


def test_slack_run_started_root_pipeline_without_user(slack_requests):
    # e.g. a CI/container run where the OS user can not be resolved -> user is None
    Slack('T/B/c').send_run_started_interactively_message(
        _run_started(node_path=[], is_root_pipeline=True, user=None))

    text = _posted_text(slack_requests)
    assert UNKNOWN_USER in text
    assert 'None' not in text


def test_slack_run_started_nested_pipeline(slack_requests):
    Slack('T/B/c').send_run_started_interactively_message(
        _run_started(node_path=['a', 'b'], is_root_pipeline=False, user='bob'))

    text = _posted_text(slack_requests)
    base = config.base_url()
    assert f'<{base}/a/b|a/b >' in text
    assert 'bob' in text
    assert 'root pipeline' not in text
    assert 'None' not in text


def test_slack_run_started_with_node_ids(slack_requests):
    Slack('T/B/c').send_run_started_interactively_message(
        _run_started(node_path=['a'], is_root_pipeline=False, user='bob', node_ids=['n1', 'n2']))

    text = _posted_text(slack_requests)
    assert '`n1`' in text and '`n2`' in text


# --- Teams: interactively started runs --------------------------------------

def test_teams_run_started_root_pipeline(teams_requests):
    # regression: the root pipeline used to produce a broken link "[_..._](root pipeline"
    Teams('hook').send_run_started_interactively_message(
        _run_started(node_path=[], is_root_pipeline=True, user='alice'))

    text = _posted_text(teams_requests)
    assert 'alice' in text
    assert text.endswith('root pipeline')
    assert '](root pipeline' not in text   # the malformed-link signature must be gone
    assert '[_' not in text                # no markdown link at all for the root pipeline
    assert 'None' not in text


def test_teams_run_started_root_pipeline_without_user(teams_requests):
    Teams('hook').send_run_started_interactively_message(
        _run_started(node_path=[], is_root_pipeline=True, user=None))

    text = _posted_text(teams_requests)
    assert UNKNOWN_USER in text
    assert text.endswith('root pipeline')
    assert 'None' not in text


def test_teams_run_started_nested_pipeline(teams_requests):
    Teams('hook').send_run_started_interactively_message(
        _run_started(node_path=['a', 'b'], is_root_pipeline=False, user='bob'))

    text = _posted_text(teams_requests)
    base = config.base_url()
    assert f'[_a/b_]({base}/a/b)' in text
    assert 'bob' in text
    assert 'root pipeline' not in text
    assert 'None' not in text


# --- failed nodes -----------------------------------------------------------

def test_slack_task_failed_link(slack_requests):
    Slack('T/B/c').handle_event(_node_finished(node_path=['x', 'y']))

    text = _posted_text(slack_requests)
    base = config.base_url()
    assert f'<{base}/x/y | x/y >' in text
    assert 'None' not in text


def test_teams_task_failed_link(teams_requests):
    Teams('hook').handle_event(_node_finished(node_path=['x', 'y']))

    text = _posted_text(teams_requests)
    base = config.base_url()
    assert f'[_x/y_]({base}/x/y)' in text
    assert 'None' not in text


def test_slack_task_failed_without_collected_output(slack_requests):
    # a node can fail before emitting any Output event; this must not crash and
    # must still send exactly one message
    notifier = Slack('T/B/c')
    notifier.handle_event(_node_finished(node_path=['x', 'y']))

    assert slack_requests.post.call_count == 1
    assert slack_requests.post.call_args[1]['json']['attachments'] == []


def test_teams_task_failed_without_collected_output(teams_requests):
    notifier = Teams('hook')
    notifier.handle_event(_node_finished(node_path=['x', 'y']))

    assert teams_requests.post.call_count == 1
    assert 'None' not in _posted_text(teams_requests)


def test_slack_task_failed_includes_collected_output(slack_requests):
    notifier = Slack('T/B/c')
    notifier.handle_event(pipeline_events.Output(node_path=['x', 'y'], message='boom', is_error=True))
    notifier.handle_event(_node_finished(node_path=['x', 'y']))

    payload = slack_requests.post.call_args[1]['json']
    assert any('boom' in attachment['text'] for attachment in payload['attachments'])


# --- finished runs ----------------------------------------------------------

def test_slack_run_finished_failed(slack_requests):
    Slack('T/B/c').handle_event(_run_finished(succeeded=False))
    assert _posted_text(slack_requests) == ':baby_chick: failed'


def test_slack_run_finished_succeeded(slack_requests):
    Slack('T/B/c').handle_event(_run_finished(succeeded=True))
    assert _posted_text(slack_requests) == ':hatched_chick: succeeded'


def test_teams_run_finished_failed(teams_requests):
    Teams('hook').handle_event(_run_finished(succeeded=False))
    assert 'failed' in _posted_text(teams_requests)


# --- dispatch ---------------------------------------------------------------

def test_non_interactive_run_started_sends_nothing(slack_requests):
    event = _run_started(node_path=[], is_root_pipeline=True, user='alice')
    event.interactively_started = False
    Slack('T/B/c').handle_event(event)

    assert slack_requests.post.call_count == 0


def test_correct_webhook_url_is_used(slack_requests):
    Slack('T/B/c').handle_event(_run_finished(succeeded=False))
    assert slack_requests.post.call_args[1]['url'] == 'https://hooks.slack.com/services/T/B/c'

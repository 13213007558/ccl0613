#  vim:ts=4:sts=4:sw=4:et
#
#  Tests for ambari_trigger_service_checks.py — dry-run / preview mode and normal mode
#
#  Uses pytest + unittest.mock to mock the Ambari REST API (requests library).

from __future__ import absolute_import
from __future__ import print_function

import json
import os
import sys
import pytest
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

# ---------------------------------------------------------------------------
# path setup — repo root and pylib must be importable
# ---------------------------------------------------------------------------
srcdir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, srcdir)
sys.path.insert(0, os.path.join(srcdir, 'pylib'))

from ambari_trigger_service_checks import AmbariTriggerServiceChecks  # noqa: E402

# ---------------------------------------------------------------------------
# Realistic Ambari JSON payloads used by the mock router
# ---------------------------------------------------------------------------
CLUSTER_JSON = {
    "items": [
        {"Clusters": {"cluster_name": "mycluster"}}
    ]
}

SERVICES_JSON = {
    "items": [
        {"ServiceInfo": {"service_name": "HDFS"}},
        {"ServiceInfo": {"service_name": "YARN"}},
        {"ServiceInfo": {"service_name": "ZOOKEEPER"}},
    ]
}

REQUESTS_LIST_JSON = {
    "items": [
        {"Requests": {"id": 1, "cluster_name": "mycluster"}},
        {"Requests": {"id": 2, "cluster_name": "mycluster"}},
    ]
}

REQUEST_DETAIL_1_JSON = {
    "Requests": {
        "id": 1,
        "cluster_name": "mycluster",
        "request_context": "HDFS Service Check (batch 1 of 2)"
    }
}

REQUEST_DETAIL_2_JSON = {
    "Requests": {
        "id": 2,
        "cluster_name": "mycluster",
        "request_context": "Decommission NODEMANAGER"
    }
}

SCHEDULE_RESPONSE_JSON = {
    "resources": [{
        "RequestSchedule": {"id": 100},
        "href": "http://localhost:8080/api/v1/clusters/mycluster/request_schedules/100"
    }]
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_response(status_code=200, json_data=None):
    """Build a mock requests.Response."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {}
    resp.reason = 'OK'
    if json_data is not None:
        resp.text = json.dumps(json_data)
        resp.json.return_value = json_data
    else:
        resp.text = ''
    resp.raise_for_status.return_value = None
    return resp


def _get_router():
    """Return a side_effect function for requests.get that routes by URL."""
    def router(url, **kwargs):
        if url.endswith('/api/v1/clusters'):
            return _mock_response(json_data=CLUSTER_JSON)
        if '/services' in url and '/requests' not in url:
            return _mock_response(json_data=SERVICES_JSON)
        # individual request detail:  /requests/<id>
        if '/requests/' in url:
            request_id = url.rstrip('/').split('/')[-1]
            details = {
                '1': REQUEST_DETAIL_1_JSON,
                '2': REQUEST_DETAIL_2_JSON,
            }
            return _mock_response(json_data=details.get(request_id, {}))
        # request list:  /requests
        if url.endswith('/requests'):
            return _mock_response(json_data=REQUESTS_LIST_JSON)
        return _mock_response(status_code=404, json_data={"message": "Not Found"})
    return router


def _post_router(url, **kwargs):
    """side_effect for requests.post."""
    if 'request_schedules' in url:
        return _mock_response(json_data=SCHEDULE_RESPONSE_JSON)
    return _mock_response(status_code=200, json_data={})


def _put_router(url, **kwargs):
    """side_effect for requests.put."""
    return _mock_response(status_code=200, json_data={})


def _make_instance(**opt_overrides):
    """Create an AmbariTriggerServiceChecks instance with pre-set options, bypassing CLI arg parsing."""
    inst = AmbariTriggerServiceChecks()
    inst.host = 'localhost'
    inst.port = 8080
    inst.user = 'admin'
    inst.password = 'admin'
    inst.cluster = 'mycluster'
    inst.protocol = 'http'
    inst.url_base = 'http://localhost:8080/api/v1'
    inst.verbose = 2
    defaults = {
        'host': 'localhost',
        'port': 8080,
        'user': 'admin',
        'password': 'admin',
        'cluster': 'mycluster',
        'all': False,
        'services': None,
        'wait': False,
        'cancel': False,
        'dry_run': False,
        'ssl': False,
        'list_clusters': False,
        'list_services': False,
        'quiet': False,
    }
    defaults.update(opt_overrides)
    inst.options = SimpleNamespace(**defaults)
    return inst


# ---------------------------------------------------------------------------
# Tests — dry-run mode: trigger path
# ---------------------------------------------------------------------------

class TestDryRunTrigger:

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_dry_run_all_no_post(self, mock_get, mock_put, mock_post, capsys):
        """--dry-run --all should discover clusters/services but NOT call POST or PUT."""
        mock_get.side_effect = _get_router()
        inst = _make_instance(all=True, dry_run=True)
        inst.run()

        mock_post.assert_not_called()
        mock_put.assert_not_called()

        captured = capsys.readouterr()
        assert 'DRY-RUN' in captured.out
        assert 'HDFS' in captured.out
        assert 'YARN' in captured.out
        assert 'ZOOKEEPER' in captured.out

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_dry_run_specific_services(self, mock_get, mock_put, mock_post, capsys):
        """--dry-run -s HDFS,YARN should validate services and NOT call POST."""
        mock_get.side_effect = _get_router()
        inst = _make_instance(services='HDFS,YARN', dry_run=True)
        inst.run()

        mock_post.assert_not_called()
        mock_put.assert_not_called()

        captured = capsys.readouterr()
        assert 'DRY-RUN' in captured.out
        assert 'HDFS' in captured.out
        assert 'YARN' in captured.out

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_dry_run_invalid_service_exits(self, mock_get, mock_put, mock_post):
        """--dry-run -s BOGUS should still fail validation (service not available)."""
        mock_get.side_effect = _get_router()
        inst = _make_instance(services='BOGUS', dry_run=True)
        with pytest.raises(SystemExit):
            inst.run()

        mock_post.assert_not_called()
        mock_put.assert_not_called()

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_dry_run_payload_shown(self, mock_get, mock_put, mock_post, capsys):
        """--dry-run should print the JSON payload that would be POSTed."""
        mock_get.side_effect = _get_router()
        inst = _make_instance(all=True, dry_run=True)
        inst.run()

        captured = capsys.readouterr()
        # The payload should contain RequestSchedule and service check commands
        assert 'RequestSchedule' in captured.out
        assert 'HDFS_SERVICE_CHECK' in captured.out
        assert 'ZOOKEEPER_QUORUM_SERVICE_CHECK' in captured.out

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_dry_run_still_does_get_requests(self, mock_get, mock_put, mock_post):
        """--dry-run should still call GET for cluster and service discovery."""
        mock_get.side_effect = _get_router()
        inst = _make_instance(all=True, dry_run=True)
        inst.run()

        # Verify GET was called for clusters and services
        get_urls = [c.args[0] for c in mock_get.call_args_list]
        assert any('/clusters' in u and '/services' not in u and '/requests' not in u for u in get_urls)
        assert any('/services' in u for u in get_urls)


# ---------------------------------------------------------------------------
# Tests — dry-run mode: cancel path
# ---------------------------------------------------------------------------

class TestDryRunCancel:

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_dry_run_cancel_no_put(self, mock_get, mock_put, mock_post, capsys):
        """--dry-run --cancel should discover pending requests but NOT call PUT."""
        mock_get.side_effect = _get_router()
        inst = _make_instance(cancel=True, dry_run=True)
        inst.run()

        mock_put.assert_not_called()
        mock_post.assert_not_called()

        captured = capsys.readouterr()
        assert 'DRY-RUN' in captured.out
        # request 1 is a Service Check — should be listed
        assert 'HDFS Service Check' in captured.out

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_dry_run_cancel_lists_matching_requests(self, mock_get, mock_put, mock_post, capsys):
        """--dry-run --cancel should only list requests containing 'Service Check'."""
        mock_get.side_effect = _get_router()
        inst = _make_instance(cancel=True, dry_run=True)
        inst.run()

        captured = capsys.readouterr()
        # request 1 matches (HDFS Service Check), request 2 does not (Decommission)
        assert 'would cancel request_id 1' in captured.out
        assert 'would cancel request_id 2' not in captured.out


# ---------------------------------------------------------------------------
# Tests — normal mode (no dry-run): verify POST/PUT are still called
# ---------------------------------------------------------------------------

class TestNormalMode:

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_normal_mode_all_calls_post(self, mock_get, mock_put, mock_post):
        """Without --dry-run, --all should POST the request schedule."""
        mock_get.side_effect = _get_router()
        mock_post.side_effect = _post_router
        inst = _make_instance(all=True, dry_run=False)
        inst.run()

        mock_post.assert_called_once()
        mock_put.assert_not_called()

        # Verify the POST URL targets request_schedules
        post_url = mock_post.call_args.args[0]
        assert 'request_schedules' in post_url

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_normal_cancel_calls_put(self, mock_get, mock_put, mock_post):
        """Without --dry-run, --cancel should PUT to abort matching requests."""
        mock_get.side_effect = _get_router()
        mock_put.side_effect = _put_router
        inst = _make_instance(cancel=True, dry_run=False)
        inst.run()

        # Only request 1 matches "Service Check", so PUT should be called once
        mock_put.assert_called_once()
        mock_post.assert_not_called()

        put_url = mock_put.call_args.args[0]
        assert '/requests/1' in put_url

    @patch('ambari_trigger_service_checks.requests.post')
    @patch('ambari_trigger_service_checks.requests.put')
    @patch('ambari_trigger_service_checks.requests.get')
    def test_normal_mode_specific_services(self, mock_get, mock_put, mock_post):
        """Without --dry-run, -s HDFS should POST with just HDFS."""
        mock_get.side_effect = _get_router()
        mock_post.side_effect = _post_router
        inst = _make_instance(services='HDFS', dry_run=False)
        inst.run()

        mock_post.assert_called_once()
        post_data = mock_post.call_args.kwargs.get('data', '')
        payload = json.loads(post_data)
        requests_list = payload[0]['RequestSchedule']['batch'][0]['requests']
        assert len(requests_list) == 1
        assert requests_list[0]['RequestBodyInfo']['RequestInfo']['command'] == 'HDFS_SERVICE_CHECK'

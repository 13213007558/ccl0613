"""Offline unit tests for the Docker / Quay tag listing tools.

Covers:
  * dockerhub_show_tags.DockerHubTags  (DockerHub)
  * docker_registry_show_tags.DockerRegistryTags  (private registry)
  * quay_show_tags.QuayTags  (Quay.io)

The ``conftest.py`` next to this file stubs ``requests`` and ``harisekhon`` so
none of these tests touch a real registry.  Every scenario below drives the
``run()`` method directly, captures stdout, and asserts on its shape.
"""

from __future__ import print_function

import argparse
import json
import os
import sys

import pytest

# conftest.py is loaded by pytest before this file, so these imports find the
# mocked harisekhon/requests modules and the production sources on sys.path.
from dockerhub_show_tags import DockerHubTags  # noqa: E402
from docker_registry_show_tags import DockerRegistryTags  # noqa: E402
from quay_show_tags import QuayTags  # noqa: E402


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------
class _FakeResponse(object):
    """Stand-in for ``requests.Response`` returned by the patched ``get``."""

    def __init__(self, payload, status_code=200, reason='OK'):
        if isinstance(payload, bytes):
            self.content = payload
        else:
            self.content = json.dumps(payload).encode('utf-8')
        self.status_code = status_code
        self.reason = reason


def _make(tool_cls, repos, quiet=False, json_output=False, **extra_opts):
    """Build a tool instance with canned opts/args, bypassing argparse."""
    inst = tool_cls()
    opts = {
        'quiet': quiet,
        'json': json_output,
        'host': extra_opts.get('host', 'localhost'),
        'port': extra_opts.get('port', '5000'),
        'user': extra_opts.get('user'),
        'password': extra_opts.get('password'),
        'ssl': extra_opts.get('ssl', False),
    }
    inst.opts = argparse.Namespace(**opts)
    inst.args = list(repos)
    # let subclasses populate url_base / credentials as they normally would
    if hasattr(inst, 'process_options'):
        inst.process_options()
    return inst


# ---------------------------------------------------------------------------
# DockerHub: JSON output
# ---------------------------------------------------------------------------
class TestDockerHubJson(object):

    def test_json_single_repo(self, monkeypatch, capsys):
        payload = {'results': [{'name': '3.9'}, {'name': 'latest'}, {'name': '3.8'}]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx'], json_output=True)
        tool.run()
        out = capsys.readouterr().out
        data = json.loads(out)

        assert list(data.keys()) == ['nginx']
        # 'latest' should be promoted to the front; remaining tags stay sorted
        assert data['nginx'] == ['latest', '3.8', '3.9']

    def test_json_multiple_repos(self, monkeypatch, capsys):
        def fake_get(url, auth=None, verify=True):
            if 'library/nginx' in url:
                return _FakeResponse({'results': [{'name': 'latest'}, {'name': '1.21'}]})
            if 'library/alpine' in url:
                return _FakeResponse({'results': [{'name': '3.14'}, {'name': 'latest'}]})
            raise AssertionError('unexpected URL: ' + url)

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(DockerHubTags, ['nginx', 'alpine'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        # JSON keys are sorted (sort_keys=True) regardless of input order
        assert list(data.keys()) == ['alpine', 'nginx']
        assert data['nginx'] == ['latest', '1.21']
        assert data['alpine'] == ['latest', '3.14']

    def test_json_namespaced_repo(self, monkeypatch, capsys):
        payload = {'results': [{'name': '11-jdk'}, {'name': '8-jre'}]}
        captured_urls = []

        def fake_get(url, auth=None, verify=True):
            captured_urls.append(url)
            return _FakeResponse(payload)

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(DockerHubTags, ['harisekhon/centos-java'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        assert captured_urls[0].startswith(
            'https://registry.hub.docker.com/v2/repositories/harisekhon/centos-java/tags'
        )
        assert 'harisekhon/centos-java' in data
        assert data['harisekhon/centos-java'] == ['11-jdk', '8-jre']

    def test_json_strips_tag_suffix(self, monkeypatch, capsys):
        payload = {'results': [{'name': '1.21'}]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx:latest'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        assert list(data.keys()) == ['nginx']

    def test_json_pagination(self, monkeypatch, capsys):
        """Follow the DockerHub `next` cursor and merge pages."""
        page1 = {
            'results': [{'name': 'b'}, {'name': 'a'}],
            'next': 'https://registry.hub.docker.com/v2/repositories/library/nginx/tags?page=2',
        }
        page2 = {
            'results': [{'name': 'latest'}, {'name': 'c'}],
            'next': None,
        }
        calls = []

        def fake_get(url, auth=None, verify=True):
            calls.append(url)
            return _FakeResponse(page1 if len(calls) == 1 else page2)

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(DockerHubTags, ['nginx'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        assert len(calls) == 2
        assert data['nginx'] == ['latest', 'a', 'b', 'c']

    def test_json_no_human_framing(self, monkeypatch, capsys):
        """JSON output must not be polluted by headers, blank lines, etc."""
        payload = {'results': [{'name': '1'}]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx'], json_output=True)
        tool.run()
        raw = capsys.readouterr().out

        # The whole stdout must parse as JSON -- no preamble or trailing text.
        json.loads(raw)
        assert 'Docker' not in raw
        assert 'repo:' not in raw
        assert 'tags:' not in raw


# ---------------------------------------------------------------------------
# DockerHub: default (human) output preserved
# ---------------------------------------------------------------------------
class TestDockerHubHuman(object):

    def test_default_output_unchanged(self, monkeypatch, capsys):
        payload = {'results': [{'name': '3.9'}, {'name': 'latest'}, {'name': '3.8'}]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx'])
        tool.run()
        out = capsys.readouterr().out

        assert 'DockerHub' in out
        assert 'repo: nginx' in out
        assert 'tags:' in out
        # latest promoted to front
        assert out.index('latest') < out.index('3.8') < out.index('3.9')

    def test_quiet_output_one_tag_per_line(self, monkeypatch, capsys):
        payload = {'results': [{'name': 'b'}, {'name': 'a'}, {'name': 'latest'}]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx'], quiet=True)
        tool.run()
        out = capsys.readouterr().out

        # No human framing in quiet mode
        assert 'Docker' not in out
        assert 'repo:' not in out
        assert 'tags:' not in out
        assert out.splitlines() == ['latest', 'a', 'b']

    def test_default_is_not_json(self, monkeypatch, capsys):
        """Sanity: without --json, output must NOT parse as JSON."""
        payload = {'results': [{'name': '1'}]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx'])
        tool.run()
        raw = capsys.readouterr().out

        with pytest.raises(json.JSONDecodeError):
            json.loads(raw)


# ---------------------------------------------------------------------------
# Private Docker Registry (docker_registry_show_tags)
# ---------------------------------------------------------------------------
class TestDockerRegistry(object):

    def test_registry_uses_tags_field_and_list_endpoint(self, monkeypatch, capsys):
        captured = {}

        def fake_get(url, auth=None, verify=True):
            captured['url'] = url
            captured['auth'] = auth
            return _FakeResponse({'name': 'myrepo', 'tags': ['v2', 'v1']})

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(DockerRegistryTags, ['myrepo'], json_output=True,
                     host='registry.example.com', port='5000')
        tool.run()
        data = json.loads(capsys.readouterr().out)

        # Private registry uses /list and the `tags` response shape
        assert captured['url'].endswith('/v2/library/myrepo/tags/list')
        assert data == {'myrepo': ['v1', 'v2']}

    def test_registry_basic_auth(self, monkeypatch, capsys):
        captured = {}

        def fake_get(url, auth=None, verify=True):
            captured['auth'] = auth
            return _FakeResponse({'tags': ['v1']})

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(DockerRegistryTags, ['myrepo'], json_output=True,
                     user='alice', password='s3cret')
        tool.run()

        assert captured['auth'] == ('alice', 's3cret')

    def test_registry_ssl_option_sets_https(self, monkeypatch, capsys):
        captured = {}

        def fake_get(url, auth=None, verify=True):
            captured['url'] = url
            return _FakeResponse({'tags': ['v1']})

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(DockerRegistryTags, ['myrepo'], json_output=True,
                     host='registry.example.com', port='5000', ssl=True)
        tool.run()

        assert captured['url'].startswith('https://registry.example.com:5000/v2/')

    def test_registry_human_output_header(self, monkeypatch, capsys):
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse({'tags': ['v1']}),
        )
        tool = _make(DockerRegistryTags, ['myrepo'],
                     host='registry.example.com', port='5000')
        tool.run()
        out = capsys.readouterr().out

        assert 'Docker Registry' in out
        assert 'http://registry.example.com:5000' in out


# ---------------------------------------------------------------------------
# Quay.io (quay_show_tags)
# ---------------------------------------------------------------------------
class TestQuay(object):

    def test_quay_strips_quay_prefix(self, monkeypatch, capsys):
        captured = {}

        def fake_get(url, auth=None, verify=True):
            captured['url'] = url
            return _FakeResponse({'results': [{'name': 'v0.4.8'}, {'name': 'latest'}]})

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(QuayTags, ['quay.io/coreos/etcd'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        # prefix is stripped; URL is against quay.io, namespace = coreos
        assert 'quay.io%2F' not in captured['url']
        assert captured['url'].startswith('http://quay.io/v2/coreos/etcd/tags')
        assert 'coreos/etcd' in data
        assert data['coreos/etcd'] == ['latest', 'v0.4.8']

    def test_quay_accepts_bare_repo_name(self, monkeypatch, capsys):
        captured = {}

        def fake_get(url, auth=None, verify=True):
            captured['url'] = url
            return _FakeResponse({'results': [{'name': 'v1'}]})

        monkeypatch.setattr('requests.get', fake_get)
        tool = _make(QuayTags, ['coreos/etcd'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        assert captured['url'].startswith('http://quay.io/v2/coreos/etcd/tags')
        assert data == {'coreos/etcd': ['v1']}

    def test_quay_human_header(self, monkeypatch, capsys):
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(
                {'results': [{'name': 'v1'}]}
            ),
        )
        tool = _make(QuayTags, ['coreos/etcd'])
        tool.run()
        out = capsys.readouterr().out

        assert 'Quay.io' in out

    def test_quay_json_skips_human_header(self, monkeypatch, capsys):
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(
                {'results': [{'name': 'v1'}]}
            ),
        )
        tool = _make(QuayTags, ['coreos/etcd'], json_output=True)
        tool.run()
        raw = capsys.readouterr().out

        json.loads(raw)  # parses cleanly
        assert 'Quay.io' not in raw


# ---------------------------------------------------------------------------
# Cross-cutting: latest-first sorting behaviour
# ---------------------------------------------------------------------------
class TestLatestSorting(object):

    def test_latest_promoted_in_json(self, monkeypatch, capsys):
        payload = {'results': [{'name': name} for name in
                                ['z-tag', 'b-tag', 'latest', 'a-tag']]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        assert data['nginx'][0] == 'latest'
        # everything after latest is alphabetically sorted
        assert data['nginx'][1:] == sorted(data['nginx'][1:])

    def test_missing_latest_is_fine(self, monkeypatch, capsys):
        payload = {'results': [{'name': 'b'}, {'name': 'a'}]}
        monkeypatch.setattr(
            'requests.get',
            lambda url, auth=None, verify=True: _FakeResponse(payload),
        )
        tool = _make(DockerHubTags, ['nginx'], json_output=True)
        tool.run()
        data = json.loads(capsys.readouterr().out)

        assert data['nginx'] == ['a', 'b']


# ---------------------------------------------------------------------------
# Opt-in regression: --quiet and --json compose sanely
# ---------------------------------------------------------------------------
class TestOptionInteractions(object):

    def test_json_flag_is_off_by_default(self):
        tool = DockerHubTags()
        # attribute defaults (add_options hasn't run; constructor set-up only)
        assert getattr(tool, 'json_output', False) is False
        assert getattr(tool, 'quiet', False) is False

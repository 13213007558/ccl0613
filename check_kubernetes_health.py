#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2019-02-26 18:30:53 +0000 (Tue, 26 Feb 2019)
#
#  https://github.com/HariSekhon/Nagios-Plugins
#
#  License: see accompanying Hari Sekhon LICENSE file
#
#  If you're using my code you're welcome to connect with me on LinkedIn
#  and optionally send me feedback to help steer this or other code I publish
#
#  https://www.linkedin.com/in/HariSekhon
#

"""

Nagios Plugin to check the health status of Kubernetes via its API

By default checks the liveness endpoint /healthz/ping (expects 'ok').

Use --readyz to check the readiness endpoint /readyz?verbose instead, which
returns one line per readiness check. The output is summarised into a single
Nagios line reporting how many checks passed, and goes CRITICAL listing the
names of any failed checks.

Tested on Kubernetes 1.13

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import os
import sys
import traceback
srcdir = os.path.abspath(os.path.dirname(__file__))
libdir = os.path.join(srcdir, 'pylib')
sys.path.append(libdir)
try:
    # pylint: disable=wrong-import-position
    from harisekhon import RestNagiosPlugin
except ImportError:
    print(traceback.format_exc(), end='')
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.3'


def _readyz_check_name(line):
    # line looks like '[+]etcd ok' or '[-]etcd failed: reason withheld'
    rest = line[3:].split()
    return rest[0] if rest else line


def parse_healthz_content(content):
    # Preserves the original /healthz/ping behaviour: anything other than
    # exactly 'ok' is CRITICAL. Returns (status, message).
    if content != 'ok':
        return ('CRITICAL', "Kubernetes health = '{}'".format(content))
    return ('OK', "Kubernetes health = '{}'".format(content))


def parse_readyz_content(content):
    # Parses the /readyz?verbose body into a single Nagios line.
    # Returns (status, message) where status is one of OK/CRITICAL/UNKNOWN.
    if content is None:
        content = ''
    content = content.strip()
    if not content:
        return ('UNKNOWN', 'Kubernetes readyz returned an empty response')
    lines = [line.strip() for line in content.splitlines()]
    lines = [line for line in lines if line]
    checks = [line for line in lines if line.startswith('[+]') or line.startswith('[-]')]
    if not checks:
        # non-verbose readyz just returns 'ok'
        if lines == ['ok']:
            return ('OK', "Kubernetes readyz = 'ok'")
        # any other unrecognised, non-ok body means readiness isn't confirmed
        return ('CRITICAL', "Kubernetes readyz not ready: '{}'".format(' '.join(lines)))
    failed = [line for line in checks if line.startswith('[-]')]
    total = len(checks)
    if failed:
        names = ', '.join(_readyz_check_name(line) for line in failed)
        return ('CRITICAL',
                'Kubernetes readyz check failed: {}/{} checks failed [{}]'.format(
                    len(failed), total, names))
    return ('OK', 'Kubernetes readyz check passed: {}/{} checks ok'.format(total, total))


class CheckKubernetesHealth(RestNagiosPlugin):

    def __init__(self):
        # Python 2.x
        super(CheckKubernetesHealth, self).__init__()
        # Python 3.x
        # super().__init__()
        self.name = 'Kubernetes API'
        self.default_port = 8001
        # or just /healthz
        self.path = '/healthz/ping'
        self.auth = 'optional'
        self.json = False
        self.readyz = False
        self.msg = 'Kubernetes msg not defined yet'

    def add_options(self):
        super(CheckKubernetesHealth, self).add_options()
        self.add_opt('-T', '--token', default=os.getenv('KUBERNETES_TOKEN', os.getenv('TOKEN')),
                     help='Token to authenticate with ' + \
                          '(optional, not needed if running through kubectl proxy ($KUBERNETES_TOKEN, $TOKEN)')
        self.add_opt('--readyz', action='store_true',
                     help='Check the readiness endpoint /readyz?verbose instead of the default ' + \
                          'liveness endpoint /healthz/ping')

    def process_options(self):
        super(CheckKubernetesHealth, self).process_options()
        self.no_args()
        token = self.get_opt('token')
        if token:
            self.headers['Authorization'] = 'Bearer {}'.format(token)
        self.readyz = self.get_opt('readyz')
        if self.readyz:
            self.path = '/readyz?verbose'

    def parse(self, req):
        content = req.content
        if self.readyz:
            if isinstance(content, bytes):
                content = content.decode('utf-8', 'replace')
            status, msg = parse_readyz_content(content)
        else:
            status, msg = parse_healthz_content(content)
        self.msg = msg
        if status == 'CRITICAL':
            self.critical()
        elif status == 'UNKNOWN':
            self.unknown()


if __name__ == '__main__':
    CheckKubernetesHealth().main()

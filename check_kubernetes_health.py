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
__version__ = '0.3.0'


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
        self.msg = 'Kubernetes msg not defined yet'

    def add_options(self):
        super(CheckKubernetesHealth, self).add_options()
        self.add_opt('-r', '--readyz', action='store_true',
                     help='Check /readyz (readiness) endpoint instead of /healthz/ping (liveness)')
        self.add_opt('-T', '--token', default=os.getenv('KUBERNETES_TOKEN', os.getenv('TOKEN')),
                     help='Token to authenticate with ' + \
                          '(optional, not needed if running through kubectl proxy ($KUBERNETES_TOKEN, $TOKEN)')

    def process_options(self):
        super(CheckKubernetesHealth, self).process_options()
        self.no_args()
        if self.get_opt('readyz'):
            self.path = '/readyz'
        token = self.get_opt('token')
        if token:
            self.headers['Authorization'] = 'Bearer {}'.format(token)

    @property
    def is_readyz(self):
        return self.path == '/readyz'

    def parse(self, req):
        content = req.content
        if isinstance(content, bytes):
            content = content.decode('utf-8', errors='replace')
        if self.is_readyz:
            self._parse_readyz(content)
        else:
            self._parse_liveness(content)

    def _parse_readyz(self, content):
        """Parse /readyz response which may contain multiple component check lines.

        Kubernetes /readyz returns multi-line output when individual checks are
        listed, e.g.:
            [+]ping ok
            [+]log ok
            [-]etcd failed: reason withheld
            [+]informer-sync ok
            readyz check failed
        """
        lines = [line.strip() for line in content.splitlines() if line.strip()]

        failing = []
        passing = []
        for line in lines:
            if line.startswith('[-]'):
                failing.append(line)
            elif line.startswith('[+]'):
                passing.append(line)

        # The first non-component line (not starting with [+]/[-]) is the overall
        # status indicator, e.g. "ok" or "readyz check failed".
        overall_ok = not failing and any(
            line == 'ok' for line in lines if not line.startswith('[')
        )

        if not overall_ok:
            self.critical()

        if failing:
            self.msg = 'Kubernetes readiness FAILED - {}'.format('; '.join(failing))
            if passing:
                self.msg += ' (passing: {})'.format(', '.join(passing))
        elif passing:
            self.msg = 'Kubernetes readiness ok - {} check(s) passed'.format(len(passing))
        elif overall_ok:
            self.msg = "Kubernetes readiness = 'ok'"
        else:
            self.msg = 'Kubernetes readiness = {}'.format(content.strip())

    def _parse_liveness(self, content):
        """Parse /healthz/ping response (expects exactly 'ok')."""
        if content != 'ok':
            self.critical()
        self.msg = "Kubernetes health = '{}'".format(content)


if __name__ == '__main__':
    CheckKubernetesHealth().main()

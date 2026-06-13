#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2018-12-05 19:06:22 +0000 (Wed, 05 Dec 2018)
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

Nagios Plugin to check Grafana health via the API

Checks the underlying database status in the API - this checks both Grafana and the underlying db are ok

Optionally checks the Grafana version against a minimum/maximum security baseline

Authentication is optional, depending on your Grafana installation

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
__version__ = '0.2'


def parse_version_tuple(version_str):
    """Parse a version string like '9.5.1' into a comparable tuple of ints.

    Normalises to exactly 3 components, padding with zeros or truncating
    extras, so that '9.5' and '9.5.0' compare as equal.
    """
    parts = [int(x) for x in version_str.split('.')]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


# pylint: disable=too-many-instance-attributes
class CheckGrafanaHealth(RestNagiosPlugin):

    def __init__(self):
        # Python 2.x
        super(CheckGrafanaHealth, self).__init__()
        # Python 3.x
        # super().__init__()
        self.name = 'Grafana'
        self.default_port = 3000
        self.path = '/api/health'
        self.auth = 'optional'
        self.json = True
        self.msg = 'Grafana msg not defined yet'

    def add_options(self):
        super(CheckGrafanaHealth, self).add_options()
        self.add_opt('--min-version', help='Minimum acceptable Grafana version (security baseline)')
        self.add_opt('--max-version', help='Maximum acceptable Grafana version')

    def process_options(self):
        super(CheckGrafanaHealth, self).process_options()
        self.min_version = self.get_opt('min_version')
        self.max_version = self.get_opt('max_version')
        if self.min_version:
            parse_version_tuple(self.min_version)  # validate early
        if self.max_version:
            parse_version_tuple(self.max_version)

    def parse_json(self, json_data):
        database = json_data['database']
        self.msg = 'Grafana health: database = {}'.format(database)
        if database != 'ok':
            self.critical()
            self.msg += " (expected 'ok')"

        version = json_data.get('version', 'unknown')
        self.msg += ', version = {}'.format(version)

        if self.min_version or self.max_version:
            actual = parse_version_tuple(version)
            if self.min_version:
                min_v = parse_version_tuple(self.min_version)
                if actual < min_v:
                    self.critical()
                    self.msg += ' (below minimum {}, actual {})'.format(self.min_version, version)
                else:
                    self.msg += ' (>= {})'.format(self.min_version)
            if self.max_version:
                max_v = parse_version_tuple(self.max_version)
                if actual > max_v:
                    self.critical()
                    self.msg += ' (above maximum {}, actual {})'.format(self.max_version, version)
                else:
                    self.msg += ' (<= {})'.format(self.max_version)


if __name__ == '__main__':
    CheckGrafanaHealth().main()

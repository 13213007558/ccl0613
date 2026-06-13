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

Optionally also checks the Grafana version is within an expected range:

    --expected-version-min  raises CRITICAL if the version is below this security baseline
    --expected-version-max  raises WARNING if the version is above this (newer than tested)

Both version options are optional - without them the behaviour is unchanged. Versions are compared
numerically (so 9.5 < 10.0, not as strings). The actual version and the expected range are shown in
the output.

Authentication is optional, depending on your Grafana installation

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import os
import re
import sys
import traceback
srcdir = os.path.abspath(os.path.dirname(__file__))
libdir = os.path.join(srcdir, 'pylib')
sys.path.append(libdir)
try:
    # pylint: disable=wrong-import-position
    from harisekhon.utils import log, UnknownError, isVersionLax, support_msg_api
    from harisekhon import RestNagiosPlugin
except ImportError:
    print(traceback.format_exc(), end='')
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.2'


def parse_version(version):
    """Parse a dotted-numeric version string into a tuple of ints for safe numeric comparison.

    Only the leading numeric-dotted portion is used, so suffixes such as '-rc1' are ignored.
    Raises ValueError if no numeric version can be found.
    """
    match = re.match(r'\d+(?:\.\d+)*', str(version).strip())
    if not match:
        raise ValueError("invalid version: {!r}".format(version))
    return tuple(int(part) for part in match.group(0).split('.'))


def _pad_versions(version1, version2):
    # right-pad the shorter tuple with zeros so that eg. 10 == 10.0
    length = max(len(version1), len(version2))
    version1 += (0,) * (length - len(version1))
    version2 += (0,) * (length - len(version2))
    return version1, version2


def version_ge(version, minimum):
    'Return True if version >= minimum, comparing numerically (so 10.0 >= 9.5)'
    version, minimum = _pad_versions(parse_version(version), parse_version(minimum))
    return version >= minimum


def version_le(version, maximum):
    'Return True if version <= maximum, comparing numerically (so 9.5 <= 10.0)'
    version, maximum = _pad_versions(parse_version(version), parse_version(maximum))
    return version <= maximum


def version_in_range(version, minimum=None, maximum=None):
    'Return True if version is within the inclusive [minimum, maximum] range (either bound optional)'
    if minimum is not None and not version_ge(version, minimum):
        return False
    if maximum is not None and not version_le(version, maximum):
        return False
    return True


def format_expected_range(minimum, maximum):
    'Human-readable description of the expected version range for the plugin output'
    if minimum is not None and maximum is not None:
        return 'within {} - {}'.format(minimum, maximum)
    if minimum is not None:
        return '>= {}'.format(minimum)
    return '<= {}'.format(maximum)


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
        self.expected_version_min = None
        self.expected_version_max = None
        self.msg = 'Grafana msg not defined yet'

    def add_options(self):
        super(CheckGrafanaHealth, self).add_options()
        self.add_opt('--expected-version-min',
                     help='Minimum expected Grafana version, the security baseline ' +
                     '(optional, raises CRITICAL if the version is below this)')
        self.add_opt('--expected-version-max',
                     help='Maximum expected Grafana version ' +
                     '(optional, raises WARNING if the version is above this)')

    def process_options(self):
        super(CheckGrafanaHealth, self).process_options()
        self.expected_version_min = self.get_opt('expected_version_min')
        self.expected_version_max = self.get_opt('expected_version_max')
        for (name, value) in (('--expected-version-min', self.expected_version_min),
                              ('--expected-version-max', self.expected_version_max)):
            if value is not None:
                try:
                    parse_version(value)
                except ValueError:
                    raise UnknownError("invalid {} '{}', must be a numeric version".format(name, value))
        if self.expected_version_min is not None and self.expected_version_max is not None:
            if not version_le(self.expected_version_min, self.expected_version_max):
                raise UnknownError('--expected-version-min ({}) cannot be greater than '
                                   '--expected-version-max ({})'
                                   .format(self.expected_version_min, self.expected_version_max))
        if self.expected_version_min is not None or self.expected_version_max is not None:
            log.info('expected version range: %s',
                     format_expected_range(self.expected_version_min, self.expected_version_max))

    def parse_json(self, json_data):
        database = json_data['database']
        self.msg = 'Grafana and database health = {}'.format(database)
        if database != 'ok':
            self.critical()
            self.msg += " (expected 'ok')"
        version = json_data['version']
        self.msg += ', version = {}'.format(version)
        if self.expected_version_min is not None or self.expected_version_max is not None:
            if not isVersionLax(version):
                raise UnknownError("Grafana version unrecognized '{}'. {}"
                                   .format(version, support_msg_api()))
            if self.expected_version_min is not None and not version_ge(version, self.expected_version_min):
                self.critical()
            elif self.expected_version_max is not None and not version_le(version, self.expected_version_max):
                self.warning()
            self.msg += ' (expected version {})'.format(
                format_expected_range(self.expected_version_min, self.expected_version_max))


if __name__ == '__main__':
    CheckGrafanaHealth().main()

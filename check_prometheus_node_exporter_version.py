#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2018-01-30 11:57:10 +0000 (Tue, 30 Jan 2018)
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

Nagios Plugin to check the version of a Prometheus Node Exporter scrape target

Optionally also checks that one or more required metrics and/or collectors are present in the
scrape output, raising CRITICAL if any are missing (or, for collectors, failing). This is useful
to confirm key collectors such as 'filesystem' or 'textfile' are actually enabled and exporting:

    --metric    can be given multiple times, each must appear as a series in the /metrics output
    --collector can be given multiple times, each is checked via node_scrape_collector_success
                (CRITICAL if the collector is missing or reporting failure)

Tested on Prometheus Node Exporter 0.12, 0.13, 0.14, 0.15

(0.9.0 does not contain this build information)

(node_scrape_collector_success used by --collector was only added in later Node Exporter versions)

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

#import json
import os
import re
import sys
import traceback
srcdir = os.path.abspath(os.path.dirname(__file__))
libdir = os.path.join(srcdir, 'pylib')
sys.path.append(libdir)
try:
    # pylint: disable=wrong-import-position
    from harisekhon import RestVersionNagiosPlugin
    #from harisekhon.utils import log, UnknownError, version_regex
    from harisekhon.utils import version_regex
except ImportError:
    print(traceback.format_exc(), end='')
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.1'


class CheckPrometheusNodeExporterVersion(RestVersionNagiosPlugin):

    def __init__(self):
        # Python 2.x
        super(CheckPrometheusNodeExporterVersion, self).__init__()
        # Python 3.x
        # super().__init__()
        self.name = ['Prometheus Node Exporter', 'Node Exporter']
        self.default_port = 9100
        self.path = '/metrics'
        self.auth = False
        self.json = False
        self.msg = self.name[0] + ' '
        # populated during parse(), emitted/escalated in extra_info()
        self.extra = ''
        self.failed = False

    def add_options(self):
        super(CheckPrometheusNodeExporterVersion, self).add_options()
        self.add_opt('--metric', action='append', metavar='NAME',
                     help='Required metric name that must be present in the scrape output. ' +
                     'Can be specified multiple times. Raises CRITICAL if any are missing')
        self.add_opt('--collector', action='append', metavar='NAME',
                     help='Required Node Exporter collector that must be present and succeeding, ' +
                     'checked via node_scrape_collector_success (eg. filesystem, textfile). ' +
                     'Can be specified multiple times. Raises CRITICAL if any are missing or failing')

    def parse(self, req):
        version = None
        content = req.content
        regex = re.compile(r'^node_exporter_build_info({.+,version="(%s)"})\s+\d+$' % version_regex)
        for line in content.split('\n'):
            match = regex.match(line)
            if match:
                version = match.group(2)
                #raw_json = match.group(1)
                #log.debug('raw json string: %s', raw_json)
                #try:
                    # doesn't parse as the keys are unquoted
                    #json_data = json.loads(raw_json)
                    #version = json_data['version']
                #except (KeyError, ValueError) as _:
                #    raise UnknownError('json parse failure on node_exporter_build_info: {}'.format(_))
        self.check_requirements(content)
        return version

    def check_requirements(self, content):
        metrics = [_ for _ in (self.get_opt('metric') or []) if _]
        collectors = [_ for _ in (self.get_opt('collector') or []) if _]
        if metrics:
            missing = [metric for metric in metrics if not self.metric_present(content, metric)]
            if missing:
                self.failed = True
                self.extra += ', MISSING required metric(s): ' + ', '.join(missing)
            else:
                self.extra += ', required metric(s) present: ' + ', '.join(metrics)
        if collectors:
            missing = []
            failing = []
            for collector in collectors:
                status = self.collector_status(content, collector)
                if status is None:
                    missing.append(collector)
                elif status == 0:
                    failing.append(collector)
            if missing or failing:
                self.failed = True
                if missing:
                    self.extra += ', MISSING required collector(s): ' + ', '.join(missing)
                if failing:
                    self.extra += ', FAILING required collector(s): ' + ', '.join(failing)
            else:
                self.extra += ', required collector(s) present: ' + ', '.join(collectors)

    @staticmethod
    def metric_present(content, metric):
        # a metric series line is either 'name value' or 'name{labels} value'
        return bool(re.search(r'^%s(\{|\s)' % re.escape(metric), content, re.MULTILINE))

    @staticmethod
    def collector_status(content, collector):
        # node_scrape_collector_success{collector="filesystem"} 1
        match = re.search(r'^node_scrape_collector_success\{[^}]*collector="%s"[^}]*\}\s+([0-9]+)'
                          % re.escape(collector), content, re.MULTILINE)
        if not match:
            return None
        return int(match.group(1))

    def extra_info(self):
        if self.failed:
            self.critical()
        return self.extra


if __name__ == '__main__':
    CheckPrometheusNodeExporterVersion().main()

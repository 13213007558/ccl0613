#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2017-11-24 21:10:35 +0100 (Fri, 24 Nov 2017)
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

Nagios Plugin to check a Logstash pipeline is online via the Logstash Rest API

API is only available in Logstash 5.x onwards, will get connection refused on older versions

For Logstash 6+ you can check multiple pipelines at once by passing a comma-separated list
to --pipeline, e.g. --pipeline main,ingest,audit. Any missing pipeline triggers a CRITICAL alert.
Logstash 5.x only supports the single 'main' pipeline.

Optional thresholds apply to the number of pipeline workers

Ensure Logstash options:
  --http.host should be set to 0.0.0.0 if querying remotely
  --http.port should be set to the same port that you are querying via this plugin's --port switch

Tested on Logstash 5.0, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 6.0, 6.1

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
    #from harisekhon.utils import log
    from harisekhon.utils import ERRORS, UnknownError, support_msg_api
    from harisekhon.utils import validate_chars
    from harisekhon import RestNagiosPlugin
except ImportError:
    print(traceback.format_exc(), end='')
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.7'


class CheckLogstashPipeline(RestNagiosPlugin):

    def __init__(self):
        # Python 2.x
        super(CheckLogstashPipeline, self).__init__()
        # Python 3.x
        # super().__init__()
        self.name = 'Logstash'
        self.default_port = 9600
        # could add pipeline name to end of this endpoint but error would be less good 404 Not Found
        # Logstash 5.x /_node/pipeline <= use -5 switch for older Logstash
        # Logstash 6.x /_node/pipelines
        self.path = '/_node/pipelines'
        self.auth = False
        self.json = True
        self.msg = 'Logstash pipeline msg not defined yet'
        self.pipelines = []

    def add_options(self):
        super(CheckLogstashPipeline, self).add_options()
        self.add_opt('-i', '--pipeline', default='main',
                     help='Pipeline to expect is configured (default: main).'
                          ' For Logstash 6+ you may pass a comma-separated list'
                          ' to check multiple pipelines at once, e.g. main,ingest,audit')
        self.add_opt('-d', '--dead-letter-queue-enabled', action='store_true',
                     help='Check dead letter queue is enabled on pipeline (optional, only applies to Logstash 6+)')
        self.add_opt('-5', '--logstash-5', action='store_true',
                     help='Logstash 5.x (has a slightly different API endpoint to 6.x)')
        self.add_opt('-l', '--list', action='store_true', help='List pipelines and exit (only for Logstash 6+)')
        self.add_thresholds()

    def process_options(self):
        super(CheckLogstashPipeline, self).process_options()
        pipeline_arg = self.get_opt('pipeline')
        self.pipelines = [p.strip() for p in pipeline_arg.split(',') if p.strip()]
        if not self.pipelines:
            self.usage('--pipeline must not be empty')
        for pipeline in self.pipelines:
            validate_chars(pipeline, 'pipeline', 'A-Za-z0-9_.-')
        # slightly more efficient to not return the potential list of other pipelines but the error is less informative
        #self.path += '/{}'.format(self.pipeline)
        if self.get_opt('logstash_5'):
            if len(self.pipelines) > 1 or self.pipelines[0] != 'main':
                self.usage("--pipeline can only be 'main' for --logstash-5")
            if self.get_opt('list'):
                self.usage('can only --list pipelines for Logstash 6+')
            if self.get_opt('dead_letter_queue_enabled'):
                self.usage('--dead-letter-queue-enabled only available with Logstash 6+')
            self.path = self.path.rstrip('s')
        self.validate_thresholds(simple='lower', optional=True)

    def parse_json(self, json_data):
        if self.get_opt('logstash_5'):
            pipeline_data = json_data['pipeline']
            pipeline_name = self.pipelines[0]
            self.msg = "Logstash pipeline '{}' ".format(pipeline_name)
            if pipeline_data:
                self.msg += 'exists'
                if 'workers' not in pipeline_data:
                    raise UnknownError('workers field not found, Logstash may still be initializing' + \
                                       '. If problem persists {}'.format(support_msg_api()))
                workers = pipeline_data['workers']
                self.msg += ' with {} workers'.format(workers)
                self.check_thresholds(workers)
                batch_delay = pipeline_data['batch_delay']
                batch_size = pipeline_data['batch_size']
                self.msg += ', batch delay: {}, batch size: {}'.format(batch_delay, batch_size)
            else:
                self.critical()
                self.msg += 'does not exist!'
        else:
            pipelines = json_data['pipelines']
            if self.get_opt('list'):
                print('Logstash Pipelines:\n')
                for pipeline in pipelines:
                    print(pipeline)
                sys.exit(ERRORS['UNKNOWN'])
            missing = []
            found = []
            details = []
            for pipeline_name in self.pipelines:
                if pipeline_name in pipelines:
                    found.append(pipeline_name)
                    pipeline = pipelines[pipeline_name]
                    if 'workers' not in pipeline:
                        raise UnknownError('workers field not found for pipeline \'{}\', '.format(pipeline_name) + \
                                           'Logstash may still be initializing' + \
                                           '. If problem persists {}'.format(support_msg_api()))
                    workers = pipeline['workers']
                    dead_letter_queue_enabled = pipeline['dead_letter_queue_enabled']
                    batch_delay = pipeline['batch_delay']
                    batch_size = pipeline['batch_size']
                    detail = '{}: {} workers'.format(pipeline_name, workers)
                    self.check_thresholds(workers)
                    detail += ', DLQ: {}'.format(dead_letter_queue_enabled)
                    if self.get_opt('dead_letter_queue_enabled') and not dead_letter_queue_enabled:
                        self.warning()
                        detail += ' (expected True)'
                    detail += ', batch delay: {}, batch size: {}'.format(batch_delay, batch_size)
                    details.append(detail)
                else:
                    missing.append(pipeline_name)
            pipeline_list_str = ','.join(self.pipelines)
            if missing:
                self.critical()
                self.msg = "Logstash pipeline(s) '{}' MISSING".format(','.join(missing))
                if found:
                    self.msg += ", found: '{}'".format(','.join(found))
            else:
                self.msg = "Logstash pipeline(s) '{}' all exist".format(pipeline_list_str)
                if details:
                    self.msg += ' | ' + '; '.join(details)


if __name__ == '__main__':
    CheckLogstashPipeline().main()

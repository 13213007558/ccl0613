#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2020-01-08 14:55:35 +0000 (Wed, 08 Jan 2020)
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

Nagios Plugin to check AWS EC2 instance states, raising warnings for non-running states

Checks warning thresholds for each status type (aggregates stopped / stopping / shutting-down states)

Uses the Boto python library, read here for the list of ways to configure your AWS credentials:

    https://boto3.amazonaws.com/v1/documentation/api/latest/guide/configuration.html

See also DevOps Python Tools and DevOps Bash Tools repos which have more similar AWS tools

- https://github.com/HariSekhon/DevOps-Python-tools
- https://github.com/HariSekhon/DevOps-Bash-tools

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import logging
import os
import sys
import traceback
from collections import OrderedDict
import boto3
srcdir = os.path.abspath(os.path.dirname(__file__))
libdir = os.path.join(srcdir, 'pylib')
sys.path.append(libdir)
try:
    # pylint: disable=wrong-import-position
    from harisekhon.utils import log, jsonpp
    from harisekhon import NagiosPlugin
except ImportError:
    print(traceback.format_exc(), end='')
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.3.0'


def parse_tag_filters(tags_string):
    """
    Parse a comma-separated 'Key=Value' string into an OrderedDict of tag filters.

    Returns an empty OrderedDict if tags_string is None or empty (ie. no filtering).
    Raises ValueError on a malformed pair (missing '=' or empty key).
    """
    tag_filters = OrderedDict()
    if not tags_string:
        return tag_filters
    for pair in tags_string.split(','):
        pair = pair.strip()
        if not pair:
            continue
        if '=' not in pair:
            raise ValueError("invalid tag filter '{}', expected format Key=Value".format(pair))
        key, value = pair.split('=', 1)
        key = key.strip()
        value = value.strip()
        if not key:
            raise ValueError("invalid tag filter '{}', tag key cannot be empty".format(pair))
        tag_filters[key] = value
    return tag_filters


def instance_matches_tags(instance, tag_filters):
    """
    Return True if the EC2 instance has every Key=Value tag in tag_filters (AND match).

    An empty tag_filters matches every instance. Instances without the required
    tags (or with different values) do not match and must not be counted.
    """
    if not tag_filters:
        return True
    instance_tags = {tag['Key']: tag['Value'] for tag in instance.get('Tags', [])}
    for key, value in tag_filters.items():
        if instance_tags.get(key) != value:
            return False
    return True


def count_instance_statuses(instances_responses, tag_filters):
    """
    Iterate paginated describe_instances responses and count instances by state,
    skipping any instance that does not match tag_filters so unrelated instances
    are excluded from both the counts and the perfdata.

    Returns a tuple of (instance_count, statuses OrderedDict).
    """
    statuses = OrderedDict(
        [
            ('running', 0),
            ('terminated', 0),
            ('stopped', 0),
            ('stopping', 0),
            ('shutting-down', 0),
        ]
    )
    instance_count = 0
    flatten = lambda _: [item for sublist in _ for item in sublist]
    for instances_response in instances_responses:
        if log.isEnabledFor(logging.DEBUG):
            log.debug('\n\n%s', jsonpp(instances_response))
        instances = flatten([_['Instances'] for _ in instances_response['Reservations']])
        for instance in instances:
            if not instance_matches_tags(instance, tag_filters):
                continue
            instance_count += 1
            state = instance['State']['Name']
            statuses[state] = statuses.get(state, 0) + 1
    return instance_count, statuses


class CheckAwsEC2InstanceStates(NagiosPlugin):

    def __init__(self):
        # Python 2.x
        super(CheckAwsEC2InstanceStates, self).__init__()
        # Python 3.x
        # super().__init__()
        self.instance_count = 0
        self.thresholds = {}
        self.tag_filters = OrderedDict()
        self.msg = 'AWS EC2 states msg not defined'
        self.ok()

    def add_options(self):
        self.add_opt('--tags', default=None,
                     help="Only count instances matching these tags, given as comma-separated " +
                          "Key=Value pairs, eg. 'Environment=prod' or 'Environment=prod,Service=api' " +
                          "(an instance must have ALL the given tags to be counted; " +
                          "default: count all instances)")
        self.add_opt('-r', '--max-running', default=None, type=int,
                     help="Max instances in running state (default: None)")
        self.add_opt('-p', '--max-pending', default=0, type=int,
                     help="Max instances in pending state (default: 0)")
        self.add_opt('-s', '--max-stopped', default=0, type=int,
                     help="Max instances in stopped / stopping / shutting-down state (default: 0)")
        self.add_opt('-T', '--max-terminated', default=0, type=int,
                     help="Max instances in terminated state (default: 0)")

    def process_args(self):
        self.no_args()
        try:
            self.tag_filters = parse_tag_filters(self.get_opt('tags'))
        except ValueError as exc:
            self.usage(str(exc))
        self.thresholds = {
            'running': self.get_opt('max_running'),
            'pending': self.get_opt('max_pending'),
            'stopped': self.get_opt('max_stopped'),
            'terminated': self.get_opt('max_terminated'),
        }

    def run(self):
        log.info('testing AWS API call')
        # there isn't really a .ping() type API endpoint so just connect to IAM and list users
        ec2 = boto3.client('ec2')
        #instances = ec2.describe_instances()
        describe_instances = ec2.get_paginator('describe_instances')
        # this might time out if there are a lot of EC2 instances
        self.instance_count, statuses = count_instance_statuses(describe_instances.paginate(), self.tag_filters)
        self.msg = 'AWS EC2 instance total = {}'.format(self.instance_count)
        self.check_statuses(statuses)

    def check_statuses(self, statuses):
        stopped_bundle = ['stopped', 'stopping', 'shutting-down']
        thresholds = self.thresholds
        for status in statuses:
            self.msg += ', {} = {}'.format(status, statuses[status])
            if status in thresholds:
                if thresholds[status] is None:
                    continue
                elif statuses[status] > thresholds[status]:
                    self.msg_warn()
            elif status in stopped_bundle:
                total_stopped = 0
                for _ in stopped_bundle:
                    total_stopped += statuses[_]
                if total_stopped > thresholds['stopped']:
                    self.warning()
            else:
                self.msg_warn()
        self.msg += ' | total={}'.format(self.instance_count)
        for status in statuses:
            self.msg += ' {}={}'.format(status, statuses[status])
            if status in thresholds:
                if thresholds[status] is not None:
                    self.msg += ';{}'.format(thresholds[status])
            elif status in stopped_bundle:
                self.msg += ';{}'.format(thresholds['stopped'])

    def msg_warn(self):
        self.warning()
        self.msg += ' (!)'


if __name__ == '__main__':
    CheckAwsEC2InstanceStates().main()

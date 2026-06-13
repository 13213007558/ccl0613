#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2019-12-13 17:24:40 +0000 (Fri, 13 Dec 2019)
#
#  https://github.com/HariSekhon/DevOps-Python-tools
#
#  License: see accompanying Hari Sekhon LICENSE file
#
#  If you're using my code you're welcome to connect with me on LinkedIn and optionally send me feedback
#  to help improve or steer this or other code I publish
#
#  https://www.linkedin.com/in/HariSekhon
#

"""

Lists all AWS IAM users keys along with their ages, optionally filtering any older than a given number of days

Default output format (human readable, unchanged):

<user>      <status>    <created_date>    (<age> days)

Status is Active or Inactive

For automation / governance pipelines structured output can be selected with --format:

    --format json   # JSON array of objects: {user, status, create_date, age_days}
    --format csv    # CSV with header row: user,status,create_date,age_days

create_date is ISO 8601 in the json/csv formats. The --age day filtering and the
--only-active filtering behave identically regardless of the output format.

Validated compared to xls report download from Trusted Advisor -> Security -> IAM Access Key Rotation

Uses the Boto library, read here for the list of ways to configure your AWS credentials:

    https://boto3.amazonaws.com/v1/documentation/api/latest/guide/configuration.html

This version adds date parsing for finding keys older than a given time for enforcing periodic key rotation policies

See also:

    aws_users_access_key_age.sh - simpler version in the adjacent DevOps Bash Tools repo without age filtering
                                - https://github.com/HariSekhon/DevOps-Bash-tools

Advanced Nagios Plugins (https://github.com/HariSekhon/Nagios-Plugins)

    check_aws_access_keys_age.py
    check_aws_access_keys_disabled.py

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import csv
import datetime
import json
import os
import sys
from math import ceil
import boto3
libdir = os.path.abspath(os.path.join(os.path.dirname(__file__), 'pylib'))
sys.path.append(libdir)
try:
    # pylint: disable=wrong-import-position
    from harisekhon.utils import log, validate_float
    from harisekhon import CLI
except ImportError as _:
    print('module import failed: %s' % _)
    print("Did you remember to build the project by running 'make'?", file=sys.stderr)
    print("Alternatively perhaps you tried to copy this program out without it's adjacent libraries?", file=sys.stderr)
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.4.0'

class AWSUsersAccessKeysAge(CLI):

    def __init__(self):
        super(AWSUsersAccessKeysAge, self).__init__()
        self.age = None
        self.now = None
        self.only_active_keys = False
        self.output_format = 'text'
        self.results = []
        self.timeout_default = 300

    def add_options(self):
        self.add_opt('-a', '--age', help='Return keys older than N days')
        self.add_opt('-o', '--only-active', action='store_true', help='Return only keys with Active status')
        self.add_opt('-f', '--format', default='text', choices=('text', 'json', 'csv'),
                     help='Output format: text (default, human readable), json or csv')

    def process_args(self):
        self.only_active_keys = self.get_opt('only_active')
        self.output_format = self.get_opt('format')
        self.age = self.get_opt('age')
        if self.age:
            validate_float(self.age, 'age')
            self.age = float(self.age)

    def run(self):
        iam = boto3.client('iam')
        user_paginator = iam.get_paginator('list_users')
        self.now = datetime.datetime.utcnow()
        for users_response in user_paginator.paginate():
            for user_item in users_response['Users']:
                username = user_item['UserName']
                key_paginator = iam.get_paginator('list_access_keys')
                for keys_response in key_paginator.paginate(UserName=username):
                    self.process_key(keys_response, username)
        self.output()
        log.info('Completed')

    def process_key(self, keys_response, username):
        #assert not keys_response['IsTruncated']
        for access_key_item in keys_response['AccessKeyMetadata']:
            assert username == access_key_item['UserName']
            status = access_key_item['Status']
            if self.only_active_keys and status != 'Active':
                continue
            create_date = access_key_item['CreateDate']
            # already cast to datetime.datetime with tzinfo
            #create_datetime = datetime.datetime.strptime(create_date, '%Y-%m-%dT%H:%M:%S%z')
            # removing tzinfo for comparison to avoid below error
            # - both areOA UTC and this doesn't make much difference anyway
            # TypeError: can't subtract offset-naive and offset-aware datetimes
            age_timedelta = self.now - create_date.replace(tzinfo=None)
            age_days = int(ceil(age_timedelta.total_seconds() / 86400.0))
            if self.age:
                if age_days < self.age:
                    continue
            self.results.append({
                'user': username,
                'status': status,
                'create_date': create_date,
                'age_days': age_days,
            })

    def output(self):
        if self.output_format == 'json':
            self.output_json()
        elif self.output_format == 'csv':
            self.output_csv()
        else:
            self.output_text()

    def output_text(self):
        for record in self.results:
            print('{user:20}\t{status:8}\t{date}\t({days:>3} days)'.format(
                user=record['user'],
                status=record['status'],
                date=record['create_date'],
                days=record['age_days']))

    def output_json(self):
        print(json.dumps([
            {
                'user': record['user'],
                'status': record['status'],
                'create_date': record['create_date'].isoformat(),
                'age_days': record['age_days'],
            }
            for record in self.results
        ], indent=2))

    def output_csv(self):
        writer = csv.writer(sys.stdout)
        writer.writerow(['user', 'status', 'create_date', 'age_days'])
        for record in self.results:
            writer.writerow([
                record['user'],
                record['status'],
                record['create_date'].isoformat(),
                record['age_days'],
            ])


if __name__ == '__main__':
    AWSUsersAccessKeysAge().main()

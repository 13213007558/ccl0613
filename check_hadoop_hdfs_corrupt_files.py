#!/usr/bin/env python3
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2017-09-06 16:33:17 +0200 (Wed, 06 Sep 2017)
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

Nagios Plugin to check for corrupt HDFS files via NameNode JMX

Outputs the number of corrupt files.

Use --max-samples N to also include up to N corrupt file paths in the output (with a count of any omitted),
which saves having to log in to the NameNode to find out which files are affected. Defaults to 0 (count only)
to keep the alert output short.

Use double verbose mode -vv to output the full file list

Tested on HDP 2.6.1 and Apache Hadoop 2.3, 2.4, 2.5, 2.6, 2.7, 2.8

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import json
import os
import sys
import traceback
srcdir = os.path.abspath(os.path.dirname(__file__))
libdir = os.path.join(srcdir, 'pylib')
sys.path.append(libdir)
try:
    # pylint: disable=wrong-import-position
    from harisekhon.utils import log, plural, validate_int
    from harisekhon.utils import UnknownError, support_msg_api
    from harisekhon import RestNagiosPlugin
except ImportError:
    print(traceback.format_exc(), end='')
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.2'


# pylint: disable=too-few-public-methods
class CheckHadoopHDFSCorruptFiles(RestNagiosPlugin):

    def __init__(self):
        # Python 2.x
        super(CheckHadoopHDFSCorruptFiles, self).__init__()
        # Python 3.x
        # super().__init__()
        self.name = ['Hadoop NameNode', 'Hadoop']
        self.path = '/jmx?qry=Hadoop:service=NameNode,name=NameNodeInfo'
        self.default_port = 50070
        self.json = True
        self.auth = False
        self.msg = 'Message Not Defined'
        self.max_samples = 0

    def add_options(self):
        super(CheckHadoopHDFSCorruptFiles, self).add_options()
        self.add_opt('--max-samples', default=0,
                     help='Max number of corrupt file paths to include as samples in the plugin output. ' +
                     'Any beyond this are reported as a count of omitted files to keep the output short ' +
                     '(default: 0, ie. output the corrupt file count only)')

    def process_options(self):
        super(CheckHadoopHDFSCorruptFiles, self).process_options()
        self.max_samples = self.get_opt('max_samples')
        validate_int(self.max_samples, 'max samples', 0, None)
        self.max_samples = int(self.max_samples)

    def parse_json(self, json_data):
        log.info('parsing response')
        try:
            data = json_data['beans'][0]
            corrupt_files = data['CorruptFiles']
            corrupt_files_data = json.loads(corrupt_files)
            num_corrupt_files = len(corrupt_files_data)
            for filename in corrupt_files_data:
                log.info('corrupt file: %s', filename)
            self.msg = 'HDFS has {0} corrupt file{1}'.format(num_corrupt_files, plural(num_corrupt_files))
            self.msg += self.format_corrupt_file_samples(corrupt_files_data, self.max_samples)
            if num_corrupt_files > 0:
                self.critical()
            self.msg += ' | hdfs_corrupt_files={0}'.format(num_corrupt_files)
        except KeyError as _:
            raise UnknownError("failed to parse json returned by NameNode at '{0}:{1}': {2}. {3}"\
                               .format(self.host, self.port, _, support_msg_api()))
        except ValueError as _:
            raise UnknownError("invalid json returned for CorruptFiles by Namenode '{0}:{1}': {2}"\
                               .format(self.host, self.port, _))

    @staticmethod
    def format_corrupt_file_samples(corrupt_files, max_samples):
        # keep the default output short - only include sample paths when explicitly requested
        if max_samples < 1 or not corrupt_files:
            return ''
        total = len(corrupt_files)
        sample = list(corrupt_files[:max_samples])
        omitted = total - len(sample)
        msg = ' [{0} sample corrupt file{1}: {2}'.format(len(sample), plural(len(sample)), ', '.join(sample))
        if omitted > 0:
            msg += ', {0} more omitted'.format(omitted)
        msg += ']'
        return msg


if __name__ == '__main__':
    CheckHadoopHDFSCorruptFiles().main()

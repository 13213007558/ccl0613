#!/usr/bin/env python3
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2019-11-26 10:08:52 +0000 (Tue, 26 Nov 2019)
#
#  https://github.com/HariSekhon/DevOps-Python-tools
#
#  License: see accompanying Hari Sekhon LICENSE file
#
#  If you're using my code you're welcome to connect with me on LinkedIn
#  and optionally send me feedback to help steer this or other code I publish
#
#  https://www.linkedin.com/in/HariSekhon
#

"""

Connect to HiveServer2 and print one or more DDL metadata fields (eg. 'Location',
'InputFormat', 'SerDe') for each table in each database, or only those matching
given db / table regexes.

You may pass --field multiple times and/or use comma-separated values to extract
several fields in a single scan, avoiding repeated full-table iterations.

Examples (fields are case sensitive regex and return N/A without match):

./hive_tables_metadata.py --field Location ...
./hive_tables_metadata.py --field SerDe ...
./hive_tables_metadata.py --field Location --field InputFormat --field SerDe ...
./hive_tables_metadata.py --field Location,InputFormat,SerDe ...

Tested on Hive 1.1.0 on CDH 5.10, 5.16 with Kerberos and SSL

Due to a thrift / impyla bug this needs exactly thrift==0.9.3, see

https://github.com/cloudera/impyla/issues/286

If you get an error like this:

ERROR:impala.hiveserver2:Failed to open transport (tries_left=1)
...
TTransportException: TSocket read 0 bytes

then check your --kerberos and --ssl settings match the cluster's settings
(Thrift and Kerberos have the worst error messages ever)

"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function
from __future__ import unicode_literals

import os
import re
import sys
srcdir = os.path.abspath(os.path.dirname(__file__))
pylib = os.path.join(srcdir, 'pylib')
sys.path.append(pylib)
try:
    # pylint: disable=wrong-import-position
    from harisekhon.utils import log, validate_regex
    from hive_foreach_table import HiveForEachTable
except ImportError as _:
    print('module import failed: %s' % _, file=sys.stderr)
    print("Did you remember to build the project by running 'make'?", file=sys.stderr)
    print("Alternatively perhaps you tried to copy this program out without it's adjacent libraries?", file=sys.stderr)
    sys.exit(4)

__author__ = 'Hari Sekhon'
__version__ = '0.6.0'


class HiveTablesMetadata(HiveForEachTable):

    def __init__(self):
        # Python 2.x
        super(HiveTablesMetadata, self).__init__()
        # Python 3.x
        # super().__init__()
        self.query = 'describe formatted {table}'
        # list of raw field strings (populated from --field); may be None for
        # backward-compat when a subclass pre-sets self.field as a single regex
        self.fields = None
        # compiled list of (raw_label, regex) tuples - built in process_options()
        self._field_regexes = None
        # legacy single-field attribute kept for backward compatibility
        self.field = None

    def add_options(self):
        # Python 2.x
        super(HiveTablesMetadata, self).add_options()
        # Python 3.x
        # super().__init__()
        if self.fields is None and self.field is None:
            self.add_opt('-f', '--field', action='append',
                         help='Table DDL metadata field(s) to return for each table (required).'
                              ' May be given multiple times and/or as comma-separated values.'
                              ' eg. --field Location --field InputFormat,SerDe')

    def process_options(self):
        # Python 2.x
        super(HiveTablesMetadata, self).process_options()
        # Python 3.x
        # super().__init__()
        # Accept either pre-set self.fields list, or legacy single self.field, or CLI --field
        if self.fields is None:
            if self.field is not None:
                # backward compat: subclass or caller already set a single field regex
                self.fields = [self.field if isinstance(self.field, str) else self.field.pattern]
            else:
                self.fields = self.get_opt('field')
        if not self.fields:
            self.usage('--field not specified')
        # expand comma-separated values within each entry
        expanded = []
        for f in self.fields:
            for part in f.split(','):
                part = part.strip()
                if part:
                    expanded.append(part)
        if not expanded:
            self.usage('--field not specified')
        self._field_regexes = []
        for f in expanded:
            validate_regex(f, 'field')
            self._field_regexes.append((f, re.compile(f)))
        # keep legacy self.field pointing at first regex for any external callers
        self.field = self._field_regexes[0][1]

    # discard last param query and construct our own based on the table DDL of cols
    def execute(self, conn, database, table, query):
        log.info("describing table '%s.%s'", database, table)
        results = ['N/A'] * len(self._field_regexes)
        matched = 0
        total = len(self._field_regexes)
        with conn.cursor() as table_cursor:
            # doesn't support parameterized query quoting from dbapi spec
            #table_cursor.execute('use %(database)s', {'database': database})
            #table_cursor.execute('describe %(table)s', {'table': table})
            table_cursor.execute('use `{}`'.format(database))
            table_cursor.execute(query.format(table=table))
            for row in table_cursor:
                label = row[0]
                if label is None:
                    continue
                for idx, (_, regex) in enumerate(self._field_regexes):
                    if results[idx] == 'N/A' and regex.search(label):
                        results[idx] = row[1]
                        matched += 1
                if matched == total:
                    break
        parts = [database + '.' + table] + results
        print('\t'.join(str(p) for p in parts))


if __name__ == '__main__':
    HiveTablesMetadata().main()

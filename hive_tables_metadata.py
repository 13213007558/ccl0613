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

Connect to HiveServer2 and print the first matching DDL metadata field(s) (eg. 'Location')
for each table in each database, or only those matching given db / table regexes

Specify --field more than once to extract several fields in a single table scan.
The values are printed tab separated in the order the fields are given, which is much
faster than re-scanning every table once per field when inventorying thousands of tables.

Examples (fields are case sensitive regex and return N/A without match):

# single field (output: db.table<tab>location)
./hive_tables_metadata.py --field Location ...

# multiple fields in one scan (output: db.table<tab>location<tab>inputformat<tab>serde)
./hive_tables_metadata.py --field Location --field InputFormat --field SerDe ...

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
        self.field = None

    def add_options(self):
        # Python 2.x
        super(HiveTablesMetadata, self).add_options()
        # Python 3.x
        # super().__init__()
        if self.field is None:
            self.add_opt('-f', '--field', action='append',
                         help='Table DDL metadata field to return for each table (required). ' +
                         'Specify more than once to return several fields in a single table scan ' +
                         '(values are printed tab separated in the given order). ' +
                         'Each field is a case sensitive regex, eg. --field Location --field SerDe')

    def process_options(self):
        # Python 2.x
        super(HiveTablesMetadata, self).process_options()
        # Python 3.x
        # super().__init__()
        if self.field is None:
            self.field = self.get_opt('field')
        if not self.field:
            self.usage('--field not specified')
        self.field = self._compile_fields(self.field)

    @staticmethod
    def _compile_fields(fields):
        # a subclass may pre-set a single field as a plain string instead of a list
        if not isinstance(fields, list):
            fields = [fields]
        for field in fields:
            validate_regex(field, 'field')
        return [re.compile(field) for field in fields]

    # discard last param query and construct our own based on the table DDL of cols
    def execute(self, conn, database, table, query):
        log.info("describing table '%s.%s'", database, table)
        fields = ['N/A'] * len(self.field)
        found = [False] * len(self.field)
        with conn.cursor() as table_cursor:
            # doesn't support parameterized query quoting from dbapi spec
            #table_cursor.execute('use %(database)s', {'database': database})
            #table_cursor.execute('describe %(table)s', {'table': table})
            table_cursor.execute('use `{}`'.format(database))
            table_cursor.execute(query.format(table=table))
            for row in table_cursor:
                for index, field_regex in enumerate(self.field):
                    if not found[index] and field_regex.search(row[0]):
                        fields[index] = row[1]
                        found[index] = True
                # stop scanning the DDL early once every requested field is found
                if all(found):
                    break
        print('{db}.{table}\t{fields}'.format(db=database,
                                              table=table,
                                              fields='\t'.join(str(field) for field in fields)))


if __name__ == '__main__':
    HiveTablesMetadata().main()

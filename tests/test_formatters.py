# Copyright 2013-2016 MongoDB, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import datetime
import re
import sys
import uuid

import bson

sys.path[0:0] = [""]  # noqa

from mongo_connector.doc_managers.formatters import (
    DefaultDocumentFormatter,
    DocumentFlattener,
)
from tests import unittest


class TestFormatters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Some test values to use
        cls.bin1 = bson.Binary(b"\x00hello\x00", 0)
        cls.bin2 = b"\x00hello\x00"
        cls.xuuid = uuid.uuid4()
        cls.oid = bson.ObjectId()
        cls.regex = re.compile("hello", re.VERBOSE | re.MULTILINE)
        cls.lst = [cls.regex, cls.bin1, cls.bin2, cls.xuuid, cls.oid]
        cls.date = datetime.datetime.now()
        cls.doc = {
            "r": cls.regex,
            "b1": cls.bin1,
            "b2": cls.bin2,
            "uuid": cls.xuuid,
            "oid": cls.oid,
            "d": cls.date,
        }
        cls.doc_nested = {"doc": cls.doc}
        cls.doc_list = {"list": [cls.doc, cls.doc_nested, cls.lst]}

    def test_types(self):
        trans = DefaultDocumentFormatter().transform_value

        # regex
        _, patt, flags = trans(self.regex).rsplit("/")
        self.assertIn("x", flags)
        self.assertIn("m", flags)
        self.assertNotIn("l", flags)
        self.assertEqual(patt, "hello")

        # binary
        self.assertEqual(trans(self.bin1), "AGhlbGxvAA==")
        self.assertEqual(trans(self.bin2), "AGhlbGxvAA==")

        # datetime
        self.assertEqual(trans(self.date), self.date)

        # UUID
        self.assertEqual(trans(self.xuuid), self.xuuid.hex)

        # Other type
        self.assertEqual(trans(self.oid), str(self.oid))

        # Compound types
        transformed = trans(self.doc)
        for k, v in self.doc.items():
            self.assertEqual(trans(v), transformed[k])
        for el1, el2 in zip(self.lst, map(trans, self.lst)):
            self.assertEqual(trans(el1), el2)

        # Infinity/NaN
        self.assertRaises(ValueError, trans, float("inf"))
        self.assertRaises(ValueError, trans, float("nan"))

    def test_regex_with_slash(self):
        """Patterns containing '/' must be escaped so the target can parse."""
        trans = DefaultDocumentFormatter().transform_value
        regex = re.compile(r"foo/bar", re.IGNORECASE)
        result = trans(regex)
        self.assertIn(r"\/", result)
        self.assertTrue(result.startswith("/"))
        # Flags should include 'i' (and 'u' on Python 3 where UNICODE is default)
        flags_part = result.rsplit("/", 1)[-1]
        self.assertIn("i", flags_part)

    def test_regex_with_newline(self):
        """Patterns containing newlines must be escaped."""
        trans = DefaultDocumentFormatter().transform_value
        regex = re.compile("foo\nbar", re.MULTILINE)
        result = trans(regex)
        # The literal newline must be escaped as \n
        self.assertIn("\\n", result)
        self.assertNotIn("\n", result)
        flags_part = result.rsplit("/", 1)[-1]
        self.assertIn("m", flags_part)

    def test_regex_with_carriage_return(self):
        """Patterns containing \\r must be escaped."""
        trans = DefaultDocumentFormatter().transform_value
        regex = re.compile("foo\rbar")
        result = trans(regex)
        self.assertIn("\\r", result)
        self.assertNotIn("\r", result)

    def test_regex_with_backslash(self):
        """Literal backslashes in pattern must be escaped."""
        trans = DefaultDocumentFormatter().transform_value
        # pattern contains a single literal backslash
        regex = re.compile("foo\\\\bar")
        result = trans(regex)
        # The backslash in the pattern should be escaped
        self.assertIn("\\\\", result)

    def test_regex_combined_special_chars(self):
        """Pattern with multiple special chars all escaped together."""
        trans = DefaultDocumentFormatter().transform_value
        regex = re.compile("a/b\\\\c\nd", re.IGNORECASE | re.MULTILINE)
        result = trans(regex)
        # forward slash escaped
        self.assertIn("\\/", result)
        # backslash escaped
        self.assertIn("\\\\", result)
        # newline escaped
        self.assertIn("\\n", result)
        # No raw newline or raw slash (beyond the delimiters)
        self.assertNotIn("\n", result)
        flags_part = result.rsplit("/", 1)[-1]
        self.assertIn("i", flags_part)
        self.assertIn("m", flags_part)

    def test_default_formatter(self):
        formatter = DefaultDocumentFormatter()

        def check_format(document):
            transformed = dict(
                (k, formatter.transform_value(v)) for k, v in document.items()
            )
            self.assertEqual(transformed, formatter.format_document(document))

        # Flat
        check_format(self.doc)

        # Nested
        check_format(self.doc_nested)

        # With a list
        check_format(self.doc_list)

    def test_flattener(self):
        formatter = DocumentFlattener()

        # Flat already
        transformed = dict(
            (k, formatter.transform_value(v)) for k, v in self.doc.items()
        )
        self.assertEqual(transformed, formatter.format_document(self.doc))

        # Nested
        transformed2 = formatter.format_document(self.doc_nested)
        constructed = dict(
            ("doc.%s" % k, formatter.transform_value(v)) for k, v in self.doc.items()
        )
        self.assertEqual(transformed2, constructed)

        # With a list
        constructed1 = dict(
            ("list.0.%s" % k, formatter.transform_value(v)) for k, v in self.doc.items()
        )
        constructed2 = dict(("list.1.%s" % k, v) for k, v in transformed2.items())
        constructed3 = dict(
            ("list.2.%d" % i, formatter.transform_value(v))
            for i, v in enumerate(self.lst)
        )
        constructed1.update(constructed2)
        constructed1.update(constructed3)
        self.assertEqual(formatter.format_document(self.doc_list), constructed1)


if __name__ == "__main__":
    unittest.main()

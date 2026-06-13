# Copyright 2013-2014 MongoDB, Inc.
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

"""Tests methods in util.py
"""
import sys

from bson import timestamp
from pymongo import errors

sys.path[0:0] = [""]  # noqa

from mongo_connector.util import (
    bson_ts_to_long,
    long_to_bson_ts,
    retry_until_ok,
    list_database_names,
    list_collection_names,
    estimated_count,
)
from tests import unittest


def err_func(first_error):
    """Helper function for retry_until_ok test
    """
    err_func.counter += 1
    if err_func.counter == 3:
        return True
    elif err_func.counter == 2:
        raise TypeError
    else:
        raise first_error


err_func.counter = 0


class TestUtil(unittest.TestCase):
    """ Tests the utils
    """

    def setUp(self):
        err_func.counter = 0

    def test_bson_ts_to_long(self):
        """Test bson_ts_to_long and long_to_bson_ts
        """

        tstamp = timestamp.Timestamp(0x12345678, 0x90ABCDEF)

        self.assertEqual(0x1234567890ABCDEF, bson_ts_to_long(tstamp))
        self.assertEqual(long_to_bson_ts(0x1234567890ABCDEF), tstamp)

    def test_retry_until_ok(self):
        """Test retry_until_ok
        """
        self.assertTrue(retry_until_ok(err_func, errors.ConnectionFailure()))
        self.assertEqual(err_func.counter, 3)

    def test_retry_until_ok_operation_failure(self):
        """Test retry_until_ok retries on PyMongo OperationFailure.
        """
        self.assertTrue(retry_until_ok(err_func, errors.OperationFailure("")))
        self.assertEqual(err_func.counter, 3)

    def test_retry_until_ok_authorization(self):
        """Test retry_until_ok does not mask authorization failures.
        """
        with self.assertRaises(errors.OperationFailure):
            retry_until_ok(err_func, errors.OperationFailure("", 13, None))
        self.assertEqual(err_func.counter, 1)

    def test_retry_until_ok_authorization_mongodb_24(self):
        """Test retry_until_ok does not mask authorization failures in
        MongoDB 2.4.
        """
        with self.assertRaises(errors.OperationFailure):
            retry_until_ok(
                err_func,
                errors.OperationFailure("", details={"errmsg": "unauthorized"}),
            )
        self.assertEqual(err_func.counter, 1)

    def test_retry_until_ok_runtime_error(self):
        """Test retry_until_ok does not mask RuntimeErrors.
        """
        with self.assertRaises(RuntimeError):
            retry_until_ok(err_func, RuntimeError)
        self.assertEqual(err_func.counter, 1)


class _OnlyNewAPI(object):
    """Simulates a PyMongo >= 4.0 object exposing only the modern methods."""

    def list_database_names(self):
        return ["new_db"]

    def list_collection_names(self):
        return ["coll", "system.indexes"]

    def estimated_document_count(self):
        return 7


class _OnlyOldAPI(object):
    """Simulates a PyMongo 3.0-3.6 object exposing only the legacy methods."""

    def __init__(self):
        self.collection_names_flag = None

    def database_names(self):
        return ["old_db"]

    def collection_names(self, include_system_collections=True):
        self.collection_names_flag = include_system_collections
        names = ["coll", "system.indexes"]
        if not include_system_collections:
            names = [n for n in names if not n.startswith("system.")]
        return names

    def count(self):
        return 3


class _BothAPIs(object):
    """Simulates PyMongo 3.7-3.x where old and new methods coexist."""

    def list_database_names(self):
        return ["new_db"]

    def database_names(self):
        return ["old_db"]

    def list_collection_names(self):
        return ["new_coll"]

    def collection_names(self, include_system_collections=True):
        return ["old_coll"]

    def estimated_document_count(self):
        return 7

    def count(self):
        return 3


class TestPymongoCompat(unittest.TestCase):
    """Tests the PyMongo new/old API compatibility helpers.

    These guard the collection-dump path against PyMongo 4.0, which removed
    ``database_names``/``collection_names``/``count``, while still supporting
    the legacy PyMongo 3.0-3.6 drivers that lack the modern replacements.
    """

    def test_list_database_names_new(self):
        self.assertEqual(list_database_names(_OnlyNewAPI()), ["new_db"])

    def test_list_database_names_old(self):
        self.assertEqual(list_database_names(_OnlyOldAPI()), ["old_db"])

    def test_list_database_names_prefers_new(self):
        self.assertEqual(list_database_names(_BothAPIs()), ["new_db"])

    def test_list_collection_names_new(self):
        self.assertEqual(
            list_collection_names(_OnlyNewAPI()), ["coll", "system.indexes"]
        )

    def test_list_collection_names_new_excludes_system(self):
        self.assertEqual(
            list_collection_names(_OnlyNewAPI(), include_system_collections=False),
            ["coll"],
        )

    def test_list_collection_names_old(self):
        self.assertEqual(
            list_collection_names(_OnlyOldAPI()), ["coll", "system.indexes"]
        )

    def test_list_collection_names_old_forwards_flag(self):
        fake = _OnlyOldAPI()
        self.assertEqual(
            list_collection_names(fake, include_system_collections=False), ["coll"]
        )
        self.assertFalse(fake.collection_names_flag)

    def test_list_collection_names_prefers_new(self):
        self.assertEqual(list_collection_names(_BothAPIs()), ["new_coll"])

    def test_estimated_count_new(self):
        self.assertEqual(estimated_count(_OnlyNewAPI()), 7)

    def test_estimated_count_old(self):
        self.assertEqual(estimated_count(_OnlyOldAPI()), 3)

    def test_estimated_count_prefers_new(self):
        self.assertEqual(estimated_count(_BothAPIs()), 7)


if __name__ == "__main__":

    unittest.main()

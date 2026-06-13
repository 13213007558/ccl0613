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
    estimated_document_count,
    count_documents,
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


class _NewStyleClient:
    """Simulates PyMongo >= 3.6 client with list_database_names()."""

    def list_database_names(self):
        return ["admin", "local", "test"]


class _OldStyleClient:
    """Simulates PyMongo < 3.6 client with database_names()."""

    def database_names(self):
        return ["admin", "local", "test"]


class _NewStyleDatabase:
    """Simulates PyMongo >= 3.7 database with list_collection_names()."""

    def list_collection_names(self):
        return ["users", "posts", "system.profile", "system.version"]


class _OldStyleDatabase:
    """Simulates PyMongo < 3.7 database with collection_names()."""

    def collection_names(self, include_system_collections=True):
        names = ["users", "posts", "system.profile", "system.version"]
        if not include_system_collections:
            names = [n for n in names if not n.startswith("system.")]
        return names


class _NewStyleCollection:
    """Simulates PyMongo >= 3.7 collection."""

    def __init__(self, docs=None):
        self._docs = docs or []

    def estimated_document_count(self):
        return len(self._docs)

    def count_documents(self, query):
        # Simplified: only supports empty query
        if query == {}:
            return len(self._docs)
        return sum(1 for d in self._docs if all(d.get(k) == v for k, v in query.items()))


class _OldStyleCollection:
    """Simulates PyMongo < 3.7 collection."""

    def __init__(self, docs=None):
        self._docs = docs or []

    def count(self):
        return len(self._docs)

    def find(self, query=None):
        class _Cursor:
            def __init__(self, docs, query):
                if query:
                    self._docs = [d for d in docs if all(d.get(k) == v for k, v in query.items())]
                else:
                    self._docs = docs

            def count(self):
                return len(self._docs)

        return _Cursor(self._docs, query)


class TestPyMongoCompat(unittest.TestCase):
    """Tests for the PyMongo compatibility helpers."""

    def test_list_database_names_new(self):
        """list_database_names uses list_database_names() on new PyMongo."""
        client = _NewStyleClient()
        self.assertEqual(list_database_names(client), ["admin", "local", "test"])

    def test_list_database_names_old(self):
        """list_database_names falls back to database_names() on old PyMongo."""
        client = _OldStyleClient()
        self.assertEqual(list_database_names(client), ["admin", "local", "test"])

    def test_list_collection_names_new(self):
        """list_collection_names uses list_collection_names() on new PyMongo."""
        db = _NewStyleDatabase()
        result = list_collection_names(db)
        # system.* collections should be filtered out by default
        self.assertNotIn("system.profile", result)
        self.assertNotIn("system.version", result)
        self.assertIn("users", result)
        self.assertIn("posts", result)

    def test_list_collection_names_new_include_system(self):
        """list_collection_names can include system collections."""
        db = _NewStyleDatabase()
        result = list_collection_names(db, include_system_collections=True)
        self.assertIn("system.profile", result)
        self.assertIn("system.version", result)

    def test_list_collection_names_old(self):
        """list_collection_names falls back to collection_names() on old PyMongo."""
        db = _OldStyleDatabase()
        result = list_collection_names(db)
        self.assertNotIn("system.profile", result)
        self.assertIn("users", result)

    def test_list_collection_names_old_include_system(self):
        """list_collection_names passes include_system_collections to old API."""
        db = _OldStyleDatabase()
        result = list_collection_names(db, include_system_collections=True)
        self.assertIn("system.profile", result)

    def test_estimated_document_count_new(self):
        """estimated_document_count uses new API when available."""
        coll = _NewStyleCollection([{"a": 1}, {"a": 2}, {"a": 3}])
        self.assertEqual(estimated_document_count(coll), 3)

    def test_estimated_document_count_old(self):
        """estimated_document_count falls back to count() on old PyMongo."""
        coll = _OldStyleCollection([{"a": 1}, {"a": 2}, {"a": 3}])
        self.assertEqual(estimated_document_count(coll), 3)

    def test_count_documents_new(self):
        """count_documents uses new API when available."""
        coll = _NewStyleCollection([{"a": 1}, {"a": 2}, {"a": 1}])
        self.assertEqual(count_documents(coll, {"a": 1}), 2)
        self.assertEqual(count_documents(coll, {}), 3)

    def test_count_documents_old(self):
        """count_documents falls back to find().count() on old PyMongo."""
        coll = _OldStyleCollection([{"a": 1}, {"a": 2}, {"a": 1}])
        self.assertEqual(count_documents(coll, {"a": 1}), 2)
        self.assertEqual(count_documents(coll, {}), 3)


if __name__ == "__main__":

    unittest.main()

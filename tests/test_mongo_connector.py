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

"""Tests methods for mongo_connector
"""

import json
import os
import sys

from bson.timestamp import Timestamp

sys.path[0:0] = [""]  # noqa

from mongo_connector.connector import Connector, get_mininum_mongodb_version
from mongo_connector.test_utils import (
    ReplicaSetSingle,
    connector_opts,
    assert_soon,
    db_user,
    db_password,
)
from mongo_connector.util import long_to_bson_ts
from mongo_connector.version import Version

from tests import unittest, SkipTest
try:
    from unittest import mock
except ImportError:
    import mock


class TestCopyUriOptions(unittest.TestCase):
    """Unit tests for Connector.copy_uri_options and related helpers."""

    def test_plain_host_no_options(self):
        """Plain host:port without options or credentials."""
        self.assertEqual(
            Connector.copy_uri_options("a:123,[::1]:321", "host:27017"),
            "mongodb://a:123,[::1]:321",
        )

    def test_uri_options_preserved(self):
        """Query-string options are carried over to the new hosts."""
        uri = "mongodb://host:27017/db?maxPoolSize=1234&w=2"
        result = Connector.copy_uri_options("a:123,[::1]:321", uri)
        self.assertIn("maxPoolSize=1234", result)
        self.assertIn("w=2", result)
        self.assertTrue(result.startswith("mongodb://a:123,[::1]:321"))

    def test_credentials_preserved(self):
        """Username and password in the URI survive the host rewrite."""
        uri = "mongodb://admin:s3cret@mongos:27017/?authSource=admin"
        result = Connector.copy_uri_options("shard1:27018,shard2:27018", uri)
        self.assertTrue(
            result.startswith("mongodb://admin:s3cret@shard1:27018,shard2:27018"),
            "Expected credentials in URI, got: %s" % result,
        )
        self.assertIn("authSource=admin", result)

    def test_credentials_with_special_chars(self):
        """Special characters in user/password are percent-encoded."""
        uri = "mongodb://user%40domain:p%40ss%3Aw0rd@host:27017/?authSource=admin"
        result = Connector.copy_uri_options("shard:27018", uri)
        self.assertIn("user%40domain", result)
        self.assertIn("p%40ss%3Aw0rd", result)
        self.assertIn("authSource=admin", result)
        self.assertTrue(result.startswith("mongodb://"))

    def test_auth_source_in_database_path(self):
        """authSource encoded via the database path segment."""
        uri = "mongodb://user:pass@host:27017/myauthdb"
        result = Connector.copy_uri_options("shard:27018", uri)
        self.assertIn("user:pass@", result)
        self.assertIn("/myauthdb", result)

    def test_no_credentials_with_options(self):
        """URI without credentials but with query options."""
        uri = "mongodb://mongos:27017/?readPreference=primaryPreferred"
        result = Connector.copy_uri_options("shard:27018", uri)
        self.assertNotIn("@", result)
        self.assertIn("readPreference=primaryPreferred", result)
        self.assertTrue(result.startswith("mongodb://shard:27018"))


class TestRedactUri(unittest.TestCase):
    """Unit tests for Connector._redact_uri."""

    def test_redacts_password(self):
        uri = "mongodb://admin:sup3rsecret@host:27017/?authSource=admin"
        redacted = Connector._redact_uri(uri)
        self.assertNotIn("sup3rsecret", redacted)
        self.assertIn("admin:*****@", redacted)
        self.assertIn("host:27017", redacted)
        self.assertIn("authSource=admin", redacted)

    def test_redacts_percent_encoded_password(self):
        uri = "mongodb://user:p%40ss%3Aw0rd@host:27017/"
        redacted = Connector._redact_uri(uri)
        self.assertNotIn("p%40ss%3Aw0rd", redacted)
        self.assertNotIn("p@ss:w0rd", redacted)
        self.assertIn("*****", redacted)

    def test_no_credentials_unchanged(self):
        uri = "mongodb://host:27017/?replicaSet=rs0"
        self.assertEqual(Connector._redact_uri(uri), uri)

    def test_plain_host_unchanged(self):
        uri = "host:27017"
        self.assertEqual(Connector._redact_uri(uri), uri)

    def test_username_without_password(self):
        uri = "mongodb://admin@host:27017/"
        redacted = Connector._redact_uri(uri)
        self.assertIn("admin", redacted)
        self.assertNotIn("*****", redacted)


class TestParseMongodbUri(unittest.TestCase):
    """Unit tests for Connector._parse_mongodb_uri."""

    def test_full_uri(self):
        parsed = Connector._parse_mongodb_uri(
            "mongodb://admin:secret@host:27017/?authSource=admin&replicaSet=rs0"
        )
        self.assertEqual(parsed["username"], "admin")
        self.assertEqual(parsed["password"], "secret")
        self.assertEqual(parsed["options"].get("authSource"), "admin")
        self.assertEqual(parsed["options"].get("replicaSet"), "rs0")

    def test_uri_with_database(self):
        parsed = Connector._parse_mongodb_uri(
            "mongodb://user:pass@host:27017/mydb"
        )
        self.assertEqual(parsed["username"], "user")
        self.assertEqual(parsed["password"], "pass")
        self.assertEqual(parsed["database"], "mydb")

    def test_plain_host(self):
        parsed = Connector._parse_mongodb_uri("host:27017")
        self.assertIsNone(parsed["username"])
        self.assertIsNone(parsed["password"])
        self.assertEqual(parsed["options"], {})

    def test_uri_no_credentials(self):
        parsed = Connector._parse_mongodb_uri("mongodb://host:27017/?w=2")
        self.assertIsNone(parsed["username"])
        self.assertIsNone(parsed["password"])
        self.assertEqual(parsed["options"].get("w"), 2)


class TestCreateAuthedClient(unittest.TestCase):
    """Unit tests for Connector.create_authed_client auth delegation."""

    @mock.patch("mongo_connector.connector.MongoClient")
    def test_uri_auth_skips_manual_authenticate(self, mock_client_cls):
        """When the URI carries credentials, manual authenticate() is skipped."""
        mock_client = mock.MagicMock()
        mock_client_cls.return_value = mock_client

        conn = Connector(
            mongo_address="mongodb://admin:secret@host:27017/?authSource=admin"
        )
        conn.create_authed_client()

        mock_client_cls.assert_called_once()
        # The (deprecated) manual authenticate must NOT be called.
        mock_client.__getitem__.assert_not_called()

    @mock.patch("mongo_connector.connector.MongoClient")
    def test_manual_auth_when_cli_flags_set(self, mock_client_cls):
        """With -a/-p flags and no URI credentials, manual authenticate() runs."""
        mock_client = mock.MagicMock()
        mock_client_cls.return_value = mock_client

        conn = Connector(
            mongo_address="mongodb://host:27017",
            auth_username="admin",
            auth_key="secret",
        )
        conn.create_authed_client()

        mock_client.__getitem__.assert_called_once_with("admin")
        mock_client.__getitem__.return_value.authenticate.assert_called_once_with(
            "admin", "secret"
        )

    @mock.patch("mongo_connector.connector.MongoClient")
    def test_shard_client_gets_uri_credentials(self, mock_client_cls):
        """Shard connections created via copy_uri_options carry credentials."""
        mock_client = mock.MagicMock()
        mock_client_cls.return_value = mock_client

        conn = Connector(
            mongo_address="mongodb://admin:secret@mongos:27017/?authSource=admin"
        )
        conn.create_authed_client(hosts="shard1:27018,shard2:27018")

        # The URI passed to MongoClient must contain credentials.
        call_args = mock_client_cls.call_args
        new_uri = call_args[0][0] if call_args[0] else call_args[1].get("host")
        self.assertIn("admin:secret@", new_uri)
        self.assertIn("authSource=admin", new_uri)
        # No manual authenticate.
        mock_client.__getitem__.assert_not_called()

    @mock.patch("mongo_connector.connector.MongoClient")
    def test_no_auth_at_all(self, mock_client_cls):
        """With no credentials anywhere, no authentication is attempted."""
        mock_client = mock.MagicMock()
        mock_client_cls.return_value = mock_client

        conn = Connector(mongo_address="host:27017")
        conn.create_authed_client()

        mock_client.__getitem__.assert_not_called()


class TestMongoConnector(unittest.TestCase):
    """ Test Class for the Mongo Connector
    """

    @classmethod
    def setUpClass(cls):
        """ Initializes the cluster
        """
        try:
            os.unlink("oplog.timestamp")
        except OSError:
            pass
        open("oplog.timestamp", "w").close()
        cls.repl_set = ReplicaSetSingle().start()

    @classmethod
    def tearDownClass(cls):
        """ Kills cluster instance
        """
        cls.repl_set.stop()

    def test_connector(self):
        """Test whether the connector initiates properly
        """
        conn = Connector(mongo_address=self.repl_set.uri, **connector_opts)
        conn.start()
        assert_soon(lambda: bool(conn.shard_set))

        # Make sure get_mininum_mongodb_version returns the current version.
        self.assertEqual(
            Version.from_client(self.repl_set.client()), get_mininum_mongodb_version()
        )

        conn.join()

        # Make sure the connector is shutdown correctly
        self.assertFalse(conn.can_run)
        for thread in conn.shard_set.values():
            self.assertFalse(thread.running)

    def test_copy_uri_options(self):
        """Test copy_uri_options returns proper MongoDB URIs."""
        uri = "mongodb://host:27017/db?maxPoolSize=1234&w=2"
        result = Connector.copy_uri_options("a:123,[::1]:321", uri)
        self.assertIn("maxPoolSize=1234", result)
        self.assertIn("w=2", result)
        self.assertTrue(result.startswith("mongodb://a:123,[::1]:321"))
        uri = "host:27017"
        self.assertEqual(
            Connector.copy_uri_options("a:123,[::1]:321", uri),
            "mongodb://a:123,[::1]:321",
        )

    def test_write_oplog_progress(self):
        """Test write_oplog_progress under several circumstances
        """
        try:
            os.unlink("temp_oplog.timestamp")
        except OSError:
            pass
        open("temp_oplog.timestamp", "w").close()
        conn = Connector(
            mongo_address=self.repl_set.uri,
            oplog_checkpoint="temp_oplog.timestamp",
            **connector_opts
        )

        # test that None is returned if there is no config file specified.
        self.assertEqual(conn.write_oplog_progress(), None)

        conn.oplog_progress.get_dict()[1] = Timestamp(12, 34)
        # pretend to insert a thread/timestamp pair
        conn.write_oplog_progress()

        data = json.load(open("temp_oplog.timestamp", "r"))
        self.assertEqual(1, int(data[0]))
        self.assertEqual(long_to_bson_ts(int(data[1])), Timestamp(12, 34))

        # ensure the temp file was deleted
        self.assertFalse(os.path.exists("temp_oplog.timestamp" + "~"))

        # ensure that updates work properly
        conn.oplog_progress.get_dict()[1] = Timestamp(44, 22)
        conn.write_oplog_progress()

        config_file = open("temp_oplog.timestamp", "r")
        data = json.load(config_file)
        self.assertEqual(1, int(data[0]))
        self.assertEqual(long_to_bson_ts(int(data[1])), Timestamp(44, 22))

        config_file.close()
        os.unlink("temp_oplog.timestamp")

    def test_read_oplog_progress(self):
        """Test read_oplog_progress
        """

        conn = Connector(
            mongo_address=self.repl_set.uri, oplog_checkpoint=None, **connector_opts
        )

        # testing with no file
        self.assertEqual(conn.read_oplog_progress(), None)

        try:
            os.unlink("temp_oplog.timestamp")
        except OSError:
            pass
        open("temp_oplog.timestamp", "w").close()

        conn.oplog_checkpoint = "temp_oplog.timestamp"

        # testing with empty file
        self.assertEqual(conn.read_oplog_progress(), None)

        oplog_dict = conn.oplog_progress.get_dict()

        # add a value to the file, delete the dict, and then read in the value
        oplog_dict["oplog1"] = Timestamp(12, 34)
        conn.write_oplog_progress()
        del oplog_dict["oplog1"]

        self.assertEqual(len(oplog_dict), 0)

        conn.read_oplog_progress()
        oplog_dict = conn.oplog_progress.get_dict()

        self.assertTrue("oplog1" in oplog_dict.keys())
        self.assertTrue(oplog_dict["oplog1"], Timestamp(12, 34))

        oplog_dict["oplog1"] = Timestamp(55, 11)

        # see if oplog progress dict is properly updated
        conn.read_oplog_progress()
        self.assertTrue(oplog_dict["oplog1"], Timestamp(55, 11))

        os.unlink("temp_oplog.timestamp")

    def test_connector_minimum_privileges(self):
        """Test the Connector works with a user with minimum privileges."""
        if not (db_user and db_password):
            raise SkipTest("Need to set a user/password to test this.")
        client = self.repl_set.client()
        minimum_user = "read_local_and_included_databases"
        minimum_pwd = "password"
        client.admin.add_user(
            minimum_user,
            minimum_pwd,
            roles=[
                {"role": "read", "db": "test"},
                {"role": "read", "db": "wildcard"},
                {"role": "read", "db": "local"},
            ],
        )

        client.test.test.insert_one({"replicated": 1})
        client.test.ignored.insert_one({"replicated": 0})
        client.ignored.ignored.insert_one({"replicated": 0})
        client.wildcard.test.insert_one({"replicated": 1})
        conn = Connector(
            mongo_address=self.repl_set.primary.uri,
            auth_username=minimum_user,
            auth_key=minimum_pwd,
            namespace_options={"test.test": True, "wildcard.*": True},
        )
        conn.start()
        try:
            assert_soon(conn.doc_managers[0]._search)
        finally:
            conn.join()


if __name__ == "__main__":
    unittest.main()

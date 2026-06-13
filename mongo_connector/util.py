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

"""A set of utilities used throughout the mongo-connector
"""

import logging
import sys
import time

from bson.timestamp import Timestamp

from pymongo import errors

LOG = logging.getLogger(__name__)


def exception_wrapper(mapping):
    def decorator(f):
        def wrapped(*args, **kwargs):
            try:
                return f(*args, **kwargs)
            except Exception:
                exc_type, exc_value, exc_tb = sys.exc_info()
                new_type = None
                for src_type in mapping:
                    if issubclass(exc_type, src_type):
                        new_type = mapping[src_type]
                        break

                if new_type is None:
                    raise
                raise new_type(str(exc_value)).with_traceback(exc_tb)

        return wrapped

    return decorator


def bson_ts_to_long(timestamp):
    """Convert BSON timestamp into integer.

    Conversion rule is based from the specs
    (http://bsonspec.org/#/specification).
    """
    return (timestamp.time << 32) + timestamp.inc


def long_to_bson_ts(val):
    """Convert integer into BSON timestamp.
    """
    seconds = val >> 32
    increment = val & 0xFFFFFFFF

    return Timestamp(seconds, increment)


def retry_until_ok(func, *args, **kwargs):
    """Retry code block until it succeeds.

    If it does not succeed in 120 attempts, the function re-raises any
    error the function raised on its last attempt.

    """
    max_tries = 120
    for i in range(max_tries):
        try:
            return func(*args, **kwargs)
        except RuntimeError:
            # Do not mask RuntimeError.
            raise
        except errors.OperationFailure as exc:
            if exc.code == 13 or (  # MongoDB >= 2.6 sets the error code,
                exc.details
                and "unauthorized" == exc.details.get("errmsg")  # MongoDB 2.4 does not.
            ):
                # Do not mask authorization failures.
                raise
            if i == max_tries - 1:
                LOG.exception(
                    "Call to %s failed too many times in " "retry_until_ok", func
                )
                raise
        except Exception:
            if i == max_tries - 1:
                LOG.exception(
                    "Call to %s failed too many times in " "retry_until_ok", func
                )
                raise
        time.sleep(1)


def log_fatal_exceptions(func):
    def wrapped(*args, **kwargs):
        try:
            func(*args, **kwargs)
        except Exception:
            LOG.exception("Fatal Exception")
            raise

    return wrapped


# PyMongo API compatibility helpers.
#
# Several Collection/Database/MongoClient methods were renamed in PyMongo 3.7
# and the legacy names were removed in PyMongo 4.0. To keep working against
# both old (PyMongo 3.x) and new (PyMongo >= 4.0) drivers, prefer the modern
# method when it is available and fall back to the legacy one otherwise.
# ``hasattr`` is used (rather than try/except AttributeError) so that an
# AttributeError raised from inside the driver is never accidentally swallowed.


def list_database_names(client):
    """Return the list of database names for a MongoClient.

    Uses ``MongoClient.list_database_names`` (PyMongo >= 3.7) and falls back to
    the removed ``database_names`` method on older drivers.
    """
    if hasattr(client, "list_database_names"):
        return client.list_database_names()
    return client.database_names()


def list_collection_names(database, include_system_collections=True):
    """Return the list of collection names for a Database.

    Uses ``Database.list_collection_names`` (PyMongo >= 3.7) and falls back to
    the removed ``collection_names`` method on older drivers. The new method
    has no ``include_system_collections`` argument, so when system collections
    must be excluded we filter out names starting with ``system.`` ourselves,
    matching the old behaviour.
    """
    if hasattr(database, "list_collection_names"):
        names = database.list_collection_names()
        if not include_system_collections:
            names = [n for n in names if not n.startswith("system.")]
        return names
    return database.collection_names(
        include_system_collections=include_system_collections
    )


def estimated_count(collection):
    """Return the approximate number of documents in a collection.

    Uses ``Collection.estimated_document_count`` (PyMongo >= 3.7) and falls
    back to the removed no-argument ``Collection.count`` on older drivers. Both
    return a fast, metadata-based count of the whole collection, which is what
    the collection dump uses for progress logging.
    """
    if hasattr(collection, "estimated_document_count"):
        return collection.estimated_document_count()
    return collection.count()

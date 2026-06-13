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


# ---------------------------------------------------------------------------
# PyMongo compatibility helpers
#
# PyMongo 3.7+ deprecated several commonly-used methods and PyMongo 4.x
# removed some of them entirely.  The helpers below try the modern API
# first and fall back to the legacy equivalent so the codebase keeps
# working with both old (>=2.9) and new PyMongo versions.
# ---------------------------------------------------------------------------


def list_database_names(client):
    """Return a list of database names from a MongoClient.

    Uses ``list_database_names()`` (PyMongo 3.6+) when available and
    falls back to the deprecated ``database_names()`` for older drivers.
    """
    fn = getattr(client, "list_database_names", None)
    if fn is not None:
        return fn()
    return client.database_names()


def list_collection_names(database, include_system_collections=False):
    """Return a list of collection names from a Database.

    Uses ``list_collection_names()`` (PyMongo 3.7+) when available and
    falls back to the deprecated ``collection_names()`` for older
    drivers.

    When using the new API (which does not support
    *include_system_collections*), ``system.``-prefixed names are
    filtered out manually to preserve legacy behaviour.
    """
    fn = getattr(database, "list_collection_names", None)
    if fn is not None:
        names = fn()
        if not include_system_collections:
            names = [n for n in names if not n.startswith("system.")]
        return names
    return database.collection_names(
        include_system_collections=include_system_collections
    )


def estimated_document_count(collection):
    """Return an approximate document count for a collection.

    Uses ``estimated_document_count()`` (PyMongo 3.7+) when available
    and falls back to the deprecated ``count()`` for older drivers.
    """
    fn = getattr(collection, "estimated_document_count", None)
    if fn is not None:
        return fn()
    return collection.count()


def count_documents(collection, query):
    """Return the number of documents matching *query*.

    Uses ``count_documents()`` (PyMongo 3.7+) when available and falls
    back to the deprecated ``Collection.find(query).count()`` for older
    drivers.
    """
    fn = getattr(collection, "count_documents", None)
    if fn is not None:
        return fn(query)
    return collection.find(query).count()

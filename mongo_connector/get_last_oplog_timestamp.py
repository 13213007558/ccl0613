#!/usr/bin/env python
"""Fetch the latest oplog timestamp from a MongoDB replica set and write it
to a file that mongo-connector can consume.

The module exposes ``get_last_oplog_timestamp`` and ``write_timestamp_file``
so they can be imported and unit-tested without triggering a live MongoDB
connection at import time.
"""
import sys

import pymongo

from mongo_connector import util


def get_last_oplog_timestamp(mongo_url):
    """Connect to *mongo_url*, read the last oplog entry and return
    ``(rs_name, last_ts_long)`` where *last_ts_long* is the BSON timestamp
    converted to a 64-bit integer via :func:`util.bson_ts_to_long`.
    """
    client = pymongo.MongoClient(mongo_url)
    try:
        rs_name = client.admin.command("ismaster")["setName"]
        print("Found Replica Set name: {}".format(rs_name))

        print("Now checking for the latest oplog entry...")
        oplog = client.local.oplog.rs
        cursor = oplog.find().sort("$natural", pymongo.DESCENDING).limit(-1)
        last_oplog = next(cursor)
        print("Found the last oplog ts: {}".format(last_oplog["ts"]))

        last_ts = util.bson_ts_to_long(last_oplog["ts"])
        return rs_name, last_ts
    finally:
        client.close()


def write_timestamp_file(rs_name, last_ts, path="./oplog.timestamp.last"):
    """Write the ``[rs_name, timestamp]`` pair to *path* in the format
    expected by mongo-connector.
    """
    out_str = '["{}", {}]'.format(rs_name, last_ts)
    print(
        "Writing all to file {} in the format "
        "required for mongo-connector".format(path)
    )
    with open(path, "w") as f:
        f.write(out_str)
    print("All done!")


def main():
    mongo_url = "mongodb://localhost:27017"
    if len(sys.argv) == 1:
        print(
            "First argument is mongodb connection string, i.e. "
            "localhost:27017. Assuming localhost:27017..."
        )
    if len(sys.argv) >= 2:
        mongo_url = sys.argv[1]

    rs_name, last_ts = get_last_oplog_timestamp(mongo_url)
    write_timestamp_file(rs_name, last_ts)


if __name__ == "__main__":
    main()

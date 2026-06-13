#!/usr/bin/python
import pymongo
import sys

from mongo_connector import util


def get_last_oplog(mongo_url):
    """Connect to MongoDB and return the replica set name together with the
    last oplog entry's timestamp converted to a mongo-connector long.

    Returns a ``(rs_name, last_ts)`` tuple.
    """
    client = pymongo.MongoClient(mongo_url)
    rs_name = client.admin.command("ismaster")["setName"]
    print("Found Replica Set name: {}".format(str(rs_name)))

    print("Now checking for the latest oplog entry...")
    oplog = client.local.oplog.rs
    cursor = oplog.find().sort("$natural", pymongo.DESCENDING).limit(-1)
    last_oplog = next(cursor)
    print("Found the last oplog ts: {}".format(str(last_oplog["ts"])))
    last_ts = util.bson_ts_to_long(last_oplog["ts"])
    return rs_name, last_ts


def format_timestamp(rs_name, last_ts):
    """Render the oplog timestamp in the format required by mongo-connector."""
    return '["{}", {}]'.format(str(rs_name), str(last_ts))


def main(argv):
    mongo_url = "mongodb://localhost:27017"
    if len(argv) == 1:
        print(
            "First argument is mongodb connection string, i.e. "
            "localhost:27017. Assuming localhost:27017..."
        )
    if len(argv) >= 2:
        mongo_url = argv[1]

    rs_name, last_ts = get_last_oplog(mongo_url)
    out_str = format_timestamp(rs_name, last_ts)

    print(
        "Writing all to file oplog.timestamp.last in the format "
        "required for mongo-connector"
    )
    with open("./oplog.timestamp.last", "w") as f:
        f.write(out_str)
    print("All done!")


if __name__ == "__main__":
    main(sys.argv)

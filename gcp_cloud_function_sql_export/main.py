#!/usr/bin/env python
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2020-10-14 15:29:38 +0100 (Wed, 14 Oct 2020)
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

GCP Cloud Function to export one or more Cloud SQL databases to GCS via PubSub notifications from Cloud Scheduler

Solution Documentation:

    https://cloud.google.com/solutions/scheduling-cloud-sql-database-exports-using-cloud-scheduler

GCP Cloud PubSub should be sent payloads like this by Cloud Scheduler (replacing the env vars with your literals):

    Single database:

    {
        "project":  "${GOOGLE_PROJECT_ID}",
        "instance": "${SQL_INSTANCE_HOST}",
        "database": "${DATABASE}",
        "bucket":   "${BUCKET_NAME}"
    }

    Multiple databases - each database is exported to its own separate file:

    {
        "project":   "${GOOGLE_PROJECT_ID}",
        "instance":  "${SQL_INSTANCE_HOST}",
        "databases": ["${DATABASE1}", "${DATABASE2}"],
        "bucket":    "${BUCKET_NAME}"
    }

The legacy "database" field and the newer "databases" list may be given together, in which case all are
exported (de-duplicated, preserving order). Each database is exported via its own independent export
operation so that a failure exporting one database does not prevent the others from being exported.

Tested on GCP Cloud Functions with Python 3.7

"""

# https://cloud.google.com/functions/docs/writing/specifying-dependencies-python

# Code below is based on solution sample code from the link above

#import os
import base64
import logging
import json

from datetime import datetime
from httplib2 import Http

from googleapiclient import discovery
from googleapiclient.errors import HttpError
from oauth2client.client import GoogleCredentials


def parse_databases(data):
    """
    Return the ordered, de-duplicated list of databases to export from a PubSub payload.

    Supports both the legacy "database" string and the newer "databases" list so that existing
    single-database payloads keep working unchanged.
    """
    databases = []
    if data.get('databases'):
        if not isinstance(data['databases'], (list, tuple)):
            raise TypeError("'databases' must be a list, got {}".format(type(data['databases']).__name__))
        databases.extend(data['databases'])
    if data.get('database'):
        databases.append(data['database'])
    # de-duplicate while preserving order so the same database isn't exported twice in one event
    seen = set()
    unique_databases = []
    for database in databases:
        if database not in seen:
            seen.add(database)
            unique_databases.append(database)
    if not unique_databases:
        raise KeyError("payload must contain a 'database' string or a non-empty 'databases' list")
    return unique_databases


def build_backup_uri(bucket, instance, database, timestamp):
    """Build the GCS backup URI for a single database (.gz so it is auto-compressed, saving storage + billing)."""
    return "gs://{bucket}/backups/sql/{instance}--{database}--{timestamp}.sql.gz".format(
        bucket=bucket,
        instance=instance,
        database=database,
        timestamp=timestamp)


def build_export_request_body(backup_uri, database):
    """Build the Cloud SQL Admin API export body for a single database, giving each database its own export object."""
    return {
        "exportContext": {
            "kind": "sql#exportContext",
            "fileType": "SQL",
            "uri": backup_uri,
            "databases": [
                database
            ]
        }
    }


def export_database(service, project, instance, bucket, database, timestamp):
    """Trigger an export of a single Cloud SQL database to GCS and return the API response."""
    backup_uri = build_backup_uri(bucket, instance, database, timestamp)
    body = build_export_request_body(backup_uri, database)
    logging.info("Requesting project '%s' database instance '%s' database '%s' "
                 "runs a backup export to bucket '%s' path '%s'",
                 project,
                 instance,
                 database,
                 bucket,
                 backup_uri)
    request = service.instances().export(
        project=project,
        instance=instance,
        body=body
    )
    return request.execute()


# pylint: disable=unused-argument
def main(event, context):
#    if os.getenv("DEBUG"):
#        # debug level logs don't appear in function details logs tab even with
#        # DEBUG=1 runtime env var set and logs severity filter set to >= DEBUG
#        #logging.debug('event: %s', event)
#        #logging.debug('context: %s', context)
#        logging.info('event: %s', event)
#        logging.info('context: %s', context)
    data = json.loads(base64.b64decode(event['data']).decode('utf-8'))
    credentials = GoogleCredentials.get_application_default()

    service = discovery.build('sqladmin', 'v1beta4', http=credentials.authorize(Http()), cache_discovery=False)

    project = data['project']
    bucket = data['bucket']
    bucket = bucket.lstrip('gs://')
    instance = data['instance']
    databases = parse_databases(data)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M")

    # export each database via its own independent export operation so one failure doesn't stop the rest
    for database in databases:
        try:
            response = export_database(service, project, instance, bucket, database, timestamp)
        except HttpError as err:
            logging.error("Backup FAILED for database '%s'. Reason: %s", database, err)
        else:
            logging.info("Backup Task triggered for database '%s': %s", database, response)

Google Cloud Function - SQL Backup Exporter to GCS
=====================

Triggers GCP [Cloud SQL](https://cloud.google.com/sql) export backups to [GCS](https://cloud.google.com/storage).

Solution documentation:

https://cloud.google.com/solutions/scheduling-cloud-sql-database-exports-using-cloud-scheduler

- `main.py` - the code
- `requirements.txt` - the pip modules to bootstrap
- `deploy.sh` - upload the code and deps
- `test_main.py` - unit tests (no GCP credentials required)

Upload the function to GCF in the current GCP project - this script will call `gcloud functions deploy` with the required switches:

```
./deploy.sh
```

### Pub/Sub Payload Formats

#### Single database (legacy — still fully supported)

```json
{
    "project":  "my-gcp-project",
    "instance": "my-sql-instance",
    "database": "my_database",
    "bucket":   "my-backup-bucket"
}
```

#### Multiple databases (one Cloud Scheduler job exports several databases)

```json
{
    "project":   "my-gcp-project",
    "instance":  "my-sql-instance",
    "databases": ["database_alpha", "database_beta", "database_gamma"],
    "bucket":    "my-backup-bucket"
}
```

Each database is exported as an **independent** SQL dump to its own GCS object, so one
export failure does not block the others. The resulting backup URIs follow the pattern:

```
gs://<bucket>/backups/sql/<instance>--<database>--<YYYY-MM-dd_HHmm>.sql.gz
```

If both `database` and `databases` are present in the same payload, the `databases`
array takes precedence.

#### Example Cloud Scheduler configuration (gcloud CLI)

```bash
# Single database per job (legacy)
gcloud scheduler jobs create pubsub sql-backup-mydb \
    --schedule="0 2 * * *" \
    --topic=cloud-sql-backups \
    --message-body='{"project":"my-gcp-project","instance":"my-sql-instance","database":"my_database","bucket":"my-backup-bucket"}'

# Multiple databases in a single job
gcloud scheduler jobs create pubsub sql-backup-multi \
    --schedule="0 3 * * *" \
    --topic=cloud-sql-backups \
    --message-body='{"project":"my-gcp-project","instance":"my-sql-instance","databases":["db_alpha","db_beta","db_gamma"],"bucket":"my-backup-bucket"}'
```

### Running Tests Locally

The tests mock all GCP dependencies so no credentials or network access are required:

```
cd gcp_cloud_function_sql_export
python3 -m pytest test_main.py -v
```

### Solution Dependencies

- a [Cloud PubSub](https://cloud.google.com/pubsub) topic
- [Cloud Scheduler](https://cloud.google.com/scheduler) jobs to trigger backups
  - see `gcp_cloud_schedule_sql_exports.sh` in [DevOps Bash tools](https://github.com/HariSekhon/DevOps-Bash-tools/) repo
- a service account with permissions to access [Cloud SQL](https://cloud.google.com/sql)
  - see `gcp_sql_create_readonly_service_account.sh` in [DevOps Bash tools](https://github.com/HariSekhon/DevOps-Bash-tools/) repo
- each [Cloud SQL](https://cloud.google.com/sql) instance to be backed up requires objectCreator permissions to the [GCS](https://cloud.google.com/storage) bucket
  - see `gcp_sql_grant_instances_gcs_object_creator.sh` in [DevOps Bash tools](https://github.com/HariSekhon/DevOps-Bash-tools/) repo

### Serverless Framework

Instead of `deploy.sh` you can alternatively use the [Serverless](https://www.serverless.com/) framework for which a `serverless.yml` config is provided:

```
serverless deploy
```

If this is your first time using Serverless then you'll need to install the GCP plugin:

```
serverless plugin install --name serverless-google-cloudfunctions
```

The `serverless.yml` config expects to find `$GOOGLE_PROJECT_ID` and `$GOOGLE_REGION` environment variables.

Serverless requires additional permissions for the service account: Deployment Manager Editor and Storage Admin to create deployments and staging buckets.

You can also build a serverless artifact to `.serverless/` without deploying it (generates Google [Deployment Manager](https://cloud.google.com/deployment-manager) templates and a zip file - useful to check what would be uploaded / ignored):

```
serverless package
```

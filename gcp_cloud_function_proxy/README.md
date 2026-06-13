Google Cloud Function - Proxy
=====================

Queries a given URL from GCF to check connectivity eg. for testing with Cloudflare / Firewall rules

Query content:
```
{"url": "http://ifconfig.co/json"}
```

Response is HTTP status code and message, blank line and then the content:

```
200 OK

<raw_content>
```

- `main.py` - the code
- `requirements.txt` - the pip modules to bootstrap
- `deploy.sh` - upload the code and deps
- `tests/` - local unit tests

## Host Whitelist

The proxy only allows requests to hosts listed in the `ALLOWED_HOSTS` environment variable
(comma-separated). If the variable is unset or empty, **all** requests are rejected with 403.

```bash
# Deploy with a whitelist
ALLOWED_HOSTS="ifconfig.co,api.example.com" ./deploy.sh
```

## Running Tests

```bash
pip install -r requirements.txt pytest
cd gcp_cloud_function_proxy
python -m pytest tests/ -v
```

Upload the function to GCF in the current GCP project - this script will call `gcloud functions deploy` with the required switches:

```
./deploy.sh
```

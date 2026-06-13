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

Allowed target hosts
--------------------

This is only a debugging proxy for testing VPC / NAT egress, **not** an open proxy, so the target host must be allow-listed via the `ALLOWED_HOSTS` environment variable - a comma-separated list of permitted hostnames:

```
ALLOWED_HOSTS="ifconfig.co,example.com"
```

The host portion of the requested URL (case-insensitive, port and any userinfo ignored) must exactly match one of these. Anything else is rejected:

```
403 Forbidden

host 'example.org' is not in the ALLOWED_HOSTS whitelist
```

This fails closed - if `ALLOWED_HOSTS` is unset or empty then **all** requests are rejected with `403`. Malformed requests (invalid JSON or a missing `url` field) are rejected with `400`.

- `main.py` - the code
- `requirements.txt` - the pip modules to bootstrap
- `deploy.sh` - upload the code and deps

Upload the function to GCF in the current GCP project - this script will call `gcloud functions deploy` with the required switches:

```
./deploy.sh
```

Set the allow list when deploying so the function can actually reach its target hosts (`deploy.sh` passes this through to `gcloud functions deploy --set-env-vars`):

```
ALLOWED_HOSTS="ifconfig.co" ./deploy.sh
```

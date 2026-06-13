#!/usr/bin/env python
#  coding=utf-8
#  vim:ts=4:sts=4:sw=4:et
#
#  Author: Hari Sekhon
#  Date: 2021-05-24 16:03:30 +0100 (Mon, 24 May 2021)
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

GCP Cloud Function to query a given URL from GCF for debugging VPC Connector access
routing via specified VPC Network to using default NAT Gateway

Example usage:

Check GCF source IP to compare if it's permitted through Cloudflare / Firewall rules

Test request examples:

    { "url": "http://ifconfig.co/json" }

defaults to http:// if not specified:

    { "url": "ifconfig.co/json" }


This is only intended for debugging VPC / NAT egress, NOT as an open proxy, so the
target host must be explicitly allow-listed via the ALLOWED_HOSTS environment variable,
a comma-separated list of permitted hostnames, eg:

    ALLOWED_HOSTS="ifconfig.co,example.com"

The host portion of the requested URL (case-insensitive, port and any userinfo ignored)
must exactly match one of these hosts or the request is rejected with HTTP 403.

This fails closed: if ALLOWED_HOSTS is unset or empty then no host is permitted and all
requests are rejected with HTTP 403. Malformed requests (invalid JSON or missing 'url')
are rejected with HTTP 400.


Tested on GCP Cloud Functions with Python 3.9

"""

# https://cloud.google.com/functions/docs/writing/http#writing_http_content-python

# https://cloud.google.com/functions/docs/writing/specifying-dependencies-python

import json
import os
from urllib.parse import urlparse
import requests


def get_allowed_hosts():
    """Return the set of allow-listed target hostnames from the ALLOWED_HOSTS env var.

    ALLOWED_HOSTS is a comma-separated list of hostnames. Entries are stripped of
    surrounding whitespace, lower-cased and empty entries are ignored. If the variable
    is unset or empty an empty set is returned, meaning no host is permitted (fail closed).
    """
    raw = os.environ.get('ALLOWED_HOSTS', '')
    return {host.strip().lower() for host in raw.split(',') if host.strip()}


def main(request):
    """Responds to any HTTP request.
    Args:
        request (flask.Request): HTTP request object.
    Returns:
        The response text or any set of values that can be turned into a
        Response object using
        `make_response <http://flask.pocoo.org/docs/1.0/api/#flask.Flask.make_response>`.
    """
    try:
        data = json.loads(request.data)
    except (ValueError, TypeError):
        return ("400 Bad Request\n\n"
                "invalid JSON request body, expected {\"url\": \"...\"}", 400)
    url = data.get('url') if isinstance(data, dict) else None
    if not url:
        return ("400 Bad Request\n\nmissing 'url' field in request body", 400)
    if '://' not in url:
        url = 'http://' + url
    host = (urlparse(url).hostname or '').lower()
    if not host:
        return ("400 Bad Request\n\ncould not parse a host from url: {}".format(url), 400)
    allowed_hosts = get_allowed_hosts()
    if not allowed_hosts:
        return ("403 Forbidden\n\n"
                "no allowed hosts are configured - set the ALLOWED_HOSTS environment "
                "variable to a comma-separated whitelist of target hosts", 403)
    if host not in allowed_hosts:
        return ("403 Forbidden\n\n"
                "host '{}' is not in the ALLOWED_HOSTS whitelist".format(host), 403)
    req = requests.get(url)
    status_code = req.status_code
    status_message = req.reason
    content = req.text
    return "{} {}\n\n{}".format(status_code, status_message, content)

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

GCP Cloud Function to proxy HTTP requests for debugging VPC / NAT egress.

Environment variables:
    ALLOWED_HOSTS  – comma-separated whitelist of target hostnames.
                     Requests to hosts NOT in this list are rejected with 403.
                     If unset or empty, ALL requests are denied.
                     Example: ALLOWED_HOSTS=ifconfig.co,api.example.com

Example usage:

Check GCF source IP to compare if it's permitted through Cloudflare / Firewall rules

Test request examples:

    { "url": "http://ifconfig.co/json" }

defaults to http:// if not specified:

    { "url": "ifconfig.co/json" }


Tested on GCP Cloud Functions with Python 3.9

"""

# https://cloud.google.com/functions/docs/writing/http#writing_http_content-python

# https://cloud.google.com/functions/docs/writing/specifying-dependencies-python

import json
import os
from urllib.parse import urlparse

import requests


def get_allowed_hosts():
    """Parse the ALLOWED_HOSTS env var into a set of lowercase hostnames.

    Format: comma-separated hostnames, e.g.
        ALLOWED_HOSTS=ifconfig.co,api.example.com,10.0.0.1
    """
    raw = os.environ.get('ALLOWED_HOSTS', '')
    if not raw.strip():
        return set()
    return {h.strip().lower() for h in raw.split(',') if h.strip()}


def main(request):
    """Responds to any HTTP request.
    Args:
        request (flask.Request): HTTP request object.
    Returns:
        The response text or any set of values that can be turned into a
        Response object using
        `make_response <http://flask.pocoo.org/docs/1.0/api/#flask.Flask.make_response>`.
    """
    # --- parse request body ------------------------------------------------
    try:
        data = json.loads(request.data)
    except (json.JSONDecodeError, TypeError):
        return ('400 Bad Request\n\nInvalid JSON body', 400)

    url = data.get('url')
    if not url:
        return ('400 Bad Request\n\nMissing "url" field', 400)

    if '://' not in url:
        url = 'http://' + url

    # --- host whitelist check ----------------------------------------------
    allowed_hosts = get_allowed_hosts()
    if not allowed_hosts:
        return ('403 Forbidden\n\nALLOWED_HOSTS is not configured – all requests are denied', 403)

    try:
        host = urlparse(url).hostname
    except Exception:
        host = None

    if not host:
        return ('400 Bad Request\n\nCould not parse host from URL', 400)

    if host.lower() not in allowed_hosts:
        return (
            '403 Forbidden\n\nHost "{}" is not in the allowed list'.format(host),
            403,
        )

    # --- proxy request -----------------------------------------------------
    try:
        req = requests.get(url, timeout=30)
    except requests.RequestException as exc:
        return ('502 Bad Gateway\n\n{}'.format(exc), 502)

    status_code = req.status_code
    status_message = req.reason
    content = req.text
    return "{} {}\n\n{}".format(status_code, status_message, content)

from __future__ import annotations

from collections.abc import Iterable
import sys

REDACTED_PLACEHOLDER = "***"


def redact_secrets(text: str, secrets: Iterable[str | int | None]) -> str:
    """Return *text* with every occurrence of a secret value replaced by ``***``.

    Connection failures and tracebacks can echo back credentials supplied via
    ``--password-file``, ``$MYSQL_PWD``, a DSN, or the SSH options.  Removing the
    exact secret values keeps diagnostic details (host, port, database) intact
    while ensuring passwords never reach the debug log, audit log, or stderr.

    Empty, ``None`` and non-string secrets are ignored, both because there is
    nothing to leak and so an empty password cannot blank out the whole message.
    """
    for secret in secrets:
        if isinstance(secret, str) and secret:
            text = text.replace(secret, REDACTED_PLACEHOLDER)
    return text


def filtered_sys_argv() -> list[str]:
    args = sys.argv[1:]
    if args == ['-h']:
        args = ['--help']
    return args


def is_valid_connection_scheme(text: str) -> tuple[bool, str | None]:
    # exit early if the text does not resemble a DSN URI
    if "://" not in text:
        return False, None
    scheme = text.split("://")[0]
    if scheme not in ("mysql", "mysqlx", "tcp", "socket", "ssh"):
        return False, scheme
    else:
        return True, None

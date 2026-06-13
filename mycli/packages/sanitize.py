"""Credential sanitization helpers for log / error messages.

These functions strip or mask secret material (database passwords, SSH
passwords) from strings that are about to be written to a debug log, an
error log, or the audit log.  The goal is to keep diagnostic context
(host, port, database, user) intact while preventing accidental
credential disclosure.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# SQL text -- mask literal password values in DDL / DML
# ---------------------------------------------------------------------------

# IDENTIFIED BY 'xxx'  /  IDENTIFIED BY "xxx"
_IDENTIFIED_BY_RE = re.compile(
    r"""(IDENTIFIED\s+BY\s+)(['"])([^'"]*)\2""",
    re.IGNORECASE,
)

# PASSWORD('xxx')  /  PASSWORD("xxx")
_PASSWORD_FUNC_RE = re.compile(
    r"""(PASSWORD\s*\(\s*)(['"])([^'"]*)\2(\s*\))""",
    re.IGNORECASE,
)

# PASSWORD 'xxx'  /  PASSWORD "xxx"  (standalone keyword, not inside parens)
_PASSWORD_KW_RE = re.compile(
    r"""(PASSWORD\s+)(['"])([^'"]*)\2""",
    re.IGNORECASE,
)

# SET PASSWORD = 'xxx'  /  SET PASSWORD FOR user = 'xxx'
_SET_PASSWORD_RE = re.compile(
    r"""(SET\s+PASSWORD(?:\s+FOR\s+[^=]+)?\s*=\s*)(['"])([^'"]*)\2""",
    re.IGNORECASE,
)


def sanitize_sql(text: str) -> str:
    """Return *text* with literal password values replaced by ``***``.

    The function is intentionally conservative: it only rewrites well-known
    password-carrying SQL fragments.  Regular SQL text passes through
    unchanged.
    """
    if not text:
        return text
    text = _SET_PASSWORD_RE.sub(r"\1\2***\2", text)
    text = _IDENTIFIED_BY_RE.sub(r"\1\2***\2", text)
    text = _PASSWORD_FUNC_RE.sub(r"\1\2***\2\4", text)
    text = _PASSWORD_KW_RE.sub(r"\1\2***\2", text)
    return text


# ---------------------------------------------------------------------------
# Exception / error message sanitization
# ---------------------------------------------------------------------------

# Matches  password=xxx  password: xxx  passwd='xxx'  ssh_password: "xxx"  etc.
# Negative lookahead avoids matching the pymysql boolean markers YES/NO.
_SENSITIVE_KV_RE = re.compile(
    r"""(password|passwd|ssh_password|secret|token)"""
    r"""(\s*[:=]\s*)"""
    r"""(['"]?)(?!YES\b|NO\b)([^,}\s'"]+)\3""",
    re.IGNORECASE,
)


def sanitize_message(text: str) -> str:
    """Return *text* with credential-like values replaced by ``***``.

    This is a best-effort filter intended for exception strings and
    tracebacks that may inadvertently contain ``password=...`` or
    ``ssh_password: ...`` fragments.
    """
    if not text:
        return text
    return _SENSITIVE_KV_RE.sub(r"\1\2\3***\3", text)

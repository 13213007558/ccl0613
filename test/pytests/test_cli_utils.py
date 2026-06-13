# type: ignore

import pytest

from mycli.packages import cli_utils
from mycli.packages.cli_utils import (
    filtered_sys_argv,
    is_valid_connection_scheme,
    redact_secrets,
)


@pytest.mark.parametrize(
    ('argv', 'expected'),
    [
        (['mycli', '-h'], ['--help']),
        (['mycli', '-h', 'example.com'], ['-h', 'example.com']),
    ],
)
def test_filtered_sys_argv(monkeypatch, argv, expected):
    monkeypatch.setattr(cli_utils.sys, 'argv', argv)

    assert filtered_sys_argv() == expected


@pytest.mark.parametrize(
    ('text', 'is_valid', 'invalid_scheme'),
    [
        ('localhost', False, None),
        ('mysql://user@localhost/db', True, None),
        ('mysqlx://user@localhost/db', True, None),
        ('tcp://localhost:3306', True, None),
        ('socket:///tmp/mysql.sock', True, None),
        ('ssh://user@example.com', True, None),
        ('postgres://user@localhost/db', False, 'postgres'),
        ('http://example.com', False, 'http'),
    ],
)
def test_is_valid_connection_scheme(text, is_valid, invalid_scheme):
    assert is_valid_connection_scheme(text) == (is_valid, invalid_scheme)


# NOTE: every value below is a fake placeholder, not a real credential.
@pytest.mark.parametrize(
    ('text', 'secrets', 'expected'),
    [
        # a secret value is replaced wherever it appears
        ('password=fake-pw host=db', ['fake-pw'], 'password=*** host=db'),
        # several distinct secrets are all removed
        ('db=fake-db-pw ssh=fake-ssh-pw', ['fake-db-pw', 'fake-ssh-pw'], 'db=*** ssh=***'),
        # repeated occurrences of the same secret are all removed
        ('fake-pw and again fake-pw', ['fake-pw'], '*** and again ***'),
        # non-secret diagnostics survive untouched when the secret is absent
        ('host=db.example.com port=3306 db=mydb', ['fake-pw'], 'host=db.example.com port=3306 db=mydb'),
        # an empty string secret must NOT blank out the whole message
        ('host=db.example.com', [''], 'host=db.example.com'),
        # None secrets are ignored
        ('host=db.example.com', [None], 'host=db.example.com'),
        # non-string (e.g. int port-as-password) secrets are ignored even if their digits appear
        ('port=3306', [3306], 'port=3306'),
        # mix of ignorable and real secrets
        ('host=db pw=fake-pw', ['', None, 3306, 'fake-pw'], 'host=db pw=***'),
        # no secrets supplied
        ('host=db.example.com', [], 'host=db.example.com'),
    ],
)
def test_redact_secrets(text, secrets, expected):
    assert redact_secrets(text, secrets) == expected

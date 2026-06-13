from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

import mycli.client as client_module
from mycli.client import MyCli
import mycli.client_connection as client_connection

# These are fake placeholder credentials used only to assert they never leak.
# They are NOT real secrets.
FAKE_DB_PASSWORD = 'db-PLACEHOLDER-pw-do-not-use'
FAKE_SSH_PASSWORD = 'ssh-PLACEHOLDER-pw-do-not-use'


def _make_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> MyCli:
    """Build a real MyCli with the filesystem/logging side effects disabled."""
    monkeypatch.setattr(MyCli, 'system_config_files', [])
    monkeypatch.setattr(MyCli, 'pwd_config_file', os.devnull)
    monkeypatch.setattr(MyCli, 'initialize_logging', lambda self: None)
    monkeypatch.setattr(MyCli, 'register_special_commands', lambda self: None)
    monkeypatch.setattr(client_module, 'get_mylogin_cnf_path', lambda: None)
    myclirc = tmp_path / 'myclirc'
    myclirc.write_text('', encoding='utf-8')
    return MyCli(myclirc=str(myclirc))


def test_connect_redacts_passwords_from_logs_and_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A failing connection must not leak the DB or SSH password into the debug
    log, the error/traceback log, or stderr, while still keeping the diagnostic
    host/port/database details."""
    cli = _make_cli(monkeypatch, tmp_path)

    echoed: list[str] = []
    monkeypatch.setattr(MyCli, 'echo', lambda self, message='', **kwargs: echoed.append(str(message)))

    def exploding_sqlexecute(**connection_info: object) -> None:
        # Simulate a driver/SSH tunnel that embeds credentials in its error
        # message (and therefore in the traceback).
        raise RuntimeError(
            "connection refused "
            f"host={connection_info['host']} port={connection_info['port']} "
            f"database={connection_info['database']} "
            f"password={connection_info['password']} "
            f"ssh_password={connection_info['ssh_password']}"
        )

    monkeypatch.setattr(client_connection, 'SQLExecute', exploding_sqlexecute)

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(SystemExit):
            cli.connect(
                database='mydb',
                user='alice',
                passwd=FAKE_DB_PASSWORD,
                host='db.example.com',
                port=3306,
                ssh_host='bastion.example.com',
                ssh_user='alice',
                ssh_password=FAKE_SSH_PASSWORD,
            )

    combined = '\n'.join(echoed) + '\n' + caplog.text

    # The secrets must not appear anywhere (stderr, debug log, or traceback log).
    assert FAKE_DB_PASSWORD not in combined
    assert FAKE_SSH_PASSWORD not in combined
    # Diagnostic information must be preserved.
    assert 'db.example.com' in combined
    assert '3306' in combined
    assert 'mydb' in combined
    # The redaction placeholder should be present where a secret used to be.
    assert '***' in combined

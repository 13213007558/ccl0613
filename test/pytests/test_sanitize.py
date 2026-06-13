"""Regression tests for credential sanitization in logs and error messages.

These tests verify that passwords (both database and SSH) are never
leaked into debug logs, error logs, or audit logs, while still
preserving diagnostic context (host, port, database, user).

No real secrets are used -- all password values are synthetic.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any, cast

import pytest

from mycli.packages.sanitize import sanitize_message, sanitize_sql


# ---------------------------------------------------------------------------
# sanitize_sql
# ---------------------------------------------------------------------------

class TestSanitizeSql:
    """Tests for the SQL-text sanitizer."""

    # -- IDENTIFIED BY -------------------------------------------------------

    def test_identified_by_single_quoted(self) -> None:
        sql = "ALTER USER 'admin'@'localhost' IDENTIFIED BY 'S3cret!'"
        result = sanitize_sql(sql)
        assert 'S3cret!' not in result
        assert "***" in result
        # diagnostic parts preserved
        assert 'admin' in result
        assert 'localhost' in result

    def test_identified_by_double_quoted(self) -> None:
        sql = 'ALTER USER admin IDENTIFIED BY "hunter2"'
        result = sanitize_sql(sql)
        assert 'hunter2' not in result
        assert '***' in result

    def test_identified_by_empty_password(self) -> None:
        sql = "ALTER USER admin IDENTIFIED BY ''"
        result = sanitize_sql(sql)
        assert "***" in result

    # -- SET PASSWORD --------------------------------------------------------

    def test_set_password_simple(self) -> None:
        sql = "SET PASSWORD = 'oldpass123'"
        result = sanitize_sql(sql)
        assert 'oldpass123' not in result
        assert '***' in result

    def test_set_password_for_user(self) -> None:
        sql = "SET PASSWORD FOR 'bob'@'%' = 'P@ssw0rd'"
        result = sanitize_sql(sql)
        assert 'P@ssw0rd' not in result
        assert '***' in result
        assert 'bob' in result

    # -- PASSWORD() function -------------------------------------------------

    def test_password_function(self) -> None:
        sql = "SELECT PASSWORD('plain-text-pass')"
        result = sanitize_sql(sql)
        assert 'plain-text-pass' not in result
        assert '***' in result

    # -- standalone PASSWORD keyword -----------------------------------------

    def test_password_keyword_quoted(self) -> None:
        sql = "CHANGE PASSWORD 'oldpwd'"
        result = sanitize_sql(sql)
        assert 'oldpwd' not in result
        assert '***' in result

    # -- passthrough (no passwords) ------------------------------------------

    def test_select_passthrough(self) -> None:
        assert sanitize_sql('SELECT 1') == 'SELECT 1'

    def test_show_tables_passthrough(self) -> None:
        assert sanitize_sql('SHOW TABLES') == 'SHOW TABLES'

    def test_empty_string(self) -> None:
        assert sanitize_sql('') == ''

    def test_none_returns_none(self) -> None:
        assert sanitize_sql(None) is None  # type: ignore[arg-type]

    # -- multiple passwords in one statement ----------------------------------

    def test_multiple_identified_by(self) -> None:
        sql = "ALTER USER a IDENTIFIED BY 'p1'; ALTER USER b IDENTIFIED BY 'p2'"
        result = sanitize_sql(sql)
        assert 'p1' not in result
        assert 'p2' not in result
        assert result.count('***') == 2

    # -- case insensitivity --------------------------------------------------

    def test_case_insensitive_identified_by(self) -> None:
        sql = "alter user admin identified by 'secret'"
        result = sanitize_sql(sql)
        assert 'secret' not in result
        assert '***' in result

    def test_case_insensitive_password_func(self) -> None:
        sql = "select password('abc')"
        result = sanitize_sql(sql)
        assert 'abc' not in result
        assert '***' in result


# ---------------------------------------------------------------------------
# sanitize_message
# ---------------------------------------------------------------------------

class TestSanitizeMessage:
    """Tests for the error-message / traceback sanitizer."""

    def test_password_equals_value(self) -> None:
        msg = 'password=MyS3cret'
        result = sanitize_message(msg)
        assert 'MyS3cret' not in result
        assert '***' in result

    def test_password_colon_value(self) -> None:
        msg = 'password: MyS3cret'
        result = sanitize_message(msg)
        assert 'MyS3cret' not in result
        assert '***' in result

    def test_ssh_password(self) -> None:
        msg = "ssh_password='tunnel-pass-42'"
        result = sanitize_message(msg)
        assert 'tunnel-pass-42' not in result
        assert '***' in result

    def test_passwd_key(self) -> None:
        msg = "passwd=dbpass123"
        result = sanitize_message(msg)
        assert 'dbpass123' not in result
        assert '***' in result

    def test_secret_key(self) -> None:
        msg = 'secret: api-key-xyz'
        result = sanitize_message(msg)
        assert 'api-key-xyz' not in result
        assert '***' in result

    def test_token_key(self) -> None:
        msg = 'token=bearer-abc-123'
        result = sanitize_message(msg)
        assert 'bearer-abc-123' not in result
        assert '***' in result

    # -- pymysql error messages should pass through unchanged ----------------

    def test_pymysql_access_denied_using_password_yes(self) -> None:
        msg = "Access denied for user 'root'@'localhost' (using password: YES)"
        assert sanitize_message(msg) == msg

    def test_pymysql_access_denied_using_password_no(self) -> None:
        msg = "Access denied for user 'root'@'localhost' (using password: NO)"
        assert sanitize_message(msg) == msg

    def test_pymysql_cant_connect(self) -> None:
        msg = "(2003, \"Can't connect to MySQL server on 'db.example.com' (111)\")"
        result = sanitize_message(msg)
        # host preserved, no password in original so no change expected
        assert 'db.example.com' in result

    # -- passthrough ---------------------------------------------------------

    def test_generic_error_passthrough(self) -> None:
        msg = 'Connection refused'
        assert sanitize_message(msg) == msg

    def test_empty_string(self) -> None:
        assert sanitize_message('') == ''

    def test_none_returns_none(self) -> None:
        assert sanitize_message(None) is None  # type: ignore[arg-type]

    # -- traceback-like content ----------------------------------------------

    def test_traceback_with_password_in_kwargs(self) -> None:
        """Simulate a traceback or repr that includes password=value."""
        msg = "ConnectionError(password=leaked-pass, host=db)"
        result = sanitize_message(msg)
        assert 'leaked-pass' not in result
        assert 'host=db' in result

    def test_repr_of_exception_with_password(self) -> None:
        msg = "ConnectionError(password=secret123, host=db.local)"
        result = sanitize_message(msg)
        assert 'secret123' not in result
        assert 'host=db.local' in result


# ---------------------------------------------------------------------------
# Integration: verify logger calls in client_connection use sanitization
# ---------------------------------------------------------------------------

class TestConnectionLogSanitization:
    """Verify that client_connection.py passes error text through sanitize_message
    before logging."""

    def test_connect_failure_logs_sanitized_exception(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When connect() fails, the debug/error log must not contain raw
        password-like content from the exception repr."""
        import mycli.client_connection as cc_module

        # Capture what gets logged
        logged_debug: list[str] = []
        logged_error: list[str] = []

        class FakeLogger:
            def debug(self, msg: str, *args: Any) -> None:
                logged_debug.append(msg % args if args else msg)

            def error(self, msg: str, *args: Any) -> None:
                logged_error.append(msg % args if args else msg)

            def warning(self, msg: str, *args: Any) -> None:
                pass

        from test.utils import make_bare_mycli, RecordingSQLExecute
        cli = make_bare_mycli()
        cli.logger = FakeLogger()
        cli.my_cnf = {'client': {}, 'mysqld': {}}
        cli.config_without_package_defaults = {'connection': {}}
        cli.config = {'connection': {}, 'main': {}}
        echo_calls: list[str] = []
        cli.echo = lambda message, **kwargs: echo_calls.append(str(message))  # type: ignore[assignment]

        monkeypatch.setattr(cc_module, 'WIN', False)
        monkeypatch.setattr(cc_module, 'str_to_bool', lambda value: False)

        class FailingSQLExecute(RecordingSQLExecute):
            calls: list[dict[str, Any]] = []
            side_effects: list[Any] = [
                Exception("password=supersecret123 host=db.local"),
            ]

        monkeypatch.setattr(cc_module, 'SQLExecute', FailingSQLExecute)

        with pytest.raises(SystemExit):
            cc_module.ClientConnectionMixin.connect(cli, host='db', port=3307)

        all_logged = ' '.join(logged_debug + logged_error)
        assert 'supersecret123' not in all_logged
        assert '***' in all_logged


# ---------------------------------------------------------------------------
# Integration: verify SQL log sanitization in sqlexecute.py
# ---------------------------------------------------------------------------

class TestSqlExecuteLogSanitization:
    """Verify that sqlexecute.py sanitizes user-provided SQL before logging."""

    def test_run_logs_sanitized_sql(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """SQLExecute.run() must sanitize password-carrying SQL before debug-logging."""
        import mycli.sqlexecute as se_module
        from pymysql.connections import Connection

        captured_logs: list[str] = []

        class FakeLogger:
            def debug(self, msg: str, *args: Any) -> None:
                captured_logs.append(msg % args if args else msg)

            def error(self, msg: str, *args: Any) -> None:
                captured_logs.append(msg % args if args else msg)

            def warning(self, msg: str, *args: Any) -> None:
                pass

        original_logger = se_module._logger
        se_module._logger = FakeLogger()  # type: ignore[assignment]

        try:
            # Create a mock SQLExecute instance; bypass isinstance check
            # by patching the assert away.
            mock_cursor = SimpleNamespace(
                execute=lambda sql, params=None: None,
                description=None,
                rowcount=0,
                warning_count=0,
                nextset=lambda: None,
            )
            mock_conn = cast(Connection, SimpleNamespace(cursor=lambda: mock_cursor))

            executor = object.__new__(se_module.SQLExecute)
            executor.conn = mock_conn  # type: ignore[attr-defined]

            # Patch the isinstance check in run() to accept our mock
            original_isinstance = __builtins__.isinstance if hasattr(__builtins__, 'isinstance') else isinstance
            def patched_isinstance(obj: Any, cls: Any) -> bool:
                if cls is Connection and obj is mock_conn:
                    return True
                return original_isinstance(obj, cls)
            monkeypatch.setattr('builtins.isinstance', patched_isinstance)

            sql_with_password = "ALTER USER 'me' IDENTIFIED BY 'TopSecret99'"
            list(executor.run(sql_with_password))

            all_logged = ' '.join(captured_logs)
            assert 'TopSecret99' not in all_logged
            # The SQL should appear in sanitized form
            assert '***' in all_logged
        finally:
            se_module._logger = original_logger


# ---------------------------------------------------------------------------
# Integration: audit log must not receive password content via echo()
# ---------------------------------------------------------------------------

class TestAuditLogSanitization:
    """The audit log receives everything from echo().  Verify that
    connection error messages (from pymysql) are preserved for diagnostics
    but password-like content would be sanitized by the caller before echo."""

    def test_echo_writes_to_audit_log(self, tmp_path: Any) -> None:
        """echo() writes its argument to the audit log file."""
        from mycli.output import OutputMixin
        from test.utils import make_bare_mycli

        cli = make_bare_mycli()
        logfile = tmp_path / 'audit.log'
        with logfile.open('w+', encoding='utf-8') as handle:
            cli.logfile = handle  # type: ignore[assignment]
            # Remove the no-op lambda so the real OutputMixin.log_output is used
            del cli.log_output  # type: ignore[attr-defined]
            OutputMixin.echo(cli, 'Connecting to host=db.local port=3306')
            handle.flush()
            handle.seek(0)
            contents = handle.read()

        # diagnostic info preserved
        assert 'host=db.local' in contents
        assert 'port=3306' in contents

    def test_connection_error_echo_preserves_diagnostic_info(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify that connection error messages echoed to user preserve
        host/port/database info for debugging (they don't contain cleartext
        passwords from pymysql)."""
        import mycli.client_connection as cc_module
        from test.utils import make_bare_mycli, RecordingSQLExecute

        cli = make_bare_mycli()
        cli.my_cnf = {'client': {}, 'mysqld': {}}
        cli.config_without_package_defaults = {'connection': {}}
        cli.config = {'connection': {}, 'main': {}}
        cli.logger = cast(Any, SimpleNamespace(
            debug=lambda *a, **kw: None,
            error=lambda *a, **kw: None,
            warning=lambda *a, **kw: None,
        ))

        echo_calls: list[str] = []
        cli.echo = lambda message, **kwargs: echo_calls.append(str(message))  # type: ignore[assignment]

        monkeypatch.setattr(cc_module, 'WIN', False)
        monkeypatch.setattr(cc_module, 'str_to_bool', lambda value: False)

        class AccessDeniedSQLExecute(RecordingSQLExecute):
            calls: list[dict[str, Any]] = []
            side_effects: list[Any] = [
                __import__('pymysql').OperationalError(
                    1045,
                    "Access denied for user 'testuser'@'db.example.com' (using password: YES)",
                ),
            ]

        monkeypatch.setattr(cc_module, 'SQLExecute', AccessDeniedSQLExecute)

        with pytest.raises(SystemExit):
            cc_module.ClientConnectionMixin.connect(
                cli, host='db.example.com', port=3306, passwd='dummy-test-pwd',
            )

        all_echoed = ' '.join(echo_calls)
        # Diagnostic info should be present
        assert 'testuser' in all_echoed or 'db.example.com' in all_echoed
        # pymysql never includes the cleartext password, just YES/NO
        assert 'using password: YES' in all_echoed


# ---------------------------------------------------------------------------
# Verify SQLExecute connection debug log masks ssh_password
# ---------------------------------------------------------------------------

class TestSqlExecuteConnectionLog:
    """Verify that SQLExecute.connect() masks ssh_password in its debug log."""

    def test_connect_debug_log_masks_ssh_password(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The debug log in SQLExecute.connect() must contain '***' for
        ssh_password and must not contain the actual ssh password value."""
        import mycli.sqlexecute as se_module

        captured: list[str] = []

        class FakeLogger:
            def debug(self, msg: str, *args: Any) -> None:
                captured.append(msg % args if args else msg)

            def error(self, msg: str, *args: Any) -> None:
                captured.append(msg % args if args else msg)

            def warning(self, msg: str, *args: Any) -> None:
                pass

        original_logger = se_module._logger
        se_module._logger = FakeLogger()  # type: ignore[assignment]

        # Stub pymysql.connect to avoid a real connection
        class FakeConn:
            server_version = '8.0.0'
            def cursor(self) -> Any:
                return SimpleNamespace(
                    execute=lambda *a, **kw: None,
                    fetchone=lambda: ('8.0.0',),
                    __enter__=lambda s: s,
                    __exit__=lambda *a: None,
                )
            def select_db(self, db: str) -> None:
                pass
            def close(self) -> None:
                pass
            def connect(self) -> None:
                pass
            def set_character_set(self, *a: Any, **kw: Any) -> None:
                pass

        monkeypatch.setattr(se_module.pymysql, 'connect', lambda **kwargs: FakeConn())

        try:
            from mycli.sqlexecute import SQLExecute
            # Pass ssh_host but also monkeypatch sshtunnel to avoid real connection
            monkeypatch.setattr(se_module, 'sshtunnel', SimpleNamespace(
                SSHTunnelForwarder=lambda *a, **kw: SimpleNamespace(
                    start=lambda: None,
                    local_bind_host='127.0.0.1',
                    local_bind_port=3307,
                ),
            ))

            SQLExecute(
                database='testdb',
                user='testuser',
                password='db-password-DO-NOT-log',
                host='localhost',
                port=3306,
                socket=None,
                character_set='utf8mb4',
                local_infile=False,
                ssl=None,
                ssh_user='sshuser',
                ssh_host='bastion.example.com',
                ssh_port=22,
                ssh_password='ssh-secret-DO-NOT-log',
                ssh_key_filename=None,
            )

            all_logged = '\n'.join(captured)
            # Passwords must NOT appear
            assert 'db-password-DO-NOT-log' not in all_logged
            assert 'ssh-secret-DO-NOT-log' not in all_logged
            # ssh_password field should be masked
            assert 'ssh_password: ***' in all_logged
            # Diagnostic info should be preserved
            assert 'testdb' in all_logged
            assert 'testuser' in all_logged
            assert 'localhost' in all_logged
            assert 'bastion.example.com' in all_logged
        finally:
            se_module._logger = original_logger

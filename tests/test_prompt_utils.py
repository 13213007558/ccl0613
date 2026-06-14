# -*- coding: utf-8 -*-


import click

from litecli.packages import prompt_utils
from litecli.packages.prompt_utils import confirm_destructive_query


def test_confirm_destructive_query_notty():
    stdin = click.get_text_stream("stdin")
    assert stdin.isatty() is False

    sql = "drop database foo;"
    assert confirm_destructive_query(sql) is None


class _FakeTTY:
    def isatty(self):
        return True


def test_confirm_destructive_query_prompts_for_hinted_query(monkeypatch):
    # With a tty available, a hint-prefixed destructive query must prompt and
    # return the user's decision (previously the hint suppressed the prompt).
    monkeypatch.setattr(prompt_utils.sys, "stdin", _FakeTTY())

    sql = "/*+ HINT */ DROP TABLE foo;"

    monkeypatch.setattr(prompt_utils, "prompt", lambda *a, **k: True)
    assert confirm_destructive_query(sql) is True

    monkeypatch.setattr(prompt_utils, "prompt", lambda *a, **k: False)
    assert confirm_destructive_query(sql) is False


def test_confirm_destructive_query_no_prompt_for_string_literal(monkeypatch):
    # A destructive keyword that only appears inside a string literal must not
    # prompt at all (no false positive), even when a tty is available.
    monkeypatch.setattr(prompt_utils.sys, "stdin", _FakeTTY())

    calls = []
    monkeypatch.setattr(prompt_utils, "prompt", lambda *a, **k: calls.append((a, k)) or True)

    assert confirm_destructive_query("SELECT 'drop table users';") is None
    assert calls == []

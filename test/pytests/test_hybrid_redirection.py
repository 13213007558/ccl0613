from typing import Generator

import pytest
import sqlglot

from mycli.packages import hybrid_redirection


def tokenize(command: str) -> list[sqlglot.Token]:
    return sqlglot.tokenize(command)


@pytest.fixture()
def reset_hybrid_redirection(monkeypatch) -> Generator[None, None, None]:
    monkeypatch.setattr(hybrid_redirection, 'WIN', False)
    original_delimiter = hybrid_redirection.delimiter_command.current
    hybrid_redirection.delimiter_command._delimiter = ';'
    yield
    hybrid_redirection.delimiter_command._delimiter = original_delimiter


def test_find_token_indices_tracks_true_dollars_and_operators() -> None:
    tokens = tokenize('select 1 $| cat $>> out.txt')

    assert hybrid_redirection.find_token_indices(tokens) == {
        'raw_dollar': [2, 5],
        'true_dollar': [2, 5],
        'angle_bracket': [6],
        'pipe': [3],
    }


# todo there are still corner cases combining custom delimiters and redirection
def test_find_sql_part_handles_valid_parse_custom_delimiter_and_invalid_sql(reset_hybrid_redirection) -> None:
    hybrid_redirection.delimiter_command._delimiter = '$$'
    valid_tokens = tokenize('select 1 $$ $> out.txt')
    assert hybrid_redirection.find_sql_part('select 1 $$ $> out.txt', valid_tokens, [3]) == 'select 1'

    invalid_tokens = tokenize('select from $> out.txt')
    assert hybrid_redirection.find_sql_part('select from $> out.txt', invalid_tokens, [2]) == ''

    multiple_tokens = tokenize('select 1; select 2 $> out.txt')
    assert hybrid_redirection.find_sql_part('select 1; select 2 $> out.txt', multiple_tokens, [5]) == ''


def test_find_command_and_file_tokens_extract_expected_parts() -> None:
    tokens = tokenize('select 1 $| cat $>> out.txt')
    indices = hybrid_redirection.find_token_indices(tokens)

    file_tokens, file_index, operator = hybrid_redirection.find_file_tokens(tokens, indices['angle_bracket'])
    command_tokens = hybrid_redirection.find_command_tokens(tokens[0:file_index], indices['true_dollar'])

    assert operator == '>>'
    assert file_index == 6
    assert hybrid_redirection.assemble_tokens(file_tokens) == 'out.txt'
    assert hybrid_redirection.assemble_tokens(command_tokens) == 'cat'


def test_find_file_tokens_returns_empty_when_no_redirect_file() -> None:
    tokens = tokenize('select 1 $| cat')

    file_tokens, file_index, operator = hybrid_redirection.find_file_tokens(tokens, [])

    assert file_tokens == []
    assert file_index == len(tokens)
    assert operator is None


def test_assemble_tokens_quotes_identifier_and_string() -> None:
    identifier_tokens = tokenize('echo hi $> "quoted.txt"')[4:]
    string_tokens = tokenize("echo hi $| 'printf'")[4:]

    assert hybrid_redirection.assemble_tokens(identifier_tokens) == '"quoted.txt"'
    assert hybrid_redirection.assemble_tokens(string_tokens) == "'printf'"


@pytest.mark.parametrize(
    ('file_part', 'command_part', 'expected'),
    [
        ('two words.txt', None, True),
        ('bad>file.txt', None, True),
        (None, None, True),
        ('out.txt', None, False),
        (None, 'cat', False),
    ],
)
def test_invalid_shell_part(file_part: str | None, command_part: str | None, expected: bool) -> None:
    assert hybrid_redirection.invalid_shell_part(file_part, command_part) is expected


def test_get_redirect_components_valid_paths_and_logging() -> None:
    assert hybrid_redirection.get_redirect_components('select 1 $>> out.txt') == (
        'select 1',
        None,
        '>>',
        'out.txt',
    )
    assert hybrid_redirection.get_redirect_components('select 1 $| cat $> out.txt') == (
        'select 1',
        'cat',
        '>',
        'out.txt',
    )


def test_get_redirect_components_returns_none_on_token_error(monkeypatch) -> None:
    monkeypatch.setattr(
        hybrid_redirection.sqlglot, 'tokenize', lambda command: (_ for _ in ()).throw(sqlglot.errors.TokenError('bad token'))
    )

    assert hybrid_redirection.get_redirect_components('select 1 $> out.txt') == (None, None, None, None)


def test_get_redirect_components_rejects_invalid_forms() -> None:
    assert hybrid_redirection.get_redirect_components('select 1') == (None, None, None, None)
    assert hybrid_redirection.get_redirect_components('select 1 $> out.txt $> other.txt') == (None, None, None, None)
    assert hybrid_redirection.get_redirect_components('select 1 $> out.txt $| cat') == (None, None, None, None)
    assert hybrid_redirection.get_redirect_components('select from $> out.txt') == (None, None, None, None)
    # Unquoted spaces and extra '>' injection forms stay rejected, including a
    # '>' that hides inside a quoted filename.
    assert hybrid_redirection.get_redirect_components('select 1 $> two words.txt') == (None, None, None, None)
    assert hybrid_redirection.get_redirect_components('select 1 $> out.txt > evil') == (None, None, None, None)
    assert hybrid_redirection.get_redirect_components('select 1 $> "two>words.txt"') == (None, None, None, None)


def test_get_redirect_components_rejects_multiple_pipes_on_windows(monkeypatch) -> None:
    monkeypatch.setattr(hybrid_redirection, 'WIN', True)

    assert hybrid_redirection.get_redirect_components('select 1 $| cat $| more') == (
        None,
        None,
        None,
        None,
    )


def test_is_redirect_command_reflects_component_parsing() -> None:
    assert hybrid_redirection.is_redirect_command('select 1 $| cat') is True
    assert hybrid_redirection.is_redirect_command('select 1') is False


def test_assemble_file_part_unquotes_single_token_and_flags_quoting() -> None:
    double_quoted = tokenize('select 1 $> "month end.csv"')[4:]
    single_quoted = tokenize("select 1 $> 'month end.csv'")[4:]
    unquoted = tokenize('select 1 $> out.txt')[4:]

    assert hybrid_redirection.assemble_file_part(double_quoted) == ('month end.csv', True)
    assert hybrid_redirection.assemble_file_part(single_quoted) == ('month end.csv', True)
    assert hybrid_redirection.assemble_file_part(unquoted) == ('out.txt', False)


def test_get_redirect_components_allows_quoted_filename_with_spaces() -> None:
    assert hybrid_redirection.get_redirect_components('select 1 $> "reports/month end.csv"') == (
        'select 1',
        None,
        '>',
        'reports/month end.csv',
    )
    assert hybrid_redirection.get_redirect_components("select 1 $>> 'month end.csv'") == (
        'select 1',
        None,
        '>>',
        'month end.csv',
    )
    assert hybrid_redirection.get_redirect_components('select 1 $| cat $> "month end.csv"') == (
        'select 1',
        'cat',
        '>',
        'month end.csv',
    )


@pytest.mark.parametrize(
    ('file_part', 'command_part', 'file_part_quoted', 'expected'),
    [
        ('month end.csv', None, True, False),
        ('month end.csv', None, False, True),
        ('a>b.csv', None, True, True),
        ('out.txt', None, True, False),
    ],
)
def test_invalid_shell_part_respects_quoting(
    file_part: str | None,
    command_part: str | None,
    file_part_quoted: bool,
    expected: bool,
) -> None:
    assert hybrid_redirection.invalid_shell_part(file_part, command_part, file_part_quoted) is expected

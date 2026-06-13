from typing import IO, Generator
import re

import sqlglot
import sqlparse
from sqlparse.tokens import Comment, Whitespace, Newline

MAX_MULTILINE_BATCH_STATEMENT = 5000


def statements_from_filehandle(file_h: IO) -> Generator[tuple[str, int], None, None]:
    statements = ''
    line_counter = 0
    batch_counter = 0
    for batch_text in file_h:
        line_counter += 1
        if line_counter > MAX_MULTILINE_BATCH_STATEMENT:
            raise ValueError(f'Saw single input statement greater than {MAX_MULTILINE_BATCH_STATEMENT} lines; assuming a parsing error.')
        statements += batch_text
        try:
            tokens = sqlglot.tokenize(statements, read='mysql')
            if not tokens:
                continue
            # we don't yet handle changing the delimiter within the batch input
            if tokens[-1].text == ';':
                # The advantage of sqlparse for splitting is that it preserves the input.
                # https://github.com/tobymao/sqlglot/issues/2587#issuecomment-1823109501
                for statement in sqlparse.split(statements):
                    yield (statement, batch_counter)
                    batch_counter += 1
                statements = ''
                line_counter = 0
        except sqlglot.errors.TokenError:
            continue
    if statements:
        for statement in sqlparse.split(statements):
            yield (statement, batch_counter)
            batch_counter += 1


_HASH_COMMENT_RE = re.compile(r'(^|[\s])#[^\n]*', re.MULTILINE)


def normalize_sql_for_comparison(sql: str) -> str:
    """Normalize a SQL statement for semantic comparison during resume.

    Strips comments (``-- …``, ``/* … */``, ``# …``), collapses whitespace
    (while preserving content inside string literals), lowercases, and
    removes a trailing semicolon so that cosmetic differences between the
    batch script and the checkpoint file do not cause false
    ``Statement mismatch`` errors.
    """
    # Pre-process: strip MySQL ``# …`` line comments that sqlparse may not
    # recognise.  The look-behind ensures we only match ``#`` at the start
    # of a line or immediately after whitespace, reducing the chance of
    # touching ``#`` inside string literals.
    sql = _HASH_COMMENT_RE.sub(r'\1', sql)

    parsed = sqlparse.parse(sql)
    if not parsed:
        return re.sub(r'\s+', ' ', sql).strip().rstrip(';').strip().lower()

    # Process tokens individually so that whitespace *inside* string
    # literals is preserved while inter-token whitespace is collapsed.
    parts: list[str] = []
    last_was_space = False
    for tok in parsed[0].flatten():
        if tok.ttype in Comment or tok.ttype in Comment.Single or tok.ttype in Comment.Multiline:
            continue
        if tok.ttype in (Whitespace, Newline, Whitespace.Newline):
            if not last_was_space and parts:
                parts.append(' ')
                last_was_space = True
            continue
        parts.append(tok.value)
        last_was_space = False

    result = ''.join(parts).strip()
    result = result.rstrip(';').strip()
    return result.lower()

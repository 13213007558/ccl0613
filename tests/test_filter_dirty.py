# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_filter_dirty
~~~~~~~~~~~~~~~~~~~~~~~~~

Regression tests for ``riko.modules.filter`` dirty-value handling.

These cover the string-class operators (``contains``, ``doesnotcontain`` and
``matches``) when an item's field is missing, ``None``, numeric, or a list --
inputs that previously raised ``TypeError``/``AttributeError`` or produced the
wrong filter decision. They also guard that the numeric/date comparison
operators, the ``permit``/``block`` modes, ``combine`` and ``stop`` semantics,
and lazy (generator) streaming are left unchanged.

Runnable either under pytest or directly::

    python tests/test_filter_dirty.py
"""
import os
import sys

# Ensure we exercise the riko package that lives in *this* repository rather
# than any other copy that may be installed on the system.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import riko.modules.filter as filter_module
from riko.modules.filter import pipe


def kept(items, **conf):
    """Return the items a filter lets through.

    The ``@operator`` decorator emits a synthetic ``None`` when *nothing*
    passes (an empty stream becomes ``[None]``); stripping it yields the true
    set of surviving items. Items are normalised to plain ``dict`` for easy
    equality assertions.
    """
    return [dict(x) for x in pipe(items, conf=conf) if x is not None]


def test_uses_local_repo_copy():
    # Guard against accidentally testing a different installed riko.
    assert filter_module.__file__.startswith(REPO_ROOT)


# ---------------------------------------------------------------------------
# contains -- dirty fields (permit mode)
# ---------------------------------------------------------------------------
def test_contains_missing_or_none_field_permit():
    rule = {"field": "title", "op": "contains", "value": "spam"}
    # A missing field and an explicit None field both "contain" nothing.
    assert kept([{"other": "x"}], rule=rule) == []
    assert kept([{"title": None}], rule=rule) == []


def test_contains_numeric_field_permit():
    rule = {"field": "n", "op": "contains", "value": "234"}
    # Numbers are stringified, not crashed on: "234" in "12345".
    assert kept([{"n": 12345}], rule=rule) == [{"n": 12345}]
    assert kept([{"n": 678}], rule=rule) == []


def test_contains_list_field_permit():
    rule = {"field": "tags", "op": "contains", "value": "a"}
    # A list field must not raise; it is matched against its string form.
    assert kept([{"tags": ["a", "b"]}], rule=rule) == [{"tags": ["a", "b"]}]
    assert kept([{"tags": ["x", "y"]}], rule=rule) == []


def test_contains_numeric_value_permit():
    # The *value* (not just the field) may be dirty (e.g. an int).
    rule = {"field": "code", "op": "contains", "value": 23}
    assert kept([{"code": "abc234"}], rule=rule) == [{"code": "abc234"}]


# ---------------------------------------------------------------------------
# doesnotcontain -- dirty fields (permit mode); semantics must be correct
# ---------------------------------------------------------------------------
def test_doesnotcontain_missing_or_none_field_permit():
    rule = {"field": "title", "op": "doesnotcontain", "value": "spam"}
    # An absent/None field does NOT contain the value -> it must be kept.
    assert kept([{"other": "x"}], rule=rule) == [{"other": "x"}]
    assert kept([{"title": None}], rule=rule) == [{"title": None}]


def test_doesnotcontain_numeric_field_permit():
    rule = {"field": "n", "op": "doesnotcontain", "value": "234"}
    # 12345 contains "234" -> dropped; 678 does not -> kept.
    assert kept([{"n": 12345}], rule=rule) == []
    assert kept([{"n": 678}], rule=rule) == [{"n": 678}]


def test_doesnotcontain_is_exact_negation_of_contains():
    items = [{"t": "kittens"}, {"t": "puppies"}, {"other": 1}, {"t": None}]
    base = {"field": "t", "value": "kit"}
    yes = kept(items, rule=dict(op="contains", **base))
    no = kept(items, rule=dict(op="doesnotcontain", **base))
    # Every item is classified by exactly one of the two operators.
    assert len(yes) + len(no) == len(items)
    for item in yes:
        assert item not in no


# ---------------------------------------------------------------------------
# matches -- dirty fields (permit mode); previously raised TypeError
# ---------------------------------------------------------------------------
def test_matches_none_field_does_not_crash():
    rule = {"field": "title", "op": "matches", "value": "wor"}
    items = [{"title": None}, {"title": "hello world"}]
    assert kept(items, rule=rule) == [{"title": "hello world"}]


def test_matches_numeric_field_does_not_crash():
    rule = {"field": "n", "op": "matches", "value": "34"}
    assert kept([{"n": 12345}], rule=rule) == [{"n": 12345}]
    assert kept([{"n": 12}], rule=rule) == []


def test_matches_list_field_does_not_crash():
    rule = {"field": "tags", "op": "matches", "value": "ab"}
    assert kept([{"tags": ["ab", "cd"]}], rule=rule) == [{"tags": ["ab", "cd"]}]


def test_matches_numeric_pattern_does_not_crash():
    # A non-string pattern (value) must also be tolerated.
    rule = {"field": "code", "op": "matches", "value": 34}
    assert kept([{"code": "x345"}], rule=rule) == [{"code": "x345"}]


# ---------------------------------------------------------------------------
# block mode parity for the string operators on dirty fields
# ---------------------------------------------------------------------------
def test_block_mode_string_ops_dirty():
    # block keeps the items that do NOT match the rule.
    dnc = {"field": "title", "op": "doesnotcontain", "value": "spam"}
    # Missing field matches doesnotcontain -> blocked (removed).
    assert kept([{"other": "x"}], rule=dnc, mode="block") == []

    mat = {"field": "title", "op": "matches", "value": "wor"}
    items = [{"title": None}, {"title": "hello world"}]
    # None doesn't match the pattern -> survives the block; "hello world" is
    # blocked. No crash either way.
    assert kept(items, rule=mat, mode="block") == [{"title": None}]

    con = {"field": "n", "op": "contains", "value": "234"}
    # 12345 contains "234" -> blocked; 99 does not -> kept.
    assert kept([{"n": 12345}, {"n": 99}], rule=con, mode="block") == [{"n": 99}]


# ---------------------------------------------------------------------------
# normal string-operator behavior must be unchanged
# ---------------------------------------------------------------------------
def test_contains_is_case_insensitive():
    rule = {"field": "title", "op": "contains", "value": "WEB"}
    items = [{"title": "Good job!"}, {"title": "Website Developer"}]
    assert kept(items, rule=rule) == [{"title": "Website Developer"}]


def test_matches_remains_case_sensitive():
    # matches uses re.search without IGNORECASE, same as before the fix.
    rule = {"field": "title", "op": "matches", "value": "Web"}
    assert kept([{"title": "a website"}], rule=rule) == []
    assert kept([{"title": "a Website"}], rule=rule) == [{"title": "a Website"}]


# ---------------------------------------------------------------------------
# numeric / date comparison operators must NOT be stringified
# ---------------------------------------------------------------------------
def test_numeric_comparison_not_lexical():
    # If operands were stringified, "10" > "5" would be False (lexical).
    rule = {"field": "n", "op": "greater", "value": "5"}
    assert kept([{"n": "10"}, {"n": "2"}], rule=rule) == [{"n": "10"}]


def test_numeric_atleast_atmost_unchanged():
    items = [{"n": i} for i in range(5)]
    assert kept(items, rule={"field": "n", "op": "atleast", "value": 3}) == [
        {"n": 3},
        {"n": 4},
    ]
    assert kept(items, rule={"field": "n", "op": "atmost", "value": 1}) == [
        {"n": 0},
        {"n": 1},
    ]


def test_date_comparison_unchanged():
    items = [{"d": "2020-01-01"}, {"d": "2023-06-01"}]
    assert kept(items, rule={"field": "d", "op": "after", "value": "2021-01-01"}) == [
        {"d": "2023-06-01"}
    ]
    assert kept(items, rule={"field": "d", "op": "before", "value": "2021-01-01"}) == [
        {"d": "2020-01-01"}
    ]


# ---------------------------------------------------------------------------
# combine / stop semantics still hold (including with a dirty field)
# ---------------------------------------------------------------------------
def test_combine_and_or_with_dirty_field():
    items = [{"t": "kittens", "n": 5}, {"n": 5}]  # 2nd item is missing "t"
    rules = [
        {"field": "t", "op": "contains", "value": "kit"},
        {"field": "n", "op": "greater", "value": 1},
    ]
    # AND: only the first item satisfies both rules.
    assert kept(items, rule=rules, combine="and") == [{"t": "kittens", "n": 5}]
    # OR: both items satisfy the numeric rule.
    assert kept(items, rule=rules, combine="or") == items


def test_stop_still_short_circuits():
    items = [{"x": i} for i in range(5)]
    rule = {"field": "x", "op": "less", "value": 2}
    assert kept(items, rule=rule, stop=True) == [{"x": 0}, {"x": 1}]


# ---------------------------------------------------------------------------
# laziness and unknown-op behavior
# ---------------------------------------------------------------------------
def test_filtering_is_lazy():
    consumed = {"n": 0}

    def source():
        for i in range(1000):
            consumed["n"] += 1
            yield {"x": i}

    rule = {"field": "x", "op": "greater", "value": -1}  # every item passes
    stream = pipe(source(), conf={"rule": rule})
    first = next(stream)

    assert dict(first) == {"x": 0}
    # The decorator peeks at most a couple of results; it must not drain the
    # entire 1000-item source just to yield the first match.
    assert consumed["n"] < 1000


def test_unknown_op_is_not_silently_swallowed():
    rule = {"field": "x", "op": "definitely_not_an_op", "value": 1}
    raised = False

    try:
        list(pipe([{"x": 1}], conf={"rule": rule}))
    except Exception:
        raised = True

    assert raised, "an unknown operator must not be swallowed into a result"


def _run_all():
    funcs = [
        v
        for k, v in sorted(globals().items())
        if k.startswith("test_") and callable(v)
    ]
    failures = 0

    for func in funcs:
        try:
            func()
        except Exception as exc:  # noqa: BLE001 - report-and-continue for CLI use
            failures += 1
            print("FAIL", func.__name__, "->", type(exc).__name__, exc)
        else:
            print("PASS", func.__name__)

    print("\n%d passed, %d failed" % (len(funcs) - failures, failures))
    return failures


if __name__ == "__main__":
    sys.exit(1 if _run_all() else 0)

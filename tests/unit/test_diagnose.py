"""Tests for flake8.main.diagnose."""
from __future__ import annotations

import os

from flake8.main.diagnose import diagnose_per_file_ignores


def test_no_rules_configured():
    """Empty per-file-ignores yields no matches for any file."""
    results = diagnose_per_file_ignores("", ["foo.py"])
    assert len(results) == 1
    assert results[0].filename == "foo.py"
    assert results[0].matched_rules == []
    assert results[0].effective_extend_ignore == []


def test_no_rules_configured_with_base_extends():
    """Base extend-ignore codes still surface even with no per-file rules."""
    results = diagnose_per_file_ignores(
        "", ["foo.py"], base_extend_ignore=["W503"],
    )
    assert results[0].matched_rules == []
    assert results[0].effective_extend_ignore == ["W503"]


def test_single_exact_match():
    """A plain filename pattern matches the same basename."""
    results = diagnose_per_file_ignores(
        "setup.py:F401,E121", ["setup.py"],
    )
    assert len(results) == 1
    r = results[0]
    assert len(r.matched_rules) == 1
    assert r.matched_rules[0].pattern == "setup.py"
    assert r.matched_rules[0].codes == ["F401", "E121"]
    assert r.effective_extend_ignore == ["E121", "F401"]


def test_glob_pattern_match():
    """A glob pattern like ``sub_dir/*`` matches files under that dir."""
    pfi = "sub_dir/*:F401"
    results = diagnose_per_file_ignores(
        pfi, [os.path.join("sub_dir", "file.py")],
    )
    assert len(results[0].matched_rules) == 1
    assert results[0].matched_rules[0].codes == ["F401"]


def test_glob_pattern_no_match():
    """A directory glob does not match files in a different directory."""
    pfi = "sub_dir/*:F401"
    results = diagnose_per_file_ignores(
        pfi, [os.path.join("other_dir", "file.py")],
    )
    assert results[0].matched_rules == []


def test_wildcard_extension_match():
    """``*.py`` matches any Python file by basename."""
    pfi = "*.py:E501"
    results = diagnose_per_file_ignores(pfi, [os.path.join("any", "dir", "x.py")])
    assert len(results[0].matched_rules) == 1
    assert results[0].matched_rules[0].codes == ["E501"]


def test_multiple_rules_matching_same_file():
    """A file can match several per-file-ignore rules; all are reported."""
    pfi = "\n".join([
        "conftest.py:F401",
        "test_*.py:E501",
    ])
    results = diagnose_per_file_ignores(pfi, ["test_foo.py", "conftest.py"])

    # test_foo.py matches only the second rule
    assert len(results[0].matched_rules) == 1
    assert results[0].matched_rules[0].pattern == "test_*.py"

    # conftest.py matches only the first rule
    assert len(results[1].matched_rules) == 1
    assert results[1].matched_rules[0].pattern == "conftest.py"


def test_codes_merged_with_base_extend_ignore():
    """Per-file codes are unioned with --extend-ignore codes."""
    pfi = "setup.py:F401"
    results = diagnose_per_file_ignores(
        pfi, ["setup.py"], base_extend_ignore=["E501", "W503"],
    )
    # sorted union
    assert results[0].effective_extend_ignore == ["E501", "F401", "W503"]


def test_duplicate_codes_deduplicated():
    """If per-file and base codes overlap, they appear only once."""
    pfi = "setup.py:F401"
    results = diagnose_per_file_ignores(
        pfi, ["setup.py"], base_extend_ignore=["F401"],
    )
    assert results[0].effective_extend_ignore == ["F401"]


def test_multiple_files_diagnosed_in_order():
    """Results come back in the same order as the filenames argument."""
    pfi = "a.py:E1\nb.py:E2\nc.py:E3"
    results = diagnose_per_file_ignores(pfi, ["c.py", "a.py", "b.py"])
    assert [r.filename for r in results] == ["c.py", "a.py", "b.py"]
    assert results[0].matched_rules[0].codes == ["E3"]
    assert results[1].matched_rules[0].codes == ["E1"]
    assert results[2].matched_rules[0].codes == ["E2"]


def test_no_match_returns_empty():
    """A file that matches no pattern gets an empty diagnosis."""
    pfi = "setup.py:F401"
    results = diagnose_per_file_ignores(pfi, ["readme.md"])
    assert results[0].matched_rules == []
    assert results[0].effective_extend_ignore == []


def test_multiple_filenames_share_codes():
    """``file1.py file2.py:E1`` assigns the same codes to both files."""
    pfi = "a.py b.py:E1,E2"
    results = diagnose_per_file_ignores(pfi, ["a.py", "b.py", "c.py"])
    assert results[0].matched_rules[0].codes == ["E1", "E2"]
    assert results[1].matched_rules[0].codes == ["E1", "E2"]
    assert results[2].matched_rules == []

#!/usr/bin/env bash
#  vim:ts=4:sts=4:sw=4:et
#
#  Tests for validate_json.py --summary mode
#
#  Self-contained: does not depend on bash-tools or tests/utils.sh

set -euo pipefail
[ -n "${DEBUG:-}" ] && set -x
srcdir="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

cd "$srcdir/..";

# ── minimal test harness ──────────────────────────────────────────────
test_count=0
fail_count=0

pass(){
    test_count=$((test_count + 1))
    echo "  PASS: $1"
}

fail(){
    test_count=$((test_count + 1))
    fail_count=$((fail_count + 1))
    echo "  FAIL: $1"
}

assert_exit(){
    local description="$1"
    local expected="$2"
    local actual="$3"
    if [ "$actual" = "$expected" ]; then
        pass "$description (exit=$actual)"
    else
        fail "$description (expected exit=$expected, got exit=$actual)"
    fi
}

assert_contains(){
    local description="$1"
    local haystack="$2"
    local needle="$3"
    if echo "$haystack" | grep -qF "$needle"; then
        pass "$description"
    else
        fail "$description (output missing: '$needle')"
    fi
}

assert_not_contains(){
    local description="$1"
    local haystack="$2"
    local needle="$3"
    if echo "$haystack" | grep -qF "$needle"; then
        fail "$description (output unexpectedly contains: '$needle')"
    else
        pass "$description"
    fi
}

# ── fixtures ──────────────────────────────────────────────────────────
data_dir="tests/data"
summary_test_dir="tests/data/summary_test"

cleanup(){
    rm -fr "$summary_test_dir"
}
trap cleanup EXIT

rm -fr "$summary_test_dir"
mkdir -p "$summary_test_dir/subdir"

# valid JSON files
echo '{"name": "test1", "value": 1}' > "$summary_test_dir/valid1.json"
echo '{"name": "test2", "value": 2}' > "$summary_test_dir/valid2.json"
echo '{"nested": {"key": "val"}}'     > "$summary_test_dir/subdir/valid3.json"

# invalid JSON files
echo 'this is not json'        > "$summary_test_dir/broken1.json"
echo '{"missing": "end quote'  > "$summary_test_dir/broken2.json"

# files that should be excluded
echo '{"excluded": true}'  > "$summary_test_dir/generated.json"
echo '{"excluded": true}'  > "$summary_test_dir/build_output.json"

echo
echo "========================================"
echo "  validate_json.py --summary tests"
echo "========================================"
echo

# ============================================================================ #
echo "── Test 1: summary mode processes ALL files (does not stop at first failure)"
set +e
output="$(python3 validate_json.py --summary \
    --exclude 'generated|build_output' \
    "$summary_test_dir" 2>&1)"
exitcode=$?
set -e
assert_exit "exit code is 2 when failures exist" 2 "$exitcode"
assert_contains "summary header present" "$output" "JSON Validation Summary"
assert_contains "passed count shown" "$output" "Passed:        3"
assert_contains "failed count shown" "$output" "Failed:        2"
assert_contains "excluded count shown" "$output" "Excluded:      2"
assert_contains "total count shown" "$output" "Total files:   7"
assert_contains "FAIL result line" "$output" "RESULT: FAIL"
assert_contains "lists broken1.json as failed" "$output" "broken1.json"
assert_contains "lists broken2.json as failed" "$output" "broken2.json"
assert_contains "lists valid1.json as passed" "$output" "valid1.json"
assert_contains "lists excluded generated.json" "$output" "generated.json"
assert_contains "lists excluded build_output.json" "$output" "build_output.json"
echo

# ============================================================================ #
echo "── Test 2: summary mode with all valid files exits 0"
output="$(python3 validate_json.py --summary \
    --exclude 'broken|generated|build_output' \
    "$summary_test_dir" 2>&1)"
exitcode=$?
assert_exit "exit code is 0 when all files pass" 0 "$exitcode"
assert_contains "RESULT: OK" "$output" "RESULT: OK"
assert_contains "Passed count" "$output" "Passed:        3"
assert_contains "Failed is zero" "$output" "Failed:        0"
echo

# ============================================================================ #
echo "── Test 3: default mode (no --summary) still stops at first failure"
set +e
output="$(python3 validate_json.py \
    --exclude 'generated|build_output' \
    "$summary_test_dir" 2>&1)"
exitcode=$?
set -e
assert_exit "default mode exits with 2 on failure" 2 "$exitcode"
assert_not_contains "no summary header in default mode" "$output" "JSON Validation Summary"
assert_not_contains "no RESULT line in default mode" "$output" "RESULT:"
echo

# ============================================================================ #
echo "── Test 4: summary mode with directory recursion"
output="$(python3 validate_json.py --summary \
    --exclude 'broken|generated|build_output' \
    "$summary_test_dir" 2>&1)"
exitcode=$?
assert_exit "recursive directory scan exits 0" 0 "$exitcode"
assert_contains "finds file in subdir" "$output" "subdir/valid3.json"
echo

# ============================================================================ #
echo "── Test 5: summary via stdin — valid JSON"
output="$(echo '{"stdin": true}' | python3 validate_json.py --summary - 2>&1)"
exitcode=$?
assert_exit "stdin valid JSON exits 0" 0 "$exitcode"
assert_contains "stdin shown as passed" "$output" "<STDIN>"
assert_contains "Passed: 1" "$output" "Passed:        1"
echo

# ============================================================================ #
echo "── Test 6: summary via stdin — invalid JSON"
set +e
output="$(echo 'not json at all' | python3 validate_json.py --summary - 2>&1)"
exitcode=$?
set -e
assert_exit "stdin invalid JSON exits 2" 2 "$exitcode"
assert_contains "stdin shown as failed" "$output" "<STDIN>"
assert_contains "Failed: 1" "$output" "Failed:        1"
assert_contains "FAIL result" "$output" "RESULT: FAIL"
echo

# ============================================================================ #
echo "── Test 7: summary via stdin — multirecord valid JSON"
output="$(printf '{"a":1}\n{"b":2}\n' | python3 validate_json.py --summary -m - 2>&1)"
exitcode=$?
assert_exit "stdin multirecord valid exits 0" 0 "$exitcode"
assert_contains "stdin shown as passed" "$output" "<STDIN>"
echo

# ============================================================================ #
echo "── Test 8: summary via stdin — multirecord with broken line"
set +e
output="$(printf '{"a":1}\nbroken line\n' | python3 validate_json.py --summary -m - 2>&1)"
exitcode=$?
set -e
assert_exit "stdin multirecord broken exits 2" 2 "$exitcode"
assert_contains "stdin shown as failed" "$output" "<STDIN>"
echo

# ============================================================================ #
echo "── Test 9: summary via stdin — blank input (/dev/null)"
set +e
output="$(python3 validate_json.py --summary - < /dev/null 2>&1)"
exitcode=$?
set -e
assert_exit "stdin blank input exits 2" 2 "$exitcode"
assert_contains "stdin shown as failed" "$output" "<STDIN>"
echo

# ============================================================================ #
echo "── Test 10: summary mode with --permit-single-quotes"
echo "{'single': 'quoted'}" > "$summary_test_dir/single_quoted.json"
output="$(python3 validate_json.py --summary -s \
    --exclude 'broken|generated|build_output' \
    "$summary_test_dir" 2>&1)"
exitcode=$?
assert_exit "single-quoted JSON accepted in summary mode" 0 "$exitcode"
assert_contains "single_quoted.json in passed list" "$output" "single_quoted.json"
rm "$summary_test_dir/single_quoted.json"
echo

# ============================================================================ #
echo "── Test 11: summary output goes to stderr, per-file output to stdout"
stdout_file="$(mktemp)"
stderr_file="$(mktemp)"
set +e
python3 validate_json.py --summary \
    --exclude 'generated|build_output' \
    "$summary_test_dir" 1>"$stdout_file" 2>"$stderr_file"
exitcode=$?
set -e
assert_exit "mixed results exit 2" 2 "$exitcode"
if grep -qF "JSON Validation Summary" "$stderr_file"; then
    pass "summary written to stderr"
else
    fail "summary NOT found on stderr"
fi
if grep -qF "JSON Validation Summary" "$stdout_file"; then
    fail "summary leaked to stdout"
else
    pass "summary not on stdout"
fi
if grep -qF "JSON OK" "$stdout_file"; then
    pass "per-file output on stdout"
else
    fail "per-file output missing from stdout"
fi
rm -f "$stdout_file" "$stderr_file"
echo

# ============================================================================ #
echo "── Test 12: summary with mix of file and directory arguments"
set +e
output="$(python3 validate_json.py --summary \
    "$data_dir/test.json" \
    --exclude 'generated|build_output' \
    "$summary_test_dir" 2>&1)"
exitcode=$?
set -e
assert_exit "file + directory args exits 2" 2 "$exitcode"
assert_contains "explicit file in passed list" "$output" "test.json"
assert_contains "directory files also processed" "$output" "valid1.json"
echo

# ============================================================================ #
echo "── Test 13: summary with all files excluded"
output="$(python3 validate_json.py --summary \
    --exclude '.*' \
    "$summary_test_dir" 2>&1)"
exitcode=$?
assert_exit "all excluded exits 0" 0 "$exitcode"
assert_contains "all excluded count" "$output" "Excluded:"
assert_contains "RESULT: OK when nothing failed" "$output" "RESULT: OK"
echo

# ============================================================================ #
echo "── Test 14: summary mode with explicit --multi-record file"
printf '{"x":1}\n{"y":2}\n' > "$summary_test_dir/multirecord.json"
output="$(python3 validate_json.py --summary -m \
    "$summary_test_dir/multirecord.json" 2>&1)"
exitcode=$?
assert_exit "multirecord file exits 0" 0 "$exitcode"
assert_contains "multirecord.json in passed" "$output" "multirecord.json"
rm "$summary_test_dir/multirecord.json"
echo

# ============================================================================ #
echo "── Test 15: default mode stdin still works (no --summary)"
output="$(echo '{"ok": true}' | python3 validate_json.py - 2>&1)"
exitcode=$?
assert_exit "default stdin valid exits 0" 0 "$exitcode"
assert_contains "default stdin valid output" "$output" "JSON OK"
assert_not_contains "no summary in default mode" "$output" "JSON Validation Summary"
echo

# ============================================================================ #
# Summary
echo "========================================"
echo "  Results: $test_count tests, $fail_count failures"
echo "========================================"
echo

if [ "$fail_count" -gt 0 ]; then
    exit 1
fi

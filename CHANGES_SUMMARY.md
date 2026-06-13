# Summary of Changes to check_jenkins_job_exists.py

## Overview
Extended the Jenkins job existence check plugin to support regex pattern matching against job fullnames, in addition to the existing exact-match `--job` option. This is particularly useful for folder/multibranch jobs with paths like `team/service/release-2026`.

## Changes Made

### 1. check_jenkins_job_exists.py
**Version:** 0.1 → 0.2

**New Features:**
- Added `--regex` / `-r` option to match job fullnames using Python regex patterns
- Regex matching uses `re.search()` (partial match anywhere in fullname)
- When matches found: reports count and lists up to 10 matched job names
- When no matches: sets CRITICAL status with "no jobs matched!" message
- Validates regex pattern syntax at option processing time (raises CRITICAL if invalid)
- `--job` and `--regex` are mutually exclusive (raises CRITICAL if both provided)

**Modified Methods:**
- `__init__()`: Added `self.regex = None` attribute
- `add_options()`: Added `--regex` option
- `process_options()`:
  - Validates mutual exclusion of `--job` and `--regex`
  - Compiles and validates regex pattern if provided
  - Updates message prefix to show regex pattern being matched
- `run()`:
  - New regex matching branch that fetches all jobs and filters by pattern
  - Falls back to exact match via `job_exists()` when `--regex` not used
  - Preserves existing `--list` and `--job` behavior unchanged

**Imports:**
- Added `import re` for regex support

### 2. test_check_jenkins_job_exists.py (NEW)
Comprehensive unit test suite using mock Jenkins return values.

**Test Classes:**
- `TestExactMatch`: Verifies existing `--job` functionality still works
- `TestRegexMatch`: Tests new regex matching (single/multiple matches, no match, partial match, case sensitivity)
- `TestMutualExclusion`: Ensures `--job` and `--regex` cannot be used together
- `TestInvalidRegex`: Verifies invalid regex patterns are caught early
- `TestListJobs`: Confirms `--list` remains independent

**Mock Infrastructure:**
- `MockJenkins`: Simulates `python-jenkins` library server with configurable job lists
- `MockRestNagiosPlugin`: Minimal stand-in for `harisekhon.RestNagiosPlugin`
- Uses `importlib.util` for modern Python 3.12+ compatibility (no deprecated `imp` module)

**Test Results:**
```
Ran 10 tests in 0.000s
OK
```

## Usage Examples

### Exact match (existing behavior)
```bash
./check_jenkins_job_exists.py -H jenkins.example.com --job my-job
# Output: Jenkins job 'my-job' exists
```

### Regex match (new feature)
```bash
# Match any release branch from 2026
./check_jenkins_job_exists.py -H jenkins.example.com --regex 'team/service/release-2026'
# Output: Jenkins job matching 'team/service/release-2026' 1 matched: team/service/release-2026

# Match multiple release versions
./check_jenkins_job_exists.py -H jenkins.example.com --regex 'release-\d{4}'
# Output: Jenkins job matching 'release-\d{4}' 3 matched: team/service/release-2025, team/service/release-2026, platform/api/release-2026

# No match → CRITICAL (exit code 2)
./check_jenkins_job_exists.py -H jenkins.example.com --regex 'nonexistent/pattern'
# Output: Jenkins job matching 'nonexistent/pattern' no jobs matched!
# Exit code: 2 (CRITICAL)
```

### List jobs (unchanged)
```bash
./check_jenkins_job_exists.py -H jenkins.example.com --list
# Output: Jenkins Jobs:
#         team/service/release-2026
#         team/service/main
#         ...
# Exit code: 3 (UNKNOWN)
```

## Backward Compatibility
- All existing functionality preserved
- `--job` option works exactly as before (exact match)
- `--list` option unchanged
- Authentication methods unchanged (username/password or API token)
- Exit codes unchanged (OK=0, WARNING=1, CRITICAL=2, UNKNOWN=3)

## Testing
Run the test suite:
```bash
python3 test_check_jenkins_job_exists.py -v
```

All tests use mock Jenkins return values, so no actual Jenkins server is required.

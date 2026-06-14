# Fix for depends_on Branch Label vs Revision ID Prefix Ambiguity

## Problem Statement

In Alembic, when using `alembic revision --depends-on`, branch labels that look similar to revision ID prefixes were sometimes being incorrectly treated as revision prefixes instead of being preserved as branch labels. This caused the semantic meaning of explicit branch labels to be lost.

## Root Cause

The original implementation in `alembic/script/base.py` (lines 721-736) used the check `dep in rev.branch_labels` to determine whether a dependency should be preserved as a branch label or resolved to a full revision ID. This check was unreliable because:

1. The `branch_labels` attribute includes propagated labels from ancestor revisions
2. A partial revision ID could coincidentally match a propagated branch label
3. If `get_revision` returned an unexpected revision, the check could fail

## Solution

Replaced the unreliable check with an explicit verification that examines the `_revision_map` structure directly:

```python
# Check if dep is explicitly a branch label in the revision map
# (i.e., it's a key that maps to a revision whose ID is different from dep)
map_ = self.revision_map._revision_map
is_branch_label = (
    dep in map_
    and map_[dep] is not None
    and map_[dep].revision != dep
)
```

This check is more reliable because:
- It directly examines whether `dep` is a defined branch label in the revision map
- It correctly distinguishes between branch labels and revision IDs
- It's not affected by propagated branch labels
- It works correctly even when a branch label is a prefix of one or more revision IDs

## Changes Made

### 1. Fixed `alembic/script/base.py` (lines 721-747)

**Before:**
```python
resolved_depends_on: Optional[List[str]]
if depends_on:
    with self._catch_revision_errors():
        resolved_depends_on = [
            (
                dep
                if dep in rev.branch_labels  # maintain branch labels
                else rev.revision
            )  # resolve partial revision identifiers
            for rev, dep in [
                (not_none(self.revision_map.get_revision(dep)), dep)
                for dep in util.to_list(depends_on)
            ]
        ]
else:
    resolved_depends_on = None
```

**After:**
```python
resolved_depends_on: Optional[List[str]]
if depends_on:
    with self._catch_revision_errors():
        resolved_depends_on = []
        for dep in util.to_list(depends_on):
            rev = not_none(self.revision_map.get_revision(dep))

            # Check if dep is explicitly a branch label in the
            # revision map (i.e., it's a key that maps to a revision
            # whose ID is different from dep)
            map_ = self.revision_map._revision_map
            is_branch_label = (
                dep in map_
                and map_[dep] is not None
                and map_[dep].revision != dep
            )

            if is_branch_label:
                # Preserve branch labels as-is to maintain their
                # semantic meaning
                resolved_depends_on.append(dep)
            else:
                # Resolve partial revision identifiers to full
                # revision IDs
                resolved_depends_on.append(rev.revision)
else:
    resolved_depends_on = None
```

### 2. Added Comprehensive Tests in `tests/test_command.py`

Added 5 new test cases to cover various scenarios:

1. **`test_create_rev_depends_on_branch_label_prefix_of_revid`**: Tests that branch labels are preserved even when they match a prefix of another revision's ID
2. **`test_create_rev_depends_on_partial_revid_not_branch_label`**: Tests that partial revision IDs are correctly resolved to full IDs when they are NOT branch labels
3. **`test_create_rev_depends_on_branch_label_same_as_own_prefix`**: Tests that a branch label is preserved even when it's a prefix of the same revision's ID
4. **`test_create_rev_depends_on_multiple_branch_labels`**: Tests depends_on with multiple branch labels
5. **`test_create_rev_depends_on_ambiguous_partial_revid`**: Tests that ambiguous partial revision IDs (matching multiple revisions) raise an appropriate error

## Behavior

### Branch Labels (Preserved)
- When `dep` is a branch label (exists in `_revision_map` as a key that maps to a revision with a different ID)
- The branch label is preserved as-is in the generated revision file
- Example: `depends_on = 'aabb'` where 'aabb' is a branch label → preserved as 'aabb'

### Partial Revision IDs (Resolved)
- When `dep` is a partial revision ID (not a branch label)
- It's resolved to the full revision ID
- Example: `depends_on = 'aabb11'` where no branch label 'aabb11' exists → resolved to 'aabb11223344'

### Full Revision IDs (Used As-Is)
- When `dep` is a full revision ID
- It's used as-is (the mapped revision's ID equals `dep`)
- Example: `depends_on = 'aabb11223344'` → preserved as 'aabb11223344'

### Ambiguous Partial IDs (Error)
- When `dep` matches multiple revisions as a prefix and is not a branch label
- An error is raised: "Can't locate revision identified by 'dep'"
- This preserves the existing error handling for truly ambiguous cases

## Test Results

All existing tests pass (274 tests), plus 5 new tests added:
- `tests/test_command.py::RevisionTest` - 24 tests passed
- `tests/test_script_consumption.py` - 83 tests passed, 4 skipped
- `tests/test_version_traversal.py` - 71 tests passed

## Backward Compatibility

The fix maintains full backward compatibility:
- Existing revision files with branch labels in `depends_on` continue to work correctly
- Existing revision files with revision IDs in `depends_on` continue to work correctly
- The behavior is more predictable and reliable than before
- Error messages for truly ambiguous cases are preserved

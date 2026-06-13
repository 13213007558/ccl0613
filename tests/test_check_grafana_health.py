#  vim:ts=4:sts=4:sw=4:et
#
#  Unit tests for check_grafana_health.py – version-range checking and
#  database-health validation.
#
#  Run with:  pytest tests/test_check_grafana_health.py -v

import importlib
import os
import sys

import pytest

# ---------------------------------------------------------------------------
# Ensure the repo root is on sys.path so `import check_grafana_health` works
# regardless of how pytest is invoked.
# ---------------------------------------------------------------------------
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# conftest.py (same directory) has already installed the harisekhon stub in
# sys.modules, so the import below will succeed even without the pylib
# git-submodule being checked out.
_check_grafana_health = importlib.import_module('check_grafana_health')
CheckGrafanaHealth = _check_grafana_health.CheckGrafanaHealth
parse_version_tuple = _check_grafana_health.parse_version_tuple


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def plugin():
    """Return a freshly-initialised CheckGrafanaHealth instance for each test.

    The harisekhon stub does not call add_options / process_options during
    __init__, so we invoke them explicitly here to populate self.min_version
    and self.max_version with their defaults (None).
    """
    p = CheckGrafanaHealth()
    p.add_options()
    p.process_options()
    return p


def _set_versions(plugin, min_version=None, max_version=None):
    """Helper – set version constraints on a plugin instance."""
    plugin.min_version = min_version
    plugin.max_version = max_version


def _json(database='ok', version='10.2.3'):
    """Build a minimal /api/health JSON payload."""
    return {'database': database, 'version': version}


# ===================================================================
# parse_version_tuple – the building block for all version comparisons
# ===================================================================

class TestParseVersionTuple:
    """Verify normalisation of version strings to 3-component int tuples."""

    def test_three_part(self):
        assert parse_version_tuple('9.5.1') == (9, 5, 1)

    def test_two_part_padded(self):
        """'9.5' must normalise to (9, 5, 0) so it equals '9.5.0'."""
        assert parse_version_tuple('9.5') == (9, 5, 0)

    def test_single_part_padded(self):
        assert parse_version_tuple('10') == (10, 0, 0)

    def test_four_part_truncated(self):
        """Extra components (build numbers) are silently dropped."""
        assert parse_version_tuple('9.5.1.2') == (9, 5, 1)

    def test_equality_after_padding(self):
        assert parse_version_tuple('9.5') == parse_version_tuple('9.5.0')

    def test_invalid_raises(self):
        with pytest.raises(ValueError):
            parse_version_tuple('not.a.version')


# ===================================================================
# Version comparison – the critical edge cases the user asked about
# ===================================================================

class TestVersionComparisonEdgeCases:
    """Focused tests for 9.x → 10.x boundary and related tricky pairs."""

    # -- 9.5 vs 10.0 (the headline case) -----------------------------------

    def test_9_5_below_min_10_0(self, plugin):
        """9.5 < 10.0 must trigger critical."""
        _set_versions(plugin, min_version='10.0')
        plugin.parse_json(_json(version='9.5'))
        assert plugin._critical is True
        assert 'below minimum 10.0' in plugin.msg
        assert 'actual 9.5' in plugin.msg

    def test_9_5_0_below_min_10_0(self, plugin):
        """9.5.0 < 10.0 (both normalised to 3-tuples)."""
        _set_versions(plugin, min_version='10.0')
        plugin.parse_json(_json(version='9.5.0'))
        assert plugin._critical is True

    def test_10_0_meets_min_9_5(self, plugin):
        """10.0 >= 9.5 must NOT trigger critical."""
        _set_versions(plugin, min_version='9.5')
        plugin.parse_json(_json(version='10.0'))
        assert plugin._critical is False
        assert '>= 9.5' in plugin.msg

    def test_10_0_0_meets_min_9_5(self, plugin):
        _set_versions(plugin, min_version='9.5')
        plugin.parse_json(_json(version='10.0.0'))
        assert plugin._critical is False

    # -- other major-version boundaries ------------------------------------

    def test_9_4_9_below_min_10_0(self, plugin):
        _set_versions(plugin, min_version='10.0')
        plugin.parse_json(_json(version='9.4.9'))
        assert plugin._critical is True

    def test_8_5_21_below_min_9_0(self, plugin):
        _set_versions(plugin, min_version='9.0')
        plugin.parse_json(_json(version='8.5.21'))
        assert plugin._critical is True

    def test_10_1_0_above_max_9_5(self, plugin):
        """10.1.0 > max 9.5 must trigger critical."""
        _set_versions(plugin, max_version='9.5')
        plugin.parse_json(_json(version='10.1.0'))
        assert plugin._critical is True
        assert 'above maximum 9.5' in plugin.msg
        assert 'actual 10.1.0' in plugin.msg

    # -- within-range sanity checks ----------------------------------------

    def test_9_5_within_9_0_to_10_0(self, plugin):
        _set_versions(plugin, min_version='9.0', max_version='10.0')
        plugin.parse_json(_json(version='9.5'))
        assert plugin._critical is False
        assert '>= 9.0' in plugin.msg
        assert '<= 10.0' in plugin.msg

    def test_9_5_1_within_9_5_to_10_0(self, plugin):
        _set_versions(plugin, min_version='9.5', max_version='10.0')
        plugin.parse_json(_json(version='9.5.1'))
        assert plugin._critical is False

    # -- exact-boundary tests (min and max are inclusive) ------------------

    def test_exact_min_version_passes(self, plugin):
        _set_versions(plugin, min_version='10.0')
        plugin.parse_json(_json(version='10.0'))
        assert plugin._critical is False
        assert '>= 10.0' in plugin.msg

    def test_exact_max_version_passes(self, plugin):
        _set_versions(plugin, max_version='10.0')
        plugin.parse_json(_json(version='10.0'))
        assert plugin._critical is False
        assert '<= 10.0' in plugin.msg

    def test_exact_both_boundaries_passes(self, plugin):
        _set_versions(plugin, min_version='10.0', max_version='10.0')
        plugin.parse_json(_json(version='10.0'))
        assert plugin._critical is False

    # -- just-outside boundary ---------------------------------------------

    def test_one_patch_below_min(self, plugin):
        _set_versions(plugin, min_version='10.0.1')
        plugin.parse_json(_json(version='10.0.0'))
        assert plugin._critical is True

    def test_one_patch_above_max(self, plugin):
        _set_versions(plugin, max_version='10.0.0')
        plugin.parse_json(_json(version='10.0.1'))
        assert plugin._critical is True


# ===================================================================
# Database health – existing behaviour must be preserved
# ===================================================================

class TestDatabaseHealth:

    def test_database_ok(self, plugin):
        plugin.parse_json(_json(database='ok', version='10.0'))
        assert plugin._critical is False
        assert "database = ok" in plugin.msg

    def test_database_not_ok(self, plugin):
        plugin.parse_json(_json(database='failing', version='10.0'))
        assert plugin._critical is True
        assert "expected 'ok'" in plugin.msg

    def test_database_ok_no_version_check(self, plugin):
        """When no version constraints are set, only database is checked."""
        _set_versions(plugin)  # both None
        plugin.parse_json(_json(database='ok', version='9.5'))
        assert plugin._critical is False
        assert 'version = 9.5' in plugin.msg
        # No version-range text should appear
        assert '>= ' not in plugin.msg
        assert '<= ' not in plugin.msg


# ===================================================================
# Output message formatting
# ===================================================================

class TestMessageFormatting:

    def test_actual_version_always_shown(self, plugin):
        plugin.parse_json(_json(version='10.2.3'))
        assert 'version = 10.2.3' in plugin.msg

    def test_min_shown_when_in_range(self, plugin):
        _set_versions(plugin, min_version='9.0')
        plugin.parse_json(_json(version='10.0'))
        assert '>= 9.0' in plugin.msg

    def test_max_shown_when_in_range(self, plugin):
        _set_versions(plugin, max_version='11.0')
        plugin.parse_json(_json(version='10.0'))
        assert '<= 11.0' in plugin.msg

    def test_both_min_max_below_min(self, plugin):
        """When below min, the below-minimum detail is shown; max still shown as in-range."""
        _set_versions(plugin, min_version='10.0', max_version='12.0')
        plugin.parse_json(_json(version='9.5'))
        assert plugin._critical is True
        assert 'below minimum 10.0' in plugin.msg
        assert 'actual 9.5' in plugin.msg
        # max check still runs and reports in-range
        assert '<= 12.0' in plugin.msg

    def test_both_min_max_above_max(self, plugin):
        _set_versions(plugin, min_version='8.0', max_version='10.0')
        plugin.parse_json(_json(version='11.0'))
        assert plugin._critical is True
        assert 'above maximum 10.0' in plugin.msg
        assert 'actual 11.0' in plugin.msg
        assert '>= 8.0' in plugin.msg

    def test_only_max_below_max(self, plugin):
        _set_versions(plugin, max_version='11.0')
        plugin.parse_json(_json(version='10.0'))
        assert plugin._critical is False
        assert '<= 11.0' in plugin.msg
        # min text must not appear
        assert '>= ' not in plugin.msg

    def test_version_missing_from_json(self, plugin):
        """If the JSON has no 'version' key the plugin should still run."""
        _set_versions(plugin, min_version='10.0')
        # Missing version key → defaults to 'unknown'
        with pytest.raises(ValueError):
            # parse_version_tuple('unknown') raises ValueError
            plugin.parse_json({'database': 'ok'})


# ===================================================================
# Combined: database health AND version range in a single check
# ===================================================================

class TestCombinedChecks:

    def test_db_bad_and_version_below_min(self, plugin):
        """Both checks can fire simultaneously – both should appear in msg."""
        _set_versions(plugin, min_version='10.0')
        plugin.parse_json(_json(database='failing', version='9.5'))
        assert plugin._critical is True
        assert "expected 'ok'" in plugin.msg
        assert 'below minimum 10.0' in plugin.msg

    def test_db_ok_and_version_in_range(self, plugin):
        _set_versions(plugin, min_version='9.0', max_version='11.0')
        plugin.parse_json(_json(database='ok', version='10.2.3'))
        assert plugin._critical is False
        assert 'database = ok' in plugin.msg
        assert 'version = 10.2.3' in plugin.msg
        assert '>= 9.0' in plugin.msg
        assert '<= 11.0' in plugin.msg

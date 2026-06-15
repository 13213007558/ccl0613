"""Tests for the makeExtension private compatibility path (Zensical entry point)."""

from __future__ import annotations

import pytest

from mkdocstrings import makeExtension
from mkdocstrings._internal import extension as _mod
from mkdocstrings._internal.extension import _reset


@pytest.fixture(autouse=True)
def _clean_globals():
    """Reset module-level caches before and after each test."""
    _reset()
    yield
    _reset()


def test_first_call_creates_globals() -> None:
    """Assert that the first call to makeExtension populates the global caches."""
    ext = makeExtension()

    assert _mod._AUTOREFS is not None
    assert _mod._HANDLERS is not None
    assert _mod._CACHE_KEY is not None
    assert ext._handlers is _mod._HANDLERS
    assert ext._autorefs is _mod._AUTOREFS


def test_same_config_reuses_cache() -> None:
    """Assert that calling makeExtension twice with the same config reuses cached objects."""
    ext1 = makeExtension()
    ext2 = makeExtension()
    assert ext1._handlers is ext2._handlers
    assert ext1._autorefs is ext2._autorefs


def test_changed_handlers_refreshes() -> None:
    """Assert that changing the handlers config invalidates the cache."""
    ext1 = makeExtension(handlers={"python": {"options": {"show_source": True}}})
    handlers_1 = ext1._handlers

    ext2 = makeExtension(handlers={"python": {"options": {"show_source": False}}})
    handlers_2 = ext2._handlers

    assert handlers_1 is not handlers_2


def test_changed_markdown_extensions_refreshes() -> None:
    """Assert that changing markdown_extensions invalidates the cache."""
    ext1 = makeExtension(markdown_extensions=["toc"])
    handlers_1 = ext1._handlers

    ext2 = makeExtension(markdown_extensions=["toc", "footnotes"])
    handlers_2 = ext2._handlers

    assert handlers_1 is not handlers_2


def test_changed_locale_refreshes() -> None:
    """Assert that changing locale invalidates the cache."""
    ext1 = makeExtension(locale="en")
    handlers_1 = ext1._handlers

    ext2 = makeExtension(locale="fr")
    handlers_2 = ext2._handlers

    assert handlers_1 is not handlers_2


def test_changed_custom_templates_refreshes() -> None:
    """Assert that changing custom_templates invalidates the cache."""
    ext1 = makeExtension(custom_templates="/tmp/templates_v1")
    handlers_1 = ext1._handlers

    ext2 = makeExtension(custom_templates="/tmp/templates_v2")
    handlers_2 = ext2._handlers

    assert handlers_1 is not handlers_2


def test_changed_config_file_path_refreshes() -> None:
    """Assert that changing config_file_path invalidates the cache."""
    ext1 = makeExtension(config_file_path="/project/mkdocs.yml")
    handlers_1 = ext1._handlers

    ext2 = makeExtension(config_file_path="/project/zensical.toml")
    handlers_2 = ext2._handlers

    assert handlers_1 is not handlers_2


def test_changed_default_handler_refreshes() -> None:
    """Assert that changing default_handler invalidates the cache."""
    ext1 = makeExtension(default_handler="python")
    handlers_1 = ext1._handlers

    ext2 = makeExtension(default_handler="crystal")
    handlers_2 = ext2._handlers

    assert handlers_1 is not handlers_2


def test_reset_clears_cache() -> None:
    """Assert that _reset() clears all globals including the cache key."""
    makeExtension()

    assert _mod._AUTOREFS is not None
    assert _mod._HANDLERS is not None
    assert _mod._CACHE_KEY is not None

    _reset()

    assert _mod._AUTOREFS is None
    assert _mod._HANDLERS is None
    assert _mod._CACHE_KEY is None


def test_none_params_use_defaults_and_cache() -> None:
    """Assert that calling with all-None params works and caches consistently."""
    ext1 = makeExtension()
    ext2 = makeExtension()
    # Both should reuse the same cached objects.
    assert ext1._handlers is ext2._handlers
    assert ext1._autorefs is ext2._autorefs


def test_non_config_params_do_not_invalidate() -> None:
    """Assert that changing inventory_project/inventory_version does NOT invalidate cache.

    These params are not part of the cache key (they don't affect handler configuration).
    """
    ext1 = makeExtension(inventory_project="ProjA", inventory_version="1.0")
    ext2 = makeExtension(inventory_project="ProjB", inventory_version="2.0")
    # Cache should be reused because these are not cache-keyed params.
    assert ext1._handlers is ext2._handlers


def test_cache_key_stability_with_markdown_extension_objects() -> None:
    """Assert that passing Extension objects in markdown_extensions produces a stable cache key.

    Extension objects aren't JSON-serializable, so they're converted via str().
    Two calls with equivalent Extension instances should still hit the cache.
    """
    from markdown.extensions.toc import TocExtension

    ext1 = makeExtension(markdown_extensions=[TocExtension()])
    ext2 = makeExtension(markdown_extensions=[TocExtension()])
    assert ext1._handlers is ext2._handlers

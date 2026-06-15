"""Tests for the inventory module."""

from __future__ import annotations

from io import BytesIO
from os.path import join
from pathlib import Path

import pytest
from mkdocs.commands.build import build
from mkdocs.config import load_config

from mkdocstrings import Inventory, InventoryItem


@pytest.mark.parametrize(
    "our_inv",
    [
        Inventory(),
        Inventory([InventoryItem(name="object_path", domain="py", role="obj", uri="page_url")]),
        Inventory([InventoryItem(name="object_path", domain="py", role="obj", uri="page_url#object_path")]),
        Inventory([InventoryItem(name="object_path", domain="py", role="obj", uri="page_url#other_anchor")]),
        Inventory([InventoryItem(name="o", domain="py", role="obj", uri="u#o", dispname="first line\nsecond line")]),
    ],
)
def test_sphinx_load_inventory_file(our_inv: Inventory) -> None:
    """Perform the 'live' inventory load test."""
    sphinx = pytest.importorskip("sphinx.util.inventory", reason="Sphinx is not installed")

    buffer = BytesIO(our_inv.format_sphinx())
    sphinx_inv = sphinx.InventoryFile.load(buffer, "", join)

    sphinx_inv_length = sum(len(sphinx_inv[key]) for key in sphinx_inv)
    assert sphinx_inv_length == len(our_inv.values())

    for item in our_inv.values():
        assert item.name in sphinx_inv[f"{item.domain}:{item.role}"]


def test_sphinx_load_mkdocstrings_inventory_file() -> None:
    """Perform the 'live' inventory load test on mkdocstrings own inventory."""
    sphinx = pytest.importorskip("sphinx.util.inventory", reason="Sphinx is not installed")

    mkdocs_config = load_config()
    mkdocs_config["plugins"].run_event("startup", command="build", dirty=False)
    try:
        build(mkdocs_config)
    finally:
        mkdocs_config["plugins"].run_event("shutdown")
    own_inv = mkdocs_config["plugins"]["mkdocstrings"].handlers.inventory

    with Path("site/objects.inv").open("rb") as fp:
        sphinx_inv = sphinx.InventoryFile.load(fp, "", join)

    sphinx_inv_length = sum(len(sphinx_inv[key]) for key in sphinx_inv)
    assert sphinx_inv_length == len(own_inv.values())

    for item in own_inv.values():
        assert item.name in sphinx_inv[f"{item.domain}:{item.role}"]


@pytest.mark.parametrize(
    "our_inv",
    [
        Inventory(),
        Inventory([InventoryItem(name="object_path", domain="py", role="obj", uri="page_url")]),
        Inventory([InventoryItem(name="object_path", domain="py", role="obj", uri="page_url#object_path")]),
        Inventory([InventoryItem(name="object_path", domain="py", role="obj", uri="page_url#other_anchor")]),
        Inventory([InventoryItem(name="o", domain="py", role="obj", uri="u#o", dispname="first line\nsecond line")]),
    ],
)
def test_mkdocstrings_roundtrip_inventory_file(our_inv: Inventory) -> None:
    """Save some inventory files, then load them in again."""
    buffer = BytesIO(our_inv.format_sphinx())
    round_tripped = Inventory.parse_sphinx(buffer)

    assert our_inv.keys() == round_tripped.keys()
    for key, value in our_inv.items():
        round_tripped_item = round_tripped[key]
        assert round_tripped_item.name == value.name
        assert round_tripped_item.domain == value.domain
        assert round_tripped_item.role == value.role
        assert round_tripped_item.uri == value.uri
        assert round_tripped_item.priority == value.priority
        assert round_tripped_item.dispname == value.dispname.splitlines()[0]


# ---------------------------------------------------------------------------
# Filtering tests
# ---------------------------------------------------------------------------


def _make_mixed_inventory() -> Inventory:
    """Create an inventory with items spanning multiple domains and roles."""
    return Inventory(
        [
            InventoryItem(name="py_cls", domain="py", role="class", uri="api.html#py_cls"),
            InventoryItem(name="py_func", domain="py", role="function", uri="api.html#py_func"),
            InventoryItem(name="py_mod", domain="py", role="module", uri="api.html#py_mod"),
            InventoryItem(name="js_func", domain="js", role="function", uri="js.html#js_func"),
            InventoryItem(name="js_cls", domain="js", role="class", uri="js.html#js_cls"),
            InventoryItem(name="c_func", domain="c", role="function", uri="c.html#c_func"),
        ],
    )


def test_format_sphinx_default_exports_everything() -> None:
    """Calling format_sphinx() without arguments must export all items (backward-compatible)."""
    inv = _make_mixed_inventory()
    buf = BytesIO(inv.format_sphinx())
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 6
    assert set(loaded.keys()) == {"py_cls", "py_func", "py_mod", "js_func", "js_cls", "c_func"}


def test_format_sphinx_filter_by_domain() -> None:
    """format_sphinx(domains=[...]) must only include items from the given domain(s)."""
    inv = _make_mixed_inventory()

    buf = BytesIO(inv.format_sphinx(domains=["py"]))
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 3
    assert set(loaded.keys()) == {"py_cls", "py_func", "py_mod"}

    buf = BytesIO(inv.format_sphinx(domains=["js", "c"]))
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 3
    assert set(loaded.keys()) == {"js_func", "js_cls", "c_func"}


def test_format_sphinx_filter_by_role() -> None:
    """format_sphinx(roles=[...]) must only include items with the given role(s)."""
    inv = _make_mixed_inventory()

    buf = BytesIO(inv.format_sphinx(roles=["function"]))
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 3
    assert set(loaded.keys()) == {"py_func", "js_func", "c_func"}

    buf = BytesIO(inv.format_sphinx(roles=["class"]))
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 2
    assert set(loaded.keys()) == {"py_cls", "js_cls"}


def test_format_sphinx_filter_by_domain_and_role() -> None:
    """format_sphinx(domains=[...], roles=[...]) must apply both filters (intersection)."""
    inv = _make_mixed_inventory()

    buf = BytesIO(inv.format_sphinx(domains=["py"], roles=["class", "function"]))
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 2
    assert set(loaded.keys()) == {"py_cls", "py_func"}


def test_format_sphinx_filter_no_match() -> None:
    """When no items match the filter the output must still be a valid Sphinx v2 inventory."""
    inv = _make_mixed_inventory()

    buf = BytesIO(inv.format_sphinx(domains=["nonexistent"]))
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 0


def test_format_sphinx_filter_empty_collection_means_no_match() -> None:
    """An empty collection must match nothing (unlike None which means 'all')."""
    inv = _make_mixed_inventory()

    buf = BytesIO(inv.format_sphinx(domains=[]))
    loaded = Inventory.parse_sphinx(buf)
    assert len(loaded) == 0


def test_format_sphinx_filter_is_valid_sphinx_v2() -> None:
    """Filtered output must still be a valid Sphinx inventory v2 loadable by Sphinx itself."""
    sphinx = pytest.importorskip("sphinx.util.inventory", reason="Sphinx is not installed")
    inv = _make_mixed_inventory()

    buf = BytesIO(inv.format_sphinx(domains=["py"], roles=["class"]))
    sphinx_inv = sphinx.InventoryFile.load(buf, "", join)

    assert len(sphinx_inv) == 1
    assert "py:class" in sphinx_inv
    assert "py_cls" in sphinx_inv["py:class"]


def test_format_sphinx_filter_does_not_mutate_inventory() -> None:
    """Filtering must not remove items from the underlying Inventory dict."""
    inv = _make_mixed_inventory()
    original_keys = set(inv.keys())

    # Run a filtered export.
    inv.format_sphinx(domains=["py"])

    # The internal dict must be unchanged.
    assert set(inv.keys()) == original_keys
    assert len(inv) == 6

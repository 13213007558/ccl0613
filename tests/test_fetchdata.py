# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_fetchdata
~~~~~~~~~~~~~~~~~~~~

Regression tests for riko.modules.fetchdata covering:
- JSON root arrays (the data source itself is [...] rather than {...})
- URLs with query strings such as ``data.json?download=1``
"""
import json
import os
import shutil
import tempfile

from riko import get_path
from riko.modules.fetchdata import pipe


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _tmp_json_url(data, suffix=".json"):
    """Write *data* to a temp JSON file and return a file:// URL."""
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    return "file://" + path, path


# ---------------------------------------------------------------------------
# Root-array JSON tests
# ---------------------------------------------------------------------------

class TestRootArrayJson:
    """When the JSON source is a root-level array, ``path='item'`` must
    iterate over every element — not silently return only the first one.
    """

    def setup_method(self):
        self.url, self.path = _tmp_json_url([
            {"title": "Alpha", "id": 1},
            {"title": "Beta", "id": 2},
            {"title": "Gamma", "id": 3},
        ])

    def teardown_method(self):
        os.unlink(self.path)

    def test_path_item_returns_all_elements(self):
        conf = {"url": self.url, "path": "item"}
        results = list(pipe(conf=conf))
        assert len(results) == 3
        assert [r["title"] for r in results] == ["Alpha", "Beta", "Gamma"]

    def test_path_item_first_element(self):
        conf = {"url": self.url, "path": "item"}
        first = next(pipe(conf=conf))
        assert first["title"] == "Alpha"

    def test_no_path_returns_all_elements(self):
        conf = {"url": self.url}
        results = list(pipe(conf=conf))
        assert len(results) == 3
        assert results[0]["id"] == 1

    def test_static_root_array_file(self):
        """Use the bundled root_array.json test fixture."""
        conf = {"url": get_path("root_array.json"), "path": "item"}
        results = list(pipe(conf=conf))
        assert len(results) == 3
        assert results[0]["title"] == "Root Item 1"
        assert results[-1]["title"] == "Root Item 3"


# ---------------------------------------------------------------------------
# Query-string URL tests
# ---------------------------------------------------------------------------

class TestQueryStringUrl:
    """URLs like ``data.json?download=1`` must still be detected as JSON."""

    def setup_method(self):
        # Copy gigs.json to a temp location so we can append a fake query
        src = get_path("gigs.json").replace("file://", "")
        fd, tmp = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        shutil.copy(src, tmp)
        self.clean_path = tmp

    def teardown_method(self):
        os.unlink(self.clean_path)

    def test_json_url_with_query_string(self):
        url = "file://" + self.clean_path + "?download=1"
        conf = {"url": url, "path": "value.items"}
        first = next(pipe(conf=conf))
        assert first["title"] == "Business System Analyst"

    def test_json_url_with_multiple_query_params(self):
        url = "file://" + self.clean_path + "?format=json&download=1"
        conf = {"url": url, "path": "value.items"}
        results = list(pipe(conf=conf))
        assert len(results) == 49

    def test_json_url_with_fragment(self):
        url = "file://" + self.clean_path + "#section"
        conf = {"url": url, "path": "value.items"}
        first = next(pipe(conf=conf))
        assert first["title"] == "Business System Analyst"


# ---------------------------------------------------------------------------
# Existing functionality must remain intact
# ---------------------------------------------------------------------------

class TestExistingBehavior:
    """Ensure XML and value.items JSON examples still work."""

    def test_nested_json_value_items(self):
        conf = {"url": get_path("gigs.json"), "path": "value.items"}
        first = next(pipe(conf=conf))
        assert first["title"] == "Business System Analyst"

    def test_nested_json_full_length(self):
        conf = {"url": get_path("gigs.json"), "path": "value.items"}
        results = list(pipe(conf=conf))
        assert len(results) == 49

    def test_xml_with_path(self):
        conf = {"url": get_path("places.xml"), "path": "appointment"}
        first = next(pipe(conf=conf))
        assert first["subject"] == "Bring pizza home"

    def test_xml_empty_path(self):
        conf = {"url": get_path("places.xml"), "path": ""}
        first = next(pipe(conf=conf))
        assert first["reminder"] == "15"

    def test_xml_nested_path(self):
        conf = {"url": get_path("schools.xml"), "path": "data.row"}
        first = next(pipe(conf=conf))
        assert first["district_name"] == "Turkana"

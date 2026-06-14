# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_fetchpage
~~~~~~~~~~~~~~~~~~~~

Tests for riko.modules.fetchpage
"""
from riko.modules.fetchpage import get_string


class TestGetString(object):
    """Tests for get_string function"""

    def test_missing_start_marker(self):
        """When start marker is not found, should return empty"""
        content = "<html><body>Hello World</body></html>"
        result = get_string(content, "<title>", "</title>")
        assert result == b"", f"Expected empty bytes, got {result!r}"

    def test_missing_end_marker(self):
        """When end marker is not found, should return empty"""
        content = "<html><title>Hello World</body></html>"
        result = get_string(content, "<title>", "</title>")
        assert result == b"", f"Expected empty bytes, got {result!r}"

    def test_both_markers_present(self):
        """When both markers are present, should extract correctly"""
        content = "<html><title>Hello World</title></html>"
        result = get_string(content, "<title>", "</title>")
        assert result == b"Hello World", f"Expected b'Hello World', got {result!r}"

    def test_no_start_marker(self):
        """When start is None, should start from beginning"""
        content = "Hello World</title>"
        result = get_string(content, None, "</title>")
        assert result == b"Hello World", f"Expected b'Hello World', got {result!r}"

    def test_no_end_marker(self):
        """When end is None, should go to end of content"""
        content = "<title>Hello World"
        result = get_string(content, "<title>", None)
        assert result == b"Hello World", f"Expected b'Hello World', got {result!r}"

    def test_no_markers(self):
        """When both markers are None, should return full content"""
        content = "Hello World"
        result = get_string(content, None, None)
        assert result == b"Hello World", f"Expected b'Hello World', got {result!r}"

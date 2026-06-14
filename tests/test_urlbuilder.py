# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_urlbuilder
~~~~~~~~~~~~~~~~~~~~~

Regression tests for the urlbuilder module.

Covers:
- Static param values (baseline)
- Dynamic subkey resolution in param values and keys
- Mixed static + dynamic params
- Base URL without path
- Base URL without path or params
- Dynamic subkey in path segments
- Direct parser() invocation with subkey configs
"""
from riko.modules.urlbuilder import pipe, parser
from riko.dotdict import DotDict


class TestUrlbuilder:
    """Regression tests for urlbuilder pipe and parser."""

    def test_static_params(self):
        """Static key/value params produce correct URL"""
        conf = {
            "base": "http://finance.yahoo.com",
            "path": [{"value": "rss"}, {"value": "headline"}],
            "params": {"key": "s", "value": "gm"},
        }
        result = next(pipe(conf=conf))
        assert result["url"] == "http://finance.yahoo.com/rss/headline?s=gm"

    def test_subkey_in_param_value(self):
        """subkey in param value resolves dynamically from item"""
        conf = {
            "base": "http://finance.yahoo.com",
            "path": [{"value": "rss"}, {"value": "headline"}],
            "params": {"key": "s", "value": {"subkey": "ticker"}},
        }
        result = next(pipe({"ticker": "aapl"}, conf=conf))
        assert result["url"] == "http://finance.yahoo.com/rss/headline?s=aapl"

    def test_subkey_in_param_key_and_value(self):
        """subkey in both param key and value resolves dynamically"""
        conf = {
            "base": "http://finance.yahoo.com",
            "path": [{"value": "rss"}, {"value": "headline"}],
            "params": [
                {
                    "key": {"subkey": "param_name"},
                    "value": {"subkey": "ticker"},
                }
            ],
        }
        item = {"ticker": "aapl", "param_name": "s"}
        result = next(pipe(item, conf=conf))
        assert result["url"] == "http://finance.yahoo.com/rss/headline?s=aapl"

    def test_mixed_static_dynamic_params(self):
        """Mix of static and dynamic params resolves correctly"""
        conf = {
            "base": "http://finance.yahoo.com",
            "path": [{"value": "rss"}, {"value": "headline"}],
            "params": [
                {"key": "s", "value": {"subkey": "ticker"}},
                {"key": "format", "value": "json"},
            ],
        }
        result = next(pipe({"ticker": "msft"}, conf=conf))
        assert result["url"] == (
            "http://finance.yahoo.com/rss/headline?s=msft&format=json"
        )

    def test_no_path_with_params(self):
        """Base URL without path but with params works"""
        conf = {
            "base": "http://finance.yahoo.com",
            "params": {"key": "s", "value": "gm"},
        }
        result = next(pipe(conf=conf))
        assert result["url"] == "http://finance.yahoo.com?s=gm"

    def test_no_path_no_params(self):
        """Bare base URL without path or params works"""
        conf = {"base": "http://finance.yahoo.com"}
        result = next(pipe(conf=conf))
        assert result["url"] == "http://finance.yahoo.com"

    def test_dynamic_path_with_subkey(self):
        """subkey in path segment resolves dynamically from item"""
        conf = {
            "base": "http://finance.yahoo.com",
            "path": [{"value": "rss"}, {"subkey": "section"}],
            "params": {"key": "s", "value": "gm"},
        }
        result = next(pipe({"section": "headline"}, conf=conf))
        assert result["url"] == "http://finance.yahoo.com/rss/headline?s=gm"

    def test_direct_parser_subkey_param(self):
        """Direct parser() call resolves subkey in param value"""
        item = DotDict({"ticker": "gm"})
        path = [{"value": "rss"}, {"value": "headline"}]
        raw_params = [DotDict({"key": "s", "value": {"subkey": "ticker"}})]
        conf = DotDict(
            {
                "base": "http://finance.yahoo.com",
                "path": path,
                "params": raw_params,
            }
        )
        result = parser(item, raw_params, conf=conf)
        assert result["url"] == "http://finance.yahoo.com/rss/headline?s=gm"

    def test_direct_parser_no_path(self):
        """Direct parser() call with no path works"""
        item = DotDict({})
        raw_params = [DotDict({"key": "q", "value": "test"})]
        conf = DotDict(
            {"base": "http://example.com", "path": None, "params": raw_params}
        )
        result = parser(item, raw_params, conf=conf)
        assert result["url"] == "http://example.com?q=test"

    def test_multiple_dynamic_params(self):
        """Multiple params all using subkey resolve correctly"""
        conf = {
            "base": "http://api.example.com",
            "path": [{"value": "search"}],
            "params": [
                {"key": "q", "value": {"subkey": "query"}},
                {"key": "page", "value": {"subkey": "page_num"}},
                {"key": "limit", "value": "10"},
            ],
        }
        item = {"query": "python", "page_num": "3"}
        result = next(pipe(item, conf=conf))
        assert result["url"] == (
            "http://api.example.com/search?q=python&page=3&limit=10"
        )

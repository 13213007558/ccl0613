# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_relative_feed
~~~~~~~~~~~~~~~~~~~~~~~~

Regression test for relative feed URL resolution in RSS autodiscovery.

Verifies that feedautodiscovery and fetchsitefeed correctly handle
<link> tags whose href attributes are relative URLs (e.g., "feed.xml"
or "/feeds/news.xml") by resolving them against the page URL.
"""
from riko import get_path
from riko import autorss
from riko.modules import feedautodiscovery, fetchsitefeed


class TestRelativeFeedURL(object):
    """Regression tests for relative feed href resolution."""

    def test_autorss_resolves_relative_href(self):
        """autorss.get_rss should resolve relative hrefs against the page URL"""
        url = get_path("relative_feed.html")
        entries = list(autorss.get_rss(url))

        assert len(entries) == 1
        link = entries[0]["link"]
        assert link.startswith("file://"), "link should be absolute"
        assert link.endswith("feed.xml"), "link should point to feed.xml"

    def test_autorss_preserves_absolute_href(self):
        """autorss.get_rss should leave absolute hrefs unchanged (bbc.html)"""
        url = get_path("bbc.html")
        entries = list(autorss.get_rss(url))

        # bbc.html has file:// and http:// hrefs — none should be mutated
        links = [e["link"] for e in entries]
        assert "file://riko/data/greenhughes.xml" in links
        assert "http://www.bbc.co.uk/news/" in links
        assert "file://riko/data/bbci.co.uk.xml" in links

    def test_feedautodiscovery_resolves_relative_href(self):
        """feedautodiscovery.pipe should return absolute URLs for relative hrefs"""
        url = get_path("relative_feed.html")
        entry = next(feedautodiscovery.pipe(conf={"url": url}))

        assert entry["link"].startswith("file://"), (
            "feedautodiscovery should return absolute URL, got: %s" % entry["link"]
        )
        assert entry["link"].endswith("feed.xml")

    def test_fetchsitefeed_with_relative_href(self):
        """fetchsitefeed.pipe should resolve relative href and fetch the feed"""
        url = get_path("relative_feed.html")
        item = next(fetchsitefeed.pipe(conf={"url": url}))

        assert item["title"] == "Donations"

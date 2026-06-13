# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_fetchsitefeed
~~~~~~~~~~~~~~~~~~~~~~~~

Regression tests for fetchsitefeed config mutation bug.
Ensures that reusing the same configuration object across multiple calls
produces consistent results (i.e., the page URL is not overwritten with
the discovered feed URL).
"""
from riko import get_path
from riko.modules.fetchsitefeed import pipe, parser
from meza.fntools import Objectify


class TestFetchSiteFeedReuse(object):
    """Regression: parser() must not mutate objconf.url"""

    def test_parser_reuse_same_objconf(self):
        """Calling parser() twice with the same Objectify must yield
        identical results and must not alter objconf.url."""
        objconf = Objectify({'url': get_path('bbc.html')})
        original_url = objconf.url

        result1 = list(parser(None, objconf, stream={}))
        url_after_first = objconf.url

        result2 = list(parser(None, objconf, stream={}))
        url_after_second = objconf.url

        # objconf.url must never be mutated
        assert original_url == url_after_first, \
            "objconf.url was mutated after first parser() call"
        assert original_url == url_after_second, \
            "objconf.url was mutated after second parser() call"

        # both calls must return the same number of entries
        assert len(result1) == len(result2)
        assert len(result1) > 0

        # both calls must return identical first entries
        assert result1[0]['title'] == result2[0]['title']

    def test_pipe_reuse_same_conf(self):
        """Calling pipe() twice with the same conf dict must produce
        consistent results."""
        conf = {'url': get_path('bbc.html')}
        original_url = conf['url']

        result1 = list(pipe(conf=conf))
        result2 = list(pipe(conf=conf))

        # caller's conf must not be mutated
        assert original_url == conf['url'], \
            "caller's conf['url'] was mutated after pipe() call"

        # both calls must return the same number of entries
        assert len(result1) == len(result2)
        assert len(result1) > 0

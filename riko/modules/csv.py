# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
riko.modules.csv
~~~~~~~~~~~~~~~~
Provides functions for fetching csv files.

Examples:
    basic usage::

        >>> from riko import get_path
        >>> from riko.modules.csv import pipe
        >>>
        >>> url = get_path('spreadsheet.csv')
        >>> next(pipe(conf={'url': url}))['mileage'] == '7213'
        True

Attributes:
    OPTS (dict): The default pipe options
    DEFAULTS (dict): The default parser options
"""
import csv as _csv
from io import StringIO

import pygogo as gogo

from meza.io import read_csv
from meza.process import merge

from . import processor
from riko import ENCODING
from riko.bado import coroutine, return_value, io
from riko.utils import fetch, auto_close, get_abspath

# Keys that belong to riko's conf and must not leak into meza's read_csv
# (meza would pass unknown kwargs through to csv.reader / csv.DictReader).
_RIKO_ONLY_KEYS = frozenset({"skip_rows", "col_names", "url"})


class _HeaderPrepender:
    """Wraps a text stream to prepend a synthetic header line.

    Used when ``has_header=False`` with a ``col_names`` override on a
    non-seekable stream.  We inject the custom names as the very first
    line so that meza can consume it as a regular header row (with
    ``has_header=True``), avoiding its sniff-and-seek cycle that
    requires a seekable file.

    Because meza applies *sanitize* / *dedupe* to whatever header it
    reads (or receives via ``custom_header``), passing the raw names
    through the normal header path produces identical DictReader keys.
    """

    def __init__(self, stream, col_names, delimiter, quotechar):
        buf = StringIO()
        writer = _csv.writer(buf, delimiter=delimiter, quotechar=quotechar)
        writer.writerow(col_names)
        self._header_line = buf.getvalue()
        self._stream = stream
        self._header_sent = False

    def __iter__(self):
        return self

    def __next__(self):
        if not self._header_sent:
            self._header_sent = True
            return self._header_line
        return next(self._stream)

    # meza / read_any may call readline() instead of iterating
    def readline(self):
        if not self._header_sent:
            self._header_sent = True
            return self._header_line
        return self._stream.readline()

    def read(self, *args):
        return self._stream.read(*args)

    def close(self):
        self._stream.close()


OPTS = {"ftype": "none"}
DEFAULTS = {
    "delimiter": ",",
    "quotechar": '"',
    "encoding": ENCODING,
    "skip_rows": 0,
    "sanitize": True,
    "dedupe": True,
    "col_names": None,
    "has_header": True,
}

logger = gogo.Gogo(__name__, monolog=True).logger


@coroutine
def async_parser(_, objconf, skip=False, **kwargs):
    """Asynchronously parses the pipe content

    Args:
        _ (None): Ignored
        objconf (obj): The pipe configuration (an Objectify instance)
        skip (bool): Don't parse the content
        kwargs (dict): Keyword arguments

    Kwargs:
        stream (dict): The original item

    Returns:
        Iter[dict]: The stream of items

    Examples:
        >>> from riko import get_path
        >>> from riko.bado import react
        >>> from riko.bado.mock import FakeReactor
        >>> from meza.fntools import Objectify
        >>>
        >>> def run(reactor):
        ...     callback = lambda x: print(next(x)['mileage'])
        ...     url = get_path('spreadsheet.csv')
        ...     conf = {
        ...         'url': url, 'sanitize': True, 'skip_rows': 0,
        ...         'encoding': ENCODING}
        ...     objconf = Objectify(conf)
        ...     d = async_parser(None, objconf, stream={})
        ...     return d.addCallbacks(callback, logger.error)
        >>>
        >>> try:
        ...     react(run, _reactor=FakeReactor())
        ... except SystemExit:
        ...     pass
        ...
        7213
    """
    if skip:
        stream = kwargs["stream"]
    else:
        url = get_abspath(objconf.url)
        r = yield io.async_url_open(url)
        first_row = getattr(objconf, "skip_rows", 0) or 0
        custom_header = getattr(objconf, "col_names", None)
        has_header = getattr(objconf, "has_header", True)
        if has_header is None:
            has_header = True

        # Manually skip the requested rows so we can always pass
        # first_row=0 to meza.  meza's own first_row implementation
        # requires a seekable stream when has_header=False (it sniffs a
        # row, then seek(0)-s back to re-read it as data).  The fetch
        # stream is often non-seekable, so we do the skipping here.
        for _ in range(first_row):
            next(r)

        # When has_header=False and custom names are given, meza would
        # still try to sniff-and-seek.  Avoid that by prepending the
        # custom names as a header line and telling meza has_header=True.
        effective_stream = r
        effective_header = has_header
        if custom_header and not has_header:
            effective_stream = _HeaderPrepender(
                r, custom_header,
                getattr(objconf, "delimiter", ",") or ",",
                getattr(objconf, "quotechar", '"') or '"',
            )
            effective_header = True

        renamed = {"first_row": 0, "custom_header": custom_header}
        clean = {
            k: v
            for k, v in dict(objconf.items()).items()
            if k not in _RIKO_ONLY_KEYS
        }
        clean["has_header"] = effective_header
        rkwargs = merge([clean, renamed])
        stream = auto_close(read_csv(effective_stream, **rkwargs), r)

    return_value(stream)


def parser(_, objconf, skip=False, **kwargs):
    """Parses the pipe content

    Args:
        _ (None): Ignored
        objconf (obj): The pipe configuration (an Objectify instance)
        skip (bool): Don't parse the content

    Returns:
        Iter[dict]: The stream of items

    Examples:
        >>> from riko import get_path
        >>> from meza.fntools import Objectify
        >>>
        >>> url = get_path('spreadsheet.csv')
        >>> conf = {
        ...     'url': url, 'sanitize': True, 'skip_rows': 0,
        ...     'encoding': ENCODING}
        >>> objconf = Objectify(conf)
        >>> result = parser(None, objconf, stream={})
        >>> next(result)['mileage'] == '7213'
        True
    """
    if skip:
        stream = kwargs["stream"]
    else:
        first_row = getattr(objconf, "skip_rows", 0) or 0
        custom_header = getattr(objconf, "col_names", None)
        has_header = getattr(objconf, "has_header", True)
        if has_header is None:
            has_header = True

        f = fetch(decode=True, **objconf)

        # Manually skip the requested rows so we can always pass
        # first_row=0 to meza.  meza's own first_row implementation
        # requires a seekable stream when has_header=False (it sniffs a
        # row, then seek(0)-s back to re-read it as data).  The fetch
        # stream is often non-seekable, so we do the skipping here.
        for _ in range(first_row):
            next(f)

        # When has_header=False and custom names are given, meza would
        # still try to sniff-and-seek.  Avoid that by prepending the
        # custom names as a header line and telling meza has_header=True.
        effective_stream = f
        effective_header = has_header
        if custom_header and not has_header:
            effective_stream = _HeaderPrepender(
                f, custom_header,
                getattr(objconf, "delimiter", ",") or ",",
                getattr(objconf, "quotechar", '"') or '"',
            )
            effective_header = True

        renamed = {"first_row": 0, "custom_header": custom_header}
        clean = {
            k: v
            for k, v in dict(objconf.items()).items()
            if k not in _RIKO_ONLY_KEYS
        }
        clean["has_header"] = effective_header
        rkwargs = merge([clean, renamed])
        stream = auto_close(read_csv(effective_stream, **rkwargs), f)

    return stream


@processor(DEFAULTS, isasync=True, **OPTS)
def async_pipe(*args, **kwargs):
    """A source that asynchronously fetches the content of a given web site as
    a string.

    Args:
        item (dict): The entry to process
        kwargs (dict): The keyword arguments passed to the wrapper

    Kwargs:
        conf (dict): The pipe configuration. Must contain the key 'url'. May
            contain the keys 'delimiter', 'quotechar', 'encoding', 'skip_rows',
            'sanitize', 'dedupe', 'col_names', or 'has_header'.

            url (str): The csv file to fetch
            delimiter (str): Field delimiter (default: ',').
            quotechar (str): Quote character (default: '"').
            encoding (str): File encoding (default: 'utf-8').
            has_header (bool): Has header row (default: True).
            skip_rows (int): Number of initial rows to skip (zero based,
                default: 0).

            sanitize (bool): Underscorify and lowercase field names
                (default: False).

            dedupe (bool): Deduplicate column names (default: False).
            col_names (List[str]): Custom column names (default: None).

    Returns:
        dict: twisted.internet.defer.Deferred item

    Examples:
        >>> from riko import get_path
        >>> from riko.bado import react
        >>> from riko.bado.mock import FakeReactor
        >>>
        >>> def run(reactor):
        ...     callback = lambda x: print(next(x)['mileage'])
        ...     d = async_pipe(conf={'url': get_path('spreadsheet.csv')})
        ...     return d.addCallbacks(callback, logger.error)
        >>>
        >>> try:
        ...     react(run, _reactor=FakeReactor())
        ... except SystemExit:
        ...     pass
        ...
        7213
    """
    return async_parser(*args, **kwargs)


@processor(DEFAULTS, **OPTS)
def pipe(*args, **kwargs):
    """A source that fetches and parses a csv file to yield items.

    Args:
        item (dict): The entry to process
        kwargs (dict): The keyword arguments passed to the wrapper

    Kwargs:
        conf (dict): The pipe configuration. Must contain the key 'url'. May
            contain the keys 'delimiter', 'quotechar', 'encoding', 'skip_rows',
            'sanitize', 'dedupe', 'col_names', or 'has_header'.

            url (str): The csv file to fetch
            delimiter (str): Field delimiter (default: ',').
            quotechar (str): Quote character (default: '"').
            encoding (str): File encoding (default: 'utf-8').
            has_header (bool): Has header row (default: True).
            skip_rows (int): Number of initial rows to skip (zero based,
                default: 0).

            sanitize (bool): Underscorify and lowercase field names
                (default: False).

            dedupe (bool): Deduplicate column names (default: False).
            col_names (List[str]): Custom column names (default: None).

    Yields:
        dict: item

    Examples:
        >>> from riko import get_path
        >>> url = get_path('spreadsheet.csv')
        >>> next(pipe(conf={'url': url}))['mileage'] == '7213'
        True
    """
    return parser(*args, **kwargs)

# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
riko.modules.sort
~~~~~~~~~~~~~~~~~
Provides functions for sorting a stream by an item field.

Examples:
    basic usage::

        >>> from riko.modules.sort import pipe
        >>>
        >>> items = [{'content': 'b'}, {'content': 'a'}, {'content': 'c'}]
        >>> next(pipe(items)) == {'content': 'a'}
        True

Attributes:
    OPTS (dict): The default pipe options
    DEFAULTS (dict): The default parser options
"""
import pygogo as gogo

from functools import reduce

from . import operator
from riko.bado import itertools as ait
from riko.utils import def_itemgetter as itemgetter

OPTS = {"listize": True, "extract": "rule"}
DEFAULTS = {"rule": {"sort_dir": "asc", "sort_key": "content"}}
logger = gogo.Gogo(__name__, monolog=True).logger

# Sentinel distinguishing a truly missing key from a present key holding a
# falsy/zero value (which `dict.get(key, default)` cannot tell apart).
_MISSING = object()


def get_keyfunc(sort_key, _type=None, reverse=False):
    """Build a missing-safe ``sorted`` key function for a single sort rule.

    Items that lack ``sort_key`` (or whose value is ``None``) are grouped
    together behind a leading flag so they are never compared against items
    that do have a value. Without this, Python 3 raises a ``TypeError`` when
    the missing-value default (an ``int``) is compared against present string
    or date values, e.g. ``'a' < 0``.

    Empty items always sort to the end regardless of ``sort_dir`` (the
    ``reverse`` flag is folded into the leading group flag), while present
    values are still cast via ``_type`` and ordered among themselves exactly
    as before.

    Args:
        sort_key (str): Item attribute to sort on.
        _type (str): Optional value type to cast present values to (one of
            `riko.cast.CAST_SWITCH`).
        reverse (bool): Whether the surrounding ``sorted`` call reverses the
            order. Used so empty items stay last in both directions.

    Returns:
        callable: A key function suitable for ``sorted(..., key=...)``.
    """
    getter = itemgetter(sort_key, _type=_type)
    # Empty items should land last. ``sorted`` with reverse=True flips the
    # comparison, so flip the empty flag too to keep them at the end.
    empty_flag = 0 if reverse else 1
    present_flag = 1 - empty_flag

    def keyfunc(item):
        value = item.get(sort_key, _MISSING)

        if value is _MISSING or value is None:
            # The placeholder is only ever compared with other placeholders
            # (all equal), so its type never triggers a cross-type comparison.
            return (empty_flag, "")

        return (present_flag, getter(item))

    return keyfunc


def reducer(stream, rule):
    reverse = rule.sort_dir == "desc"
    keyfunc = get_keyfunc(rule.sort_key, _type=rule.type, reverse=reverse)
    return sorted(stream, key=keyfunc, reverse=reverse)


def async_parser(stream, rules, tuples, **kwargs):
    """Asynchronously parses the pipe content

    Args:
        stream (Iter[dict]): The source. Note: this shares the `tuples`
            iterator, so consuming it will consume `tuples` as well.

        rules (List[obj]): the item independent rules (Objectify instances).

        tuples (Iter[(dict, obj)]): Iterable of tuples of (item, objconf)
            `item` is an element in the source stream and `objconf` is the item
            configuration (an Objectify instance). Note: this shares the
            `stream` iterator, so consuming it will consume `stream` as well.

        kwargs (dict): Keyword arguments.

    Kwargs:
        conf (dict): The pipe configuration.

    Returns:
        List(dict): Deferred output stream

    Examples:
        >>> from itertools import repeat
        >>> from riko.bado import react, _issync
        >>> from riko.bado.mock import FakeReactor
        >>> from meza.fntools import Objectify
        >>>
        >>> def run(reactor):
        ...     callback = lambda x: print(x[0] == {'content': 4})
        ...     kwargs = {'sort_key': 'content', 'sort_dir': 'desc'}
        ...     rule = Objectify(kwargs)
        ...     stream = ({'content': x} for x in range(5))
        ...     tuples = zip(stream, repeat(rule))
        ...     d = async_parser(stream, [rule], tuples, **kwargs)
        ...     return d.addCallbacks(callback, logger.error)
        >>>
        >>> if _issync:
        ...     True
        ... else:
        ...     try:
        ...         react(run, _reactor=FakeReactor())
        ...     except SystemExit:
        ...         pass
        True
    """
    return ait.async_reduce(reducer, rules, stream)


def parser(stream, rules, tuples, **kwargs):
    """Parses the pipe content

    Args:
        stream (Iter[dict]): The source. Note: this shares the `tuples`
            iterator, so consuming it will consume `tuples` as well.

        rules (List[obj]): the item independent rules (Objectify instances).

        tuples (Iter[(dict, obj)]): Iterable of tuples of (item, objconf)
            `item` is an element in the source stream and `objconf` is the item
            configuration (an Objectify instance). Note: this shares the
            `stream` iterator, so consuming it will consume `stream` as well.

        kwargs (dict): Keyword arguments.

    Kwargs:
        conf (dict): The pipe configuration.

    Returns:
        List(dict): The output stream

    Examples:
        >>> from meza.fntools import Objectify
        >>> from itertools import repeat
        >>>
        >>> kwargs = {'sort_key': 'content', 'sort_dir': 'desc'}
        >>> rule = Objectify(kwargs)
        >>> stream = ({'content': x} for x in range(5))
        >>> tuples = zip(stream, repeat(rule))
        >>> parser(stream, [rule], tuples, **kwargs)[0] == {'content': 4}
        True
    """
    return reduce(reducer, rules, stream)


@operator(DEFAULTS, isasync=True, **OPTS)
def async_pipe(*args, **kwargs):
    """An operator that asynchronously and eagerly sorts the input source
    according to a specified key. Note that this pipe is not lazy.

    Args:
        items (Iter[dict]): The source.
        kwargs (dict): The keyword arguments passed to the wrapper

    Kwargs:
        conf (dict): The pipe configuration. May contain the key 'rule'

            rule (dict): The sort configuration, can be either a dict or list
                of dicts (default: {'sort_dir': 'asc', 'sort_key': 'content'}).
                Must contain the key 'sort_key'. May contain the key 'sort_dir',
                    or 'cast'.

                type (str): Expected value type. Must be one of
                    `CAST_SWITCH` (default: None).

                sort_key (str): Item attribute on which to sort by (default:
                    'content').

                sort_dir (str): The sort direction. Must be either 'asc' or
                    'desc' (default: 'asc').

    Returns:
        Deferred: twisted.internet.defer.Deferred stream

    Examples:
        >>> from riko.bado import react
        >>> from riko.bado.mock import FakeReactor
        >>>
        >>> def run(reactor):
        ...     callback = lambda x: print(next(x) == {'rank': 'a'})
        ...     items = [{'rank': 'b'}, {'rank': 'a'}, {'rank': 'c'}]
        ...     d = async_pipe(items, conf={'rule': {'sort_key': 'rank'}})
        ...     return d.addCallbacks(callback, logger.error)
        >>>
        >>> try:
        ...     react(run, _reactor=FakeReactor())
        ... except SystemExit:
        ...     pass
        ...
        True
    """
    return parser(*args, **kwargs)


@operator(DEFAULTS, **OPTS)
def pipe(*args, **kwargs):
    """An operator that eagerly sorts a stream according to a specified
    key. Note that this pipe is not lazy.

    Args:
        items (Iter[dict]): The source.
        kwargs (dict): The keyword arguments passed to the wrapper

    Kwargs:
        conf (dict): The pipe configuration. May contain the key 'rule'

            rule (dict): The sort configuration, can be either a dict or list
                of dicts (default: {'sort_dir': 'asc', 'sort_key': 'content'}).
                Must contain the key 'sort_key'. May contain the key 'sort_dir',
                    or 'cast'.

                type (str): Expected value type. Must be one of
                    `CAST_SWITCH` (default: None).
                sort_key (str): Item attribute on which to sort by.
                sort_dir (str): The sort direction. Must be either 'asc' or
                    'desc'.

    Yields:
        dict: an item

    Examples:
        >>> items = [
        ...     {'rank': 'b', 'name': 'adam'},
        ...     {'rank': 'a', 'name': 'sue'},
        ...     {'rank': 'c', 'name': 'bill'}]
        >>> rule = {'sort_key': 'rank'}
        >>> next(pipe(items, conf={'rule': rule}))['rank'] == 'a'
        True
        >>> rule = {'sort_key': 'name'}
        >>> next(pipe(items, conf={'rule': rule}))['name'] == 'adam'
        True
        >>> rule = {'sort_key': 'name', 'sort_dir': 'desc'}
        >>> next(pipe(items, conf={'rule': rule}))['name'] == 'sue'
        True
        >>> # items missing the sort key no longer crash and sort last
        >>> sparse = [{'rank': 'b'}, {'rank': 'a'}, {'title': 'no rank'}]
        >>> rule = {'sort_key': 'rank'}
        >>> [i.get('rank') for i in pipe(sparse, conf={'rule': rule})]
        ['a', 'b', None]
        >>> # empty items stay last even when the direction is reversed
        >>> rule = {'sort_key': 'rank', 'sort_dir': 'desc'}
        >>> [i.get('rank') for i in pipe(sparse, conf={'rule': rule})]
        ['b', 'a', None]
        >>> # a present but None value is treated as empty too
        >>> nones = [{'rank': 'b'}, {'rank': None}, {'rank': 'a'}]
        >>> [i.get('rank') for i in pipe(nones, conf={'rule': {'sort_key': 'rank'}})]
        ['a', 'b', None]
        >>> # type casting still applies to the present values
        >>> nums = [{'n': '3'}, {'n': '1'}, {'x': 'na'}, {'n': '2'}]
        >>> rule = {'sort_key': 'n', 'type': 'int'}
        >>> [i.get('n') for i in pipe(nums, conf={'rule': rule})]
        ['1', '2', '3', None]
        >>> # multi-level sort tolerates a missing key in any level
        >>> ml = [
        ...     {'grade': 'b', 'name': 'sue'},
        ...     {'grade': 'a', 'name': 'tom'},
        ...     {'grade': 'a'},
        ...     {'grade': 'a', 'name': 'amy'}]
        >>> rules = [{'sort_key': 'name'}, {'sort_key': 'grade'}]
        >>> out = pipe(ml, conf={'rule': rules})
        >>> [(i.get('grade'), i.get('name')) for i in out]
        [('a', 'amy'), ('a', 'tom'), ('a', None), ('b', 'sue')]
    """
    return parser(*args, **kwargs)

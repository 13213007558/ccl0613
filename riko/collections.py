# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
riko.collections
~~~~~~~~~~~~~~~~
Provides functions for creating (a)synchronous riko flows and streams

Examples:
    sync usage::

        >>> from riko.collections import SyncPipe
        >>> from riko import get_path
        >>>
        >>> url = {'value': get_path('gigs.json')}
        >>> fconf = {'url': url, 'path': 'value.items'}
        >>> str_conf = {'delimiter': '<br>'}
        >>> str_kwargs = {'field': 'description', 'emit': True}
        >>> sort_conf = {'rule': {'sort_key': 'title'}}
        >>>
        >>> (SyncPipe('fetchdata', conf=fconf)
        ...     .sort(conf=sort_conf)
        ...     .tokenizer(conf=str_conf, **str_kwargs)
        ...     .count().list) == [{'count': 169}]
        True
        >>> (SyncPipe('fetchdata', conf=fconf, parallel=True)
        ...     .sort(conf=sort_conf)
        ...     .tokenizer(conf=str_conf, **str_kwargs)
        ...     .count().list) == [{'count': 169}]
        True
        >>> (SyncPipe('fetchdata', conf=fconf, parallel=True, threads=False)
        ...     .sort(conf=sort_conf)
        ...     .tokenizer(conf=str_conf, **str_kwargs)
        ...     .count().list) == [{'count': 169}]
        True
        >>> fconf['type'] = 'fetchdata'
        >>> sources = [{'url': {'value': get_path('feed.xml')}}, fconf]
        >>> len(SyncCollection(sources).list)
        56
        >>> len(SyncCollection(sources, parallel=True).list)
        56

    async usage::

        >>> from riko import get_path
        >>> from riko.bado import coroutine, react, _issync
        >>> from riko.bado.mock import FakeReactor
        >>> from riko.collections import AsyncPipe, AsyncCollection
        >>>
        >>> url = {'value': get_path('gigs.json')}
        >>> fconf = {'url': url, 'path': 'value.items'}
        >>> str_conf = {'delimiter': '<br>'}
        >>> str_kwargs = {'field': 'description', 'emit': True}
        >>> sort_conf = {'rule': {'sort_key': 'title'}}
        >>>
        >>> @coroutine
        ... def run(reactor):
        ...     d1 = yield (AsyncPipe('fetchdata', conf=fconf)
        ...         .sort(conf=sort_conf)
        ...         .tokenizer(conf=str_conf, **str_kwargs)
        ...         .count()
        ...         .list)
        ...
        ...     print(d1 == [{'count': 169}])
        ...
        ...     fconf['type'] = 'fetchdata'
        ...     sources = [{'url': {'value': get_path('feed.xml')}}, fconf]
        ...     d2 = yield AsyncCollection(sources).list
        ...     print(len(d2))
        ...
        >>> if _issync:
        ...     True
        ...     56
        ... else:
        ...     try:
        ...         react(run, _reactor=FakeReactor())
        ...     except SystemExit:
        ...         pass
        True
        56
"""
from functools import partial
from itertools import repeat
from importlib import import_module
from multiprocessing import Pool, cpu_count
from multiprocessing.dummy import Pool as ThreadPool

import pygogo as gogo

from riko.utils import multiplex, multi_try
from riko.bado import coroutine, return_value
from riko.bado import util, itertools as ait
from meza.process import merge

logger = gogo.Gogo(__name__, monolog=True).logger


class PyPipe(object):
    """A riko module fetching object"""

    def __init__(self, name=None, source=None, parallel=False, **kwargs):
        self.name = name
        self.parallel = parallel

        if kwargs.pop("listize", False) and source:
            self.source = list(source)
        else:
            self.source = source or []

        self.kwargs = kwargs

    def __call__(self, **kwargs):
        self.kwargs = kwargs
        return self


class SyncPipe(PyPipe):
    """A synchronous Pipe object"""

    def __init__(self, name=None, source=None, workers=None, **kwargs):
        super(SyncPipe, self).__init__(name, source, **kwargs)
        chunksize = kwargs.get("chunksize")

        self.threads = kwargs.get("threads", True)
        self.reuse_pool = kwargs.get("reuse_pool", True)
        self._owns_pool = False

        if self.name:
            self.pipe = import_module("riko.modules.%s" % self.name).pipe
            self.is_processor = self.pipe.__dict__.get("type") == "processor"
            self.mapify = self.is_processor and self.source
            self.parallelize = self.parallel and self.mapify
        else:
            self.pipe = lambda source, **kw: source
            self.mapify = False
            self.parallelize = False

        if self.parallelize:
            ordered = kwargs.get("ordered")
            length = lenish(self.source)
            def_pool = ThreadPool if self.threads else Pool

            self.workers = workers or get_worker_cnt(length, self.threads)
            self.chunksize = chunksize or get_chunksize(length, self.workers)

            if kwargs.get("pool"):
                self.pool = kwargs["pool"]
            else:
                self.pool = def_pool(self.workers)
                self._owns_pool = True

            self.map = self.pool.imap if ordered else self.pool.imap_unordered
        else:
            self.workers = workers
            self.chunksize = chunksize
            self.pool = kwargs.get("pool")
            self.map = map

    def __getattr__(self, name):
        kwargs = {
            "parallel": self.parallel,
            "threads": self.threads,
            "pool": self.pool if self.reuse_pool else None,
            "reuse_pool": self.reuse_pool,
            "workers": self.workers,
        }

        return SyncPipe(name, source=self.output, **kwargs)

    def close(self):
        """Close the worker pool and release resources.

        Safe to call multiple times.  Only the pipe that *owns* the pool
        (i.e. created it) will actually shut it down; pipes that received
        an external pool via ``pool=`` or ``reuse_pool=True`` chaining
        will skip the shutdown.
        """
        _close_pool(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def __del__(self):
        self.close()

    @property
    def output(self):
        pipeline = partial(self.pipe, **self.kwargs)

        if self.parallelize:
            zipped = zip(self.source, repeat(pipeline))
            try:
                mapped = self.map(listpipe, zipped, chunksize=self.chunksize)
            except BaseException:
                # Eagerly terminate the pool on map dispatch failure so
                # workers don't linger when the caller aborts.
                # terminate() kills workers immediately — safe for both
                # ThreadPool and multiprocessing.Pool.
                if self._owns_pool and self.pool is not None:
                    try:
                        self.pool.terminate()
                        self.pool.join()
                    except Exception:
                        pass
                    self.pool = None
                raise
            result = multiplex(mapped)
        elif self.mapify:
            try:
                mapped = self.map(pipeline, self.source)
            except BaseException:
                if self._owns_pool and self.pool is not None:
                    try:
                        self.pool.terminate()
                        self.pool.join()
                    except Exception:
                        pass
                    self.pool = None
                raise
            result = multiplex(mapped)
        else:
            result = pipeline(self.source)

        # ThreadPool: safe to close here — threads share memory so the
        # already-computed imap results remain consumable after close().
        # multiprocessing.Pool: deferred to __del__ because imap returns
        # a lazy iterator backed by a pipe; closing the pool would kill
        # worker processes before the caller finishes consuming results.
        if self.parallelize and not self.reuse_pool and self.threads:
            _close_pool(self, force=True)

        return result

    @property
    def list(self):
        return list(self.output)


class PyCollection(object):
    """A riko bulk url fetching object"""

    def __init__(self, sources, parallel=False, workers=None, **kwargs):
        self.parallel = parallel
        conf = kwargs.get("conf", {})
        # sources_1 = [{"url": "site.com/a"}, {"url": "site.com/b"}]
        # sources_2 = [
        #     {"url": "site.com/c", "type": "xpathfetchpage"},
        #     {"url": "site.com/d", "type": "xpathfetchpage"},
        # ]
        self.zargs = zip(sources, repeat(conf))
        self.length = lenish(sources)
        self.workers = workers or get_worker_cnt(self.length)


class SyncCollection(PyCollection):
    """A synchronous PyCollection object"""

    def __init__(self, *args, **kwargs):
        super(SyncCollection, self).__init__(*args, **kwargs)
        self._owns_pool = False

        if self.parallel:
            self.chunksize = get_chunksize(self.length, self.workers)
            self.pool = ThreadPool(self.workers)
            self._owns_pool = True
            self.map = self.pool.imap_unordered
        else:
            self.pool = None
            self.map = map

    def close(self):
        """Close the worker pool and release resources."""
        _close_pool(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def __del__(self):
        self.close()

    def fetch(self):
        """Fetch all source urls"""
        kwargs = {"chunksize": self.chunksize} if self.parallel else {}
        try:
            mapped = self.map(getpipe, self.zargs, **kwargs)
            result = multiplex(mapped)
        except BaseException:
            # terminate() kills workers immediately — safe for both
            # ThreadPool and multiprocessing.Pool.
            if self._owns_pool and self.pool is not None:
                try:
                    self.pool.terminate()
                    self.pool.join()
                except Exception:
                    pass
                self.pool = None
            raise

        # SyncCollection always uses ThreadPool — safe to close here
        # because threads share memory and imap results remain consumable.
        if self._owns_pool:
            _close_pool(self, force=True)

        return result

    def pipe(self, **kwargs):
        """Return a SyncPipe primed with the source feed"""
        return SyncPipe(source=self.fetch(), **kwargs)

    @property
    def list(self):
        return list(self.fetch())


class AsyncPipe(PyPipe):
    """An asynchronous PyPipe object"""

    def __init__(self, name=None, source=None, connections=16, **kwargs):
        super(AsyncPipe, self).__init__(name, source, **kwargs)
        self.connections = connections

        if self.name:
            self.module = import_module("riko.modules.%s" % self.name)
            self.async_pipe = self.module.async_pipe

            pipe_type = self.async_pipe.__dict__.get("type")
            self.is_processor = pipe_type == "processor"
            self.mapify = self.is_processor and self.source
        else:
            self.async_pipe = lambda source, **kw: util.async_return(source)
            self.mapify = False

    def __getattr__(self, name):
        return AsyncPipe(name, source=self.output, connections=self.connections)

    @property
    @coroutine
    def output(self):
        source = yield self.source
        async_pipeline = partial(self.async_pipe, **self.kwargs)

        if self.mapify:
            args = (async_pipeline, source, self.connections)
            mapped = yield ait.async_map(*args)
            output = multiplex(mapped)
        else:
            output = yield async_pipeline(source)

        return_value(output)

    @property
    @coroutine
    def list(self):
        output = yield self.output
        return_value(list(output))


class AsyncCollection(PyCollection):
    """An asynchronous PyCollection object"""

    def __init__(self, sources, connections=16, **kwargs):
        super(AsyncCollection, self).__init__(sources, **kwargs)
        self.connections = connections

    @coroutine
    def async_fetch(self):
        """Fetch all source urls"""
        args = (async_get_pipe, self.zargs, self.connections)
        mapped = yield ait.async_map(*args)
        return_value(multiplex(mapped))

    def async_pipe(self, **kwargs):
        """Return an AsyncPipe primed with the source feed"""
        return AsyncPipe(source=self.async_fetch(), **kwargs)

    @property
    @coroutine
    def list(self):
        result = yield self.async_fetch()
        return_value(list(result))


def get_chunksize(length, workers):
    return (length // (workers * 4)) or 1


def get_worker_cnt(length, threads=True):
    multiplier = 2 if threads else 1
    return min(length or 1, cpu_count() * multiplier)


def _close_pool(obj, force=False):
    """Close and join *obj.pool* if it exists and *obj* owns it.

    *force* bypasses the ``_owns_pool`` guard so that internal callers
    (exception paths, ``reuse_pool=False`` cleanup) can shut the pool
    down immediately without waiting for ``__del__``.

    Idempotent — once the pool is joined, ``pool`` is set to ``None``
    so subsequent calls are no-ops.
    """
    pool = getattr(obj, "pool", None)
    if pool is None:
        return
    if not (force or getattr(obj, "_owns_pool", False)):
        return
    try:
        pool.close()
        pool.join()
    except Exception:
        pass
    obj.pool = None


def lenish(source, default=50):
    funcs = (len, lambda x: x.__length_hint__())
    errors = (TypeError, AttributeError)
    zipped = list(zip(funcs, errors))
    return multi_try(source, zipped, default)


def listpipe(args):
    source, pipeline = args
    return list(pipeline(source))


def getpipe(args, pipe=SyncPipe):
    source, conf = args
    ptype = source.get("type", "fetch")
    return pipe(ptype, conf=merge([conf, source])).output


@coroutine
def async_list_pipe(args):
    source, async_pipeline = args
    output = yield async_pipeline(source)
    return_value(list(output))


async_get_pipe = partial(getpipe, pipe=AsyncPipe)

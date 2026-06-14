# -*- coding: utf-8 -*-
# vim: sw=4:ts=4:expandtab
"""
tests.test_parallel_pool
~~~~~~~~~~~~~~~~~~~~~~~~

Regression tests for SyncPipe / SyncCollection parallel pool lifecycle.

Covers the three leak vectors identified in the batch-processing service:
empty data sources, very short data sources, and exception paths.

All tests run offline — modules are mocked in sys.modules so no network
or file I/O is ever performed.
"""
import gc
import sys
import time
import threading
import unittest
from contextlib import contextmanager
from types import ModuleType
from multiprocessing.dummy import Pool as ThreadPool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_pipe_fn(should_fail=False):
    """Return a mock pipe function marked as a *processor* so that
    ``SyncPipe`` enables ``parallelize`` / ``mapify``.

    Processor pipes receive a **single** item (the pool / map dispatches
    one item per call).  We just echo it back so the caller can verify
    that items survive a round-trip through the pool.
    """

    def pipe(item, **kwargs):
        if should_fail:
            raise RuntimeError("pipe explosion")
        yield item

    pipe.__dict__["type"] = "processor"
    return pipe


@contextmanager
def mock_module(name, should_fail=False):
    """Inject a fake ``riko.modules.<name>`` into *sys.modules* so
    ``SyncPipe(name, ...)`` picks it up via ``import_module``."""
    mod = ModuleType("riko.modules.%s" % name)
    mod.pipe = _make_pipe_fn(should_fail)
    mod.async_pipe = _make_pipe_fn(should_fail)
    full = "riko.modules.%s" % name
    sys.modules[full] = mod
    try:
        yield
    finally:
        sys.modules.pop(full, None)


def _worker_threads():
    """Snapshot of live ``ThreadPoolWorker-*`` threads."""
    return [t for t in threading.enumerate() if t.name.startswith("ThreadPoolWorker")]


def _wait_threads_gone(target, timeout=4.0):
    """Poll until the worker-thread count drops to *target*."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(_worker_threads()) <= target:
            return True
        time.sleep(0.05)
    return len(_worker_threads()) <= target


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSyncPipePoolLifecycle(unittest.TestCase):
    """SyncPipe — pool creation and teardown."""

    # -- empty sources -----------------------------------------------------

    def test_empty_source_no_pool(self):
        """An empty source must not create a pool (nothing to parallelise)."""
        from riko.collections import SyncPipe

        with mock_module("_t_empty"):
            pipe = SyncPipe("_t_empty", source=[], parallel=True)
            self.assertIsNone(pipe.pool)
            self.assertFalse(pipe.parallelize)
            # Empty source → mapify=False → pipe receives the whole
            # (empty) source as one argument.  The mock yields it back
            # as a single item, so the result is [[]].
            self.assertEqual(pipe.list, [[]])

    def test_empty_source_no_thread_leak(self):
        """Processing an empty source must not leave worker threads behind."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_empty2"):
            pipe = SyncPipe("_t_empty2", source=[], parallel=True)
            _ = pipe.list
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked: %s" % _worker_threads(),
        )

    # -- short sources -----------------------------------------------------

    def test_short_source_reuse_pool_false(self):
        """With reuse_pool=False the pool is closed eagerly inside output."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_short"):
            pipe = SyncPipe(
                "_t_short", source=[1, 2], parallel=True, reuse_pool=False
            )
            result = pipe.list
            # output property already cleaned up
            self.assertIsNone(pipe.pool)
        self.assertEqual(sorted(result), [1, 2])
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked: %s" % _worker_threads(),
        )

    def test_short_source_reuse_pool_true_explicit_close(self):
        """With reuse_pool=True the pool stays open until close() or GC."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_short_rp"):
            pipe = SyncPipe(
                "_t_short_rp", source=[1, 2, 3], parallel=True
            )
            self.assertIsNotNone(pipe.pool)
            result = pipe.list
            self.assertEqual(sorted(result), [1, 2, 3])
            # pool still alive because reuse_pool=True
            self.assertIsNotNone(pipe.pool)
            pipe.close()
            self.assertIsNone(pipe.pool)
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked: %s" % _worker_threads(),
        )

    def test_short_source_gc_cleans_pool(self):
        """When the owning pipe is collected, __del__ closes the pool."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_short_gc"):
            pipe = SyncPipe(
                "_t_short_gc", source=[10, 20], parallel=True
            )
            _ = pipe.list
            pool = pipe.pool
            self.assertIsNotNone(pool)
            del pipe
            gc.collect()
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked after GC: %s" % _worker_threads(),
        )

    # -- exception paths ---------------------------------------------------

    def test_exception_path_cleans_up(self):
        """Pool is cleaned up even when the pipe raises during map."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_fail", should_fail=True):
            pipe = SyncPipe(
                "_t_fail", source=[1, 2, 3], parallel=True, reuse_pool=False
            )
            with self.assertRaises(Exception):
                pipe.list
            self.assertIsNone(pipe.pool)
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked after exception: %s" % _worker_threads(),
        )

    def test_exception_path_reuse_pool_true(self):
        """Exception with reuse_pool=True: pool survives the error but
        is cleaned up when the owning pipe is garbage-collected."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_fail_rp", should_fail=True):
            pipe = SyncPipe(
                "_t_fail_rp", source=[1, 2, 3], parallel=True
            )
            with self.assertRaises(Exception):
                pipe.list
            # Pool is still alive — reuse_pool=True means output()
            # does not close it, and the exception was raised during
            # consumption (inside list()), not during dispatch.
            self.assertIsNotNone(pipe.pool)
            # Explicit close should work
            pipe.close()
            self.assertIsNone(pipe.pool)
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked after exception: %s" % _worker_threads(),
        )

    # -- context manager ---------------------------------------------------

    def test_context_manager_closes_pool(self):
        """``with SyncPipe(...)`` closes the pool on exit."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_ctx"):
            with SyncPipe(
                "_t_ctx", source=[1, 2, 3], parallel=True, reuse_pool=False
            ) as pipe:
                result = pipe.list
            self.assertIsNone(pipe.pool)
        self.assertEqual(sorted(result), [1, 2, 3])
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked with ctx mgr: %s" % _worker_threads(),
        )

    def test_context_manager_closes_pool_on_exception(self):
        """Context manager cleans up even when the body raises."""
        from riko.collections import SyncPipe

        baseline = len(_worker_threads())
        with mock_module("_t_ctx_fail", should_fail=True):
            with self.assertRaises(Exception):
                with SyncPipe(
                    "_t_ctx_fail",
                    source=[1, 2],
                    parallel=True,
                    reuse_pool=False,
                ) as pipe:
                    _ = pipe.list
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked after ctx mgr exception: %s"
            % _worker_threads(),
        )

    # -- API compatibility -------------------------------------------------

    def test_non_parallel_unchanged(self):
        """Non-parallel pipes still work identically."""
        from riko.collections import SyncPipe

        with mock_module("_t_nop"):
            pipe = SyncPipe("_t_nop", source=[1, 2, 3])
            self.assertFalse(pipe.parallelize)
            self.assertIsNone(pipe.pool)
            # output already applies multiplex() for processor pipes
            result = list(pipe.output)
            self.assertEqual(result, [1, 2, 3])

    def test_chaining_still_works(self):
        """Chained parallel pipes produce correct results and the
        original pool can be closed afterwards."""
        from riko.collections import SyncPipe

        with mock_module("_t_chain"):
            pipe = SyncPipe(
                "_t_chain", source=[1, 2, 3, 4], parallel=True
            )
            # __getattr__ creates a chained pipe via the mock module
            chained = pipe._t_chain
            result = chained.list
            self.assertEqual(sorted(result), [1, 2, 3, 4])
            # clean up original pool
            pipe.close()
            self.assertIsNone(pipe.pool)

    def test_explicit_pool_not_owned(self):
        """A pipe that receives an external pool does not close it."""
        from riko.collections import SyncPipe

        pool = ThreadPool(2)
        try:
            with mock_module("_t_ext"):
                pipe = SyncPipe(
                    "_t_ext",
                    source=[1, 2],
                    parallel=True,
                    pool=pool,
                )
                self.assertFalse(pipe._owns_pool)
                pipe.close()  # must NOT close the external pool
                self.assertIs(pool, pipe.pool)
                # pool is still usable
                self.assertEqual(list(pool.imap(lambda x: x, [10, 20])), [10, 20])
        finally:
            pool.close()
            pool.join()

    def test_close_idempotent(self):
        """Calling close() multiple times is safe."""
        from riko.collections import SyncPipe

        with mock_module("_t_idem"):
            pipe = SyncPipe(
                "_t_idem", source=[1], parallel=True, reuse_pool=False
            )
            pipe.close()
            pipe.close()
            pipe.close()
            self.assertIsNone(pipe.pool)


class TestSyncCollectionPoolLifecycle(unittest.TestCase):
    """SyncCollection — pool creation and teardown."""

    def test_non_parallel_no_pool(self):
        """Non-parallel SyncCollection must not create a pool."""
        from riko.collections import SyncCollection

        coll = SyncCollection([], parallel=False)
        self.assertIsNone(coll.pool)

    def test_parallel_cleans_up(self):
        """Parallel SyncCollection cleans up its ThreadPool after fetch."""
        from riko.collections import SyncCollection
        from unittest.mock import patch

        baseline = len(_worker_threads())
        fake_output = iter([{"title": "a"}])

        with patch("riko.collections.getpipe", return_value=fake_output):
            coll = SyncCollection([{"url": "x"}], parallel=True)
            self.assertIsNotNone(coll.pool)
            result = list(coll.fetch())

        self.assertIsNone(coll.pool)
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked: %s" % _worker_threads(),
        )

    def test_context_manager(self):
        """``with SyncCollection(...)`` closes the pool on exit."""
        from riko.collections import SyncCollection
        from unittest.mock import patch

        baseline = len(_worker_threads())
        fake_output = iter([])

        with patch("riko.collections.getpipe", return_value=fake_output):
            with SyncCollection([{"url": "x"}], parallel=True) as coll:
                self.assertIsNotNone(coll.pool)
                _ = list(coll.fetch())
            self.assertIsNone(coll.pool)

        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked: %s" % _worker_threads(),
        )

    def test_exception_cleans_up(self):
        """SyncCollection cleans up the pool when map dispatch itself raises."""
        from riko.collections import SyncCollection
        from unittest.mock import patch, MagicMock

        baseline = len(_worker_threads())

        # Make pool.imap_unordered raise *eagerly* (not lazily via worker
        # exceptions) so that fetch()'s try/except block is hit.
        coll = SyncCollection([{"url": "x"}], parallel=True)
        coll.map = MagicMock(side_effect=RuntimeError("map dispatch boom"))

        with self.assertRaises(RuntimeError):
            coll.fetch()
        self.assertIsNone(coll.pool)
        self.assertTrue(
            _wait_threads_gone(baseline),
            "worker threads leaked after exception: %s" % _worker_threads(),
        )

    def test_close_idempotent(self):
        """Calling close() multiple times is safe."""
        from riko.collections import SyncCollection

        coll = SyncCollection([{"url": "x"}], parallel=True)
        coll.close()
        coll.close()
        self.assertIsNone(coll.pool)


if __name__ == "__main__":
    unittest.main()

"""Tests for inventory download diagnostics."""

from __future__ import annotations

import logging
from concurrent import futures
from io import BytesIO
from typing import TYPE_CHECKING, Any, BinaryIO

import pytest

from mkdocstrings._internal.handlers.base import BaseHandler, Handlers, _InventoryLoadResult

if TYPE_CHECKING:
    from collections.abc import Iterator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _StubHandler(BaseHandler):
    """Minimal handler used in diagnostics tests."""

    name: str = "stub"
    domain: str = "py"

    def __init__(self, name: str = "stub") -> None:  # noqa: ARG002
        # Skip BaseHandler.__init__ which requires a theme and many other args.
        self.name = name

    @classmethod
    def load_inventory(
        cls,
        in_file: BinaryIO,
        url: str,
        base_url: str | None = None,
        **kwargs: Any,
    ) -> Iterator[tuple[str, str]]:
        """Yield a configurable list of items from the in-memory bytes."""
        data = in_file.read()
        # The bytes payload encodes items as "name url\n" lines.
        for line in data.decode().strip().splitlines():
            if line:
                name, item_url = line.split(" ", 1)
                yield name, item_url


class _FailingHandler(_StubHandler):
    """Handler that always raises during load_inventory."""

    @classmethod
    def load_inventory(  # type: ignore[override]
        cls,
        in_file: BinaryIO,
        url: str,
        base_url: str | None = None,
        **kwargs: Any,
    ) -> Iterator[tuple[str, str]]:
        raise ValueError("simulated parse failure")


def _make_handlers() -> Handlers:
    """Build a Handlers instance with no real handler config."""
    return Handlers(
        theme="material",
        default="stub",
        inventory_project="test",
        handlers_config={},
        tool_config=None,
    )


def _make_completed_future(result: bytes) -> futures.Future:
    """Return a real Future whose .result() returns *result*."""
    fut: futures.Future[bytes] = futures.Future()
    fut.set_result(result)
    return fut


def _make_failed_future(exc: Exception) -> futures.Future:
    """Return a real Future whose .result() raises *exc*."""
    fut: futures.Future[bytes] = futures.Future()
    fut.set_exception(exc)
    return fut


# ---------------------------------------------------------------------------
# Tests: _InventoryLoadResult dataclass
# ---------------------------------------------------------------------------


def test_inventory_load_result_success() -> None:
    """Successful result stores handler, URL, ref count."""
    r = _InventoryLoadResult(handler_name="python", url="https://example.com/objects.inv", success=True, ref_count=42)
    assert r.success
    assert r.ref_count == 42
    assert r.error is None


def test_inventory_load_result_failure() -> None:
    """Failed result records error reason and zero refs."""
    r = _InventoryLoadResult(
        handler_name="python",
        url="https://example.com/objects.inv",
        success=False,
        ref_count=0,
        error="ValueError: bad data",
    )
    assert not r.success
    assert r.error == "ValueError: bad data"


# ---------------------------------------------------------------------------
# Tests: _yield_inventory_items diagnostics collection
# ---------------------------------------------------------------------------


def test_diagnostics_successful_load() -> None:
    """Diagnostics record handler name, URL, and ref count on success."""
    handlers = _make_handlers()
    handler = _StubHandler("python")

    fut = _make_completed_future(b"os.path https://docs.python.org/os.path\nsys.exit https://docs.python.org/sys.exit\n")
    handlers._inv_futures = {fut: (handler, "https://docs.python.org/3/objects.inv", {})}

    items = list(handlers._yield_inventory_items())

    assert len(items) == 2
    diag = handlers.inventory_diagnostics
    assert len(diag) == 1
    assert diag[0].handler_name == "python"
    assert diag[0].url == "https://docs.python.org/3/objects.inv"
    assert diag[0].success
    assert diag[0].ref_count == 2
    assert diag[0].error is None


def test_diagnostics_handler_parse_failure() -> None:
    """Diagnostics record error reason when handler.load_inventory raises."""
    handlers = _make_handlers()
    handler = _FailingHandler("python")

    fut = _make_completed_future(b"some data")
    handlers._inv_futures = {fut: (handler, "https://example.com/objects.inv", {})}

    items = list(handlers._yield_inventory_items())

    assert items == []
    diag = handlers.inventory_diagnostics
    assert len(diag) == 1
    assert not diag[0].success
    assert diag[0].ref_count == 0
    assert "ValueError" in diag[0].error  # type: ignore[operator]
    assert "simulated parse failure" in diag[0].error  # type: ignore[operator]


def test_diagnostics_download_failure() -> None:
    """Diagnostics record error reason when the future itself raises (download error)."""
    handlers = _make_handlers()
    handler = _StubHandler("python")

    fut = _make_failed_future(ConnectionError("network unreachable"))
    handlers._inv_futures = {fut: (handler, "https://example.com/objects.inv", {})}

    items = list(handlers._yield_inventory_items())

    assert items == []
    diag = handlers.inventory_diagnostics
    assert len(diag) == 1
    assert not diag[0].success
    assert "ConnectionError" in diag[0].error  # type: ignore[operator]
    assert "network unreachable" in diag[0].error  # type: ignore[operator]


def test_diagnostics_multiple_inventories() -> None:
    """Diagnostics are collected for each URL, preserving handler association."""
    handlers = _make_handlers()
    py_handler = _StubHandler("python")
    rs_handler = _StubHandler("rust")

    fut1 = _make_completed_future(b"os.path https://docs.python.org/os.path\n")
    fut2 = _make_completed_future(b"std::io https://doc.rust-lang.org/std/io\nstd::fs https://doc.rust-lang.org/std/fs\n")
    fut3 = _make_failed_future(TimeoutError("timed out"))

    # Insert in order; _yield_inventory_items iterates in reverse.
    handlers._inv_futures = {
        fut1: (py_handler, "https://docs.python.org/3/objects.inv", {}),
        fut2: (rs_handler, "https://doc.rust-lang.org/std/objects.inv", {}),
        fut3: (py_handler, "https://broken.example.com/objects.inv", {}),
    }

    items = list(handlers._yield_inventory_items())

    assert len(items) == 3  # 1 from python + 2 from rust, 0 from broken
    diag = handlers.inventory_diagnostics
    assert len(diag) == 3

    # Diagnostics are in reversed iteration order (last future first).
    broken = next(d for d in diag if not d.success)
    assert broken.url == "https://broken.example.com/objects.inv"
    assert "TimeoutError" in broken.error  # type: ignore[operator]

    successes = [d for d in diag if d.success]
    assert {d.handler_name for d in successes} == {"python", "rust"}
    assert {d.ref_count for d in successes} == {1, 2}


def test_diagnostics_cleared_between_runs() -> None:
    """Diagnostics from a previous run are cleared before a new run."""
    handlers = _make_handlers()
    handler = _StubHandler("python")

    # First run.
    fut1 = _make_completed_future(b"a https://a\n")
    handlers._inv_futures = {fut1: (handler, "https://first.example.com/objects.inv", {})}
    list(handlers._yield_inventory_items())
    assert len(handlers.inventory_diagnostics) == 1

    # Second run with different data.
    fut2 = _make_completed_future(b"b https://b\nc https://c\n")
    handlers._inv_futures = {fut2: (handler, "https://second.example.com/objects.inv", {})}
    list(handlers._yield_inventory_items())

    diag = handlers.inventory_diagnostics
    assert len(diag) == 1
    assert diag[0].url == "https://second.example.com/objects.inv"
    assert diag[0].ref_count == 2


# ---------------------------------------------------------------------------
# Tests: auth info not leaked into logs
# ---------------------------------------------------------------------------


def test_diagnostics_log_strips_credentials(caplog: pytest.LogCaptureFixture) -> None:
    """Log messages and diagnostics must never contain embedded credentials."""
    caplog.set_level(logging.DEBUG, logger="mkdocs.plugins.mkdocstrings")
    handlers = _make_handlers()
    handler = _StubHandler("python")

    secret_url = "https://super_secret_token@private.example.com/objects.inv"
    fut = _make_completed_future(b"obj https://private.example.com/obj\n")
    handlers._inv_futures = {fut: (handler, secret_url, {})}

    list(handlers._yield_inventory_items())

    diag = handlers.inventory_diagnostics
    assert len(diag) == 1
    assert "super_secret_token" not in diag[0].url
    assert diag[0].url == "https://private.example.com/objects.inv"

    # Also verify no log record contains the token.
    for record in caplog.records:
        assert "super_secret_token" not in record.getMessage()


def test_diagnostics_error_log_strips_credentials(caplog: pytest.LogCaptureFixture) -> None:
    """Error log for a failed inventory must not contain credentials."""
    caplog.set_level(logging.DEBUG, logger="mkdocs.plugins.mkdocstrings")
    handlers = _make_handlers()
    handler = _StubHandler("python")

    secret_url = "https://user:password123@private.example.com/objects.inv"
    fut = _make_failed_future(ConnectionError("refused"))
    handlers._inv_futures = {fut: (handler, secret_url, {})}

    list(handlers._yield_inventory_items())

    for record in caplog.records:
        assert "password123" not in record.getMessage()
        assert "user:password" not in record.getMessage()


# ---------------------------------------------------------------------------
# Tests: log report format
# ---------------------------------------------------------------------------


def test_log_report_format(caplog: pytest.LogCaptureFixture) -> None:
    """The INFO-level report shows each URL, handler, and ref count or failure."""
    caplog.set_level(logging.INFO, logger="mkdocs.plugins.mkdocstrings")
    handlers = _make_handlers()
    py_handler = _StubHandler("python")
    rs_handler = _StubHandler("rust")

    fut_ok = _make_completed_future(b"os.path https://docs.python.org/os.path\n")
    fut_fail = _make_failed_future(OSError("disk full"))

    handlers._inv_futures = {
        fut_ok: (py_handler, "https://docs.python.org/3/objects.inv", {}),
        fut_fail: (rs_handler, "https://doc.rust-lang.org/std/objects.inv", {}),
    }

    list(handlers._yield_inventory_items())

    report_records = [r for r in caplog.records if "Inventory load report" in r.getMessage()]
    assert len(report_records) == 1
    report = report_records[0].getMessage()

    assert "https://docs.python.org/3/objects.inv [python] -> 1 ref(s)" in report
    assert "https://doc.rust-lang.org/std/objects.inv [rust] -> FAILED" in report
    assert "OSError: disk full" in report


def test_no_report_when_no_inventories(caplog: pytest.LogCaptureFixture) -> None:
    """When there are no futures to process, no report is logged."""
    caplog.set_level(logging.DEBUG, logger="mkdocs.plugins.mkdocstrings")
    handlers = _make_handlers()
    handlers._inv_futures = {}

    list(handlers._yield_inventory_items())

    assert not any("Inventory load report" in r.getMessage() for r in caplog.records)

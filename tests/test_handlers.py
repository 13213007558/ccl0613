# -*- coding: utf-8 -*-

"""Unit tests for the matchering.log handler system.

Covers:
- Backward-compatible text handlers (``mg.log(print)``)
- ``show_codes`` flag behaviour
- New structured ``event_handler`` / ``LogEvent`` dispatch
- Code-category helpers (``progress_codes``, ``warning_codes``)
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import List

import pytest

import matchering as mg
from matchering.log.codes import Code
from matchering.log.event import (
    LogEvent,
    Level,
    is_progress,
    is_warning,
    progress_codes,
    warning_codes,
)
from matchering.log.handlers import (
    _dispatch_event,
    debug,
    info,
    set_handlers,
    warning,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _reset_handlers():
    """Reset all handlers to dummy defaults before every test."""
    set_handlers()  # all defaults → dummy, event_handler=None
    yield
    set_handlers()


# ---------------------------------------------------------------------------
# 1. Backward-compatible text handlers
# ---------------------------------------------------------------------------

class TestTextHandlerBackwardCompat:
    """Existing ``mg.log(print)`` style must keep working unchanged."""

    def test_default_is_silent(self):
        """Calling info/warning/debug with no handlers set must not raise."""
        info(Code.INFO_LOADING)
        warning(Code.WARNING_TARGET_IS_LOSSY)
        debug("some debug text")

    def test_default_handler_receives_text(self):
        received: List[str] = []
        set_handlers(default_handler=received.append)
        info(Code.INFO_LOADING)
        assert len(received) == 1
        assert "Loading and analysis" in received[0]

    def test_show_codes_false(self):
        received: List[str] = []
        set_handlers(default_handler=received.append, show_codes=False)
        info(Code.INFO_LOADING)
        # Should NOT start with "2003:"
        assert not received[0].startswith("2003")
        assert "Loading and analysis" in received[0]

    def test_show_codes_true(self):
        received: List[str] = []
        set_handlers(default_handler=received.append, show_codes=True)
        info(Code.INFO_LOADING)
        assert received[0].startswith("2003:")
        assert "Loading and analysis" in received[0]

    def test_per_level_info_handler(self):
        info_msgs: List[str] = []
        warn_msgs: List[str] = []
        set_handlers(info_handler=info_msgs.append, warning_handler=warn_msgs.append)

        info(Code.INFO_MATCHING_LEVELS)
        warning(Code.WARNING_TARGET_IS_CLIPPING)

        assert len(info_msgs) == 1
        assert "Matching levels" in info_msgs[0]
        assert len(warn_msgs) == 1
        assert "clipping" in warn_msgs[0].lower()

    def test_debug_handler_receives_raw_string(self):
        received: List[str] = []
        set_handlers(debug_handler=received.append)
        debug("raw debug line")
        assert received == ["raw debug line"]

    def test_print_as_handler(self):
        """Passing the built-in ``print`` must not raise."""
        set_handlers(default_handler=print)
        info(Code.INFO_COMPLETED)  # should not raise


# ---------------------------------------------------------------------------
# 2. Structured event_handler dispatch
# ---------------------------------------------------------------------------

class TestEventDispatch:
    """The new ``event_handler`` callback receives ``LogEvent`` objects."""

    def test_info_event(self):
        events: List[LogEvent] = []
        set_handlers(event_handler=events.append)

        info(Code.INFO_LOADING)

        assert len(events) == 1
        evt = events[0]
        assert evt.code == 2003
        assert evt.level == Level.INFO
        assert "Loading and analysis" in evt.message

    def test_warning_event(self):
        events: List[LogEvent] = []
        set_handlers(event_handler=events.append)

        warning(Code.WARNING_TARGET_IS_LOSSY)

        assert len(events) == 1
        evt = events[0]
        assert evt.code == 3004
        assert evt.level == Level.WARNING
        assert "lossy" in evt.message.lower()

    def test_debug_event(self):
        events: List[LogEvent] = []
        set_handlers(event_handler=events.append)

        debug("some trace output")

        assert len(events) == 1
        evt = events[0]
        assert evt.code is None
        assert evt.level == Level.DEBUG
        assert evt.message == "some trace output"

    def test_event_timestamp_is_iso8601(self):
        events: List[LogEvent] = []
        set_handlers(event_handler=events.append)
        info(Code.INFO_COMPLETED)

        ts = events[0].timestamp
        # Should parse as ISO-8601
        dt = datetime.fromisoformat(ts)
        assert dt.year >= 2024

    def test_event_handler_and_text_handler_both_fire(self):
        """event_handler and text handler are independent and both called."""
        texts: List[str] = []
        events: List[LogEvent] = []
        set_handlers(default_handler=texts.append, event_handler=events.append)

        info(Code.INFO_FINALIZING)

        assert len(texts) == 1
        assert len(events) == 1
        assert "Final processing" in texts[0]
        assert events[0].code == 2007

    def test_no_event_handler_is_safe(self):
        """When event_handler is None (default), dispatch is a no-op."""
        set_handlers(default_handler=lambda s: None)  # text only
        info(Code.INFO_LOADING)  # must not raise

    def test_event_handler_show_codes_affects_message(self):
        """show_codes should affect the message text inside the LogEvent too."""
        events: List[LogEvent] = []
        set_handlers(event_handler=events.append, show_codes=True)

        info(Code.INFO_MATCHING_FREQS)

        assert events[0].message.startswith("2005:")

    def test_multiple_events_in_order(self):
        events: List[LogEvent] = []
        set_handlers(event_handler=events.append)

        info(Code.INFO_LOADING)
        info(Code.INFO_MATCHING_LEVELS)
        info(Code.INFO_MATCHING_FREQS)
        warning(Code.WARNING_TARGET_IS_CLIPPING)

        assert [e.code for e in events] == [2003, 2004, 2005, 3001]
        assert [e.level for e in events] == [
            Level.INFO,
            Level.INFO,
            Level.INFO,
            Level.WARNING,
        ]


# ---------------------------------------------------------------------------
# 3. Code-category helpers
# ---------------------------------------------------------------------------

class TestCodeCategoryHelpers:
    """progress_codes() / warning_codes() / is_progress() / is_warning()."""

    def test_progress_codes_returns_set(self):
        codes = progress_codes()
        assert isinstance(codes, set)
        assert Code.INFO_LOADING in codes
        assert Code.INFO_COMPLETED in codes
        assert len(codes) == 10

    def test_warning_codes_returns_set(self):
        codes = warning_codes()
        assert isinstance(codes, set)
        assert Code.WARNING_TARGET_IS_CLIPPING in codes
        assert Code.WARNING_TARGET_IS_LOSSY in codes
        assert len(codes) == 4

    def test_progress_codes_is_copy(self):
        """Mutating the returned set must not affect the internal set."""
        codes = progress_codes()
        codes.add(9999)
        assert 9999 not in progress_codes()

    def test_is_progress(self):
        assert is_progress(2003) is True
        assert is_progress(2010) is True
        assert is_progress(3001) is False
        assert is_progress(4001) is False

    def test_is_warning(self):
        assert is_warning(3001) is True
        assert is_warning(3004) is True
        assert is_warning(2003) is False
        assert is_warning(4001) is False


# ---------------------------------------------------------------------------
# 4. LogEvent dataclass
# ---------------------------------------------------------------------------

class TestLogEvent:
    """LogEvent structural properties."""

    def test_log_event_is_frozen(self):
        evt = LogEvent(code=2003, level=Level.INFO, message="test")
        with pytest.raises(AttributeError):
            evt.code = 9999  # type: ignore[misc]

    def test_log_event_to_dict(self):
        from dataclasses import asdict
        evt = LogEvent(code=2003, level="info", message="Loading and analysis")
        d = asdict(evt)
        assert d["code"] == 2003
        assert d["level"] == "info"
        assert d["message"] == "Loading and analysis"
        assert "timestamp" in d

    def test_log_event_json_serializable(self):
        """LogEvent must be trivially JSON-serializable for web queue use."""
        import json
        from dataclasses import asdict
        evt = LogEvent(code=3001, level=Level.WARNING, message="clipping detected")
        payload = json.dumps(asdict(evt))
        parsed = json.loads(payload)
        assert parsed["code"] == 3001
        assert parsed["level"] == "warning"


# ---------------------------------------------------------------------------
# 5. Public API surface
# ---------------------------------------------------------------------------

class TestPublicAPI:
    """Ensure the new types are accessible from ``import matchering as mg``."""

    def test_mg_log_is_set_handlers(self):
        assert mg.log is set_handlers

    def test_mg_exposes_code(self):
        assert hasattr(mg, "Code")
        assert mg.Code.INFO_LOADING == 2003

    def test_mg_exposes_log_event(self):
        assert hasattr(mg, "LogEvent")

    def test_mg_exposes_level(self):
        assert hasattr(mg, "Level")
        assert mg.Level.INFO == "info"

    def test_mg_exposes_progress_codes(self):
        assert hasattr(mg, "progress_codes")
        assert callable(mg.progress_codes)

    def test_mg_exposes_warning_codes(self):
        assert hasattr(mg, "warning_codes")
        assert callable(mg.warning_codes)

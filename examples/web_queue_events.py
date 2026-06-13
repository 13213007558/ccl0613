# -*- coding: utf-8 -*-

"""
Web Queue Integration Example
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Demonstrates how to use the structured ``event_handler`` callback to
feed real-time progress and warning events to a web frontend via a
message queue (e.g., Redis Pub/Sub, WebSocket, or Celery task state).

Key points:
- ``event_handler`` receives a ``LogEvent`` dataclass with ``code``,
  ``level``, ``message``, and ``timestamp`` fields.
- The existing text-based handlers (``print``, custom functions) keep
  working exactly as before — ``event_handler`` is purely additive.
- ``mg.progress_codes()`` / ``mg.warning_codes()`` give you the stable
  code sets to classify events on the frontend.

Usage (standalone demo, no audio files needed)::

    python examples/web_queue_events.py
"""

import json
import matchering as mg
from dataclasses import asdict

# ---------------------------------------------------------------------------
# Simulate a message-queue publisher (replace with Redis/WS/Celery in prod)
# ---------------------------------------------------------------------------

class FakeQueue:
    """Minimal stand-in for a web-socket or pub/sub publisher."""

    def __init__(self):
        self.messages: list[dict] = []

    def publish(self, event: mg.LogEvent):
        payload = asdict(event)
        self.messages.append(payload)

        # Classify the event for the frontend
        if mg.is_progress(event.code):
            kind = "progress"
        elif mg.is_warning(event.code):
            kind = "warning"
        else:
            kind = "debug"

        print(f"  [queue:{kind}] code={event.code}  {event.message}")


queue = FakeQueue()


# ---------------------------------------------------------------------------
# Register handlers — both legacy text output AND structured events
# ---------------------------------------------------------------------------

mg.log(
    default_handler=print,          # legacy: text still goes to stdout
    event_handler=queue.publish,    # new: structured events go to the queue
    show_codes=True,                # legacy: prefix text with 4-digit code
)


# ---------------------------------------------------------------------------
# Simulate a processing pipeline (normally mg.process(...) would do this)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    from matchering.log.handlers import info, warning, debug

    print("=== Web Queue Event Demo ===\n")

    info(mg.Code.INFO_UPLOADING)
    info(mg.Code.INFO_WAITING)
    info(mg.Code.INFO_LOADING)
    info(mg.Code.INFO_MATCHING_LEVELS)
    warning(mg.Code.WARNING_TARGET_IS_LOSSY)
    info(mg.Code.INFO_MATCHING_FREQS)
    info(mg.Code.INFO_CORRECTING_LEVELS)
    info(mg.Code.INFO_FINALIZING)
    info(mg.Code.INFO_EXPORTING)
    info(mg.Code.INFO_MAKING_PREVIEWS)
    info(mg.Code.INFO_COMPLETED)

    print(f"\n=== {len(queue.messages)} events published to queue ===\n")

    # Show what the frontend would receive as JSON
    print("Frontend JSON payload for the last event:")
    print(json.dumps(queue.messages[-1], indent=2))

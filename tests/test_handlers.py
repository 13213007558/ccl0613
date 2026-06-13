# -*- coding: utf-8 -*-

"""Unit tests for the Matchering structured-logging handlers.

These exercise the public logging surface (``mg.log`` / ``info`` / ``warning``)
and focus on the new ``code_handler`` structured-event callback while making
sure the classic string handlers and ``show_codes`` keep behaving as before.
"""

import unittest

import matchering as mg
from matchering.log import Code, LogEvent, info, warning


class LogHandlersTest(unittest.TestCase):
    def setUp(self):
        # Reset to a fully no-op handler set before each test so that state
        # from previous tests (or the host process) does not leak in.
        mg.log()

    def test_code_handler_receives_structured_info_event(self):
        events = []
        mg.log(code_handler=events.append)

        info(Code.INFO_MATCHING_LEVELS)

        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertIsInstance(event, LogEvent)
        self.assertEqual(event.code, 2004)
        self.assertEqual(event.name, "INFO_MATCHING_LEVELS")
        self.assertEqual(event.level, "info")
        self.assertEqual(event.message, "Matching levels")

    def test_code_handler_receives_structured_warning_event(self):
        events = []
        mg.log(code_handler=events.append)

        warning(Code.WARNING_TARGET_IS_CLIPPING)

        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event.code, 3001)
        self.assertEqual(event.name, "WARNING_TARGET_IS_CLIPPING")
        self.assertEqual(event.level, "warning")
        self.assertTrue(event.message.startswith("Audio clipping is detected"))

    def test_event_code_is_plain_int(self):
        # The frontend keys on a stable, JSON-serializable integer.
        events = []
        mg.log(code_handler=events.append)

        info(Code.INFO_COMPLETED)

        self.assertEqual(type(events[0].code), int)
        self.assertEqual(events[0].code, int(Code.INFO_COMPLETED))

    def test_string_handlers_still_receive_plain_messages(self):
        # Backward compatibility: classic string handlers keep working and
        # fire alongside the new structured callback.
        messages = []
        events = []
        mg.log(
            info_handler=messages.append,
            warning_handler=messages.append,
            code_handler=events.append,
        )

        info(Code.INFO_LOADING)
        warning(Code.WARNING_TARGET_IS_LOSSY)

        self.assertEqual(messages[0], "Loading and analysis")
        self.assertTrue(
            messages[1].startswith("Presumably the TARGET audio format is lossy")
        )
        self.assertEqual([e.code for e in events], [2003, 3004])

    def test_default_handler_does_not_receive_events(self):
        # The classic mg.log(print) style must NOT suddenly receive LogEvent
        # objects: code_handler defaults to a no-op, never to default_handler.
        received = []
        mg.log(received.append)  # default_handler only, no code_handler

        info(Code.INFO_LOADING)
        warning(Code.WARNING_TARGET_IS_CLIPPING)

        self.assertEqual(len(received), 2)
        self.assertTrue(all(isinstance(item, str) for item in received))
        self.assertFalse(any(isinstance(item, LogEvent) for item in received))

    def test_show_codes_still_toggles_verbose_messages(self):
        # show_codes must behave exactly as before. We assert version-robustly
        # (IntEnum str formatting differs across Python versions): with codes
        # on, the message is prefixed; with codes off, it is the plain text.
        plain = []
        mg.log(plain.append, show_codes=False)
        info(Code.INFO_LOADING)
        self.assertEqual(plain[0], "Loading and analysis")

        verbose = []
        mg.log(verbose.append, show_codes=True)
        info(Code.INFO_LOADING)
        self.assertNotEqual(verbose[0], "Loading and analysis")
        self.assertTrue(verbose[0].endswith("Loading and analysis"))

    def test_handlers_default_to_noop(self):
        # With no handlers configured, calls are silent and must not raise.
        mg.log()
        info(Code.INFO_LOADING)
        warning(Code.WARNING_TARGET_IS_CLIPPING)


if __name__ == "__main__":
    unittest.main()

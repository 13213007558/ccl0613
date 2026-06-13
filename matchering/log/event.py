# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

from typing import NamedTuple

from .codes import Code
from .explanations import get_explanation_handler


class LogEvent(NamedTuple):
    """A structured logging event for machine consumption.

    Unlike the plain string passed to the classic handlers, this carries the
    stable integer ``code`` (see ``LOG_CODES.md``) together with its symbolic
    ``name``, the ``level`` ("info" or "warning") and the human-readable
    ``message``. It is convenient for feeding web queues / frontends that react
    to the stable codes regardless of platform or wording.
    """

    code: int
    name: str
    level: str
    message: str


def make_event(level: str, code: Code) -> LogEvent:
    return LogEvent(
        code=int(code),
        name=code.name,
        level=level,
        message=get_explanation_handler()(code),
    )

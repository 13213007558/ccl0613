"""Computation of node duration, run time and cost"""

import functools
import math
from typing import Dict, Optional

import mara_db.config
import mara_db.dbs
from .. import pipelines


def _as_float(value, default: Optional[float] = None) -> Optional[float]:
    """
    Coerces a numeric value coming from the database into a plain ``float``.

    Historical durations and run times are read from ``NUMERIC`` columns and
    therefore arrive as ``decimal.Decimal`` values, while missing history shows
    up as ``None`` (SQL ``NULL``). Mixing those with plain Python numbers makes
    cost based sorting and UI formatting behave inconsistently, so every value
    is funnelled through this helper.

    Args:
        value: A ``Decimal``, ``int``, ``float`` or ``None``.
        default: The value returned when ``value`` is ``None`` (missing).

    Returns:
        ``float(value)``, or ``default`` when the value is missing.
    """
    if value is None:
        return default
    return float(value)


def node_durations_and_run_times(node: pipelines.Node) -> Dict[tuple, list]:  # list = [Optional[float], Optional[float]]
    """
    Returns for children of `node` the average duration and run time (sum of average duration of all leaf nodes)

    Args:
        node: The parent node

    Returns:
        A dictionary of {(node_path,): [avg_duration, avg_run_time]} entries for all children of `node`

    """
    with mara_db.dbs.cursor_context('mara') as cursor:
        cursor.execute(f"""
WITH child_nodes AS
       (SELECT node.node_path [ 0 : {'%(level)s'} + 1]                     AS node_path,
               avg(CASE -- direct children
                     WHEN array_length(node.node_path, 1) = {'%(level)s'} + 1
                       THEN extract(EPOCH FROM end_time - start_time) END) AS avg_duration,
               avg(CASE -- all children except pipelines
                     WHEN NOT is_pipeline
                       THEN extract(EPOCH FROM end_time - start_time) END) AS avg_run_time
        FROM data_integration_node_run node
        WHERE node.node_path [ 0 : {'%(level)s'}] = %(path)s
          AND array_length(node.node_path, 1) > {'%(level)s'}
          AND succeeded = TRUE
        GROUP BY node.node_path)
SELECT node_path,
       round(avg(avg_duration)::NUMERIC, 1) AS avg_duration,
       round(sum(avg_run_time)::NUMERIC, 1) AS avg_run_time
FROM child_nodes
GROUP BY node_path;""", {'path': node.path(), 'level': len(node.path())})

        # NUMERIC columns come back as Decimal and absent values as None; normalize
        # both to float / None so all consumers see consistent numeric types.
        return {tuple(row[0]): [_as_float(row[1]), _as_float(row[2])]
                for row in cursor.fetchall()}


def compute_cost(node: pipelines.Node, node_durations_and_run_times: Dict[tuple, list]) -> float:  # list = [Optional[float], Optional[float]]
    """
    Computes the cost of a node as maximum cumulative run time of a node and all its downstreams.
    Stores the result in `node` and also returns it

    Args:
        node: The node for which to compute the cost
        node_durations_and_run_times: Duration and run time information as computed by
                                      the `node_durations_and_run_times` function
    """
    path = tuple(node.path())
    if node.cost is None:
        # historical run time of this node (the second entry); missing history or
        # a NULL value is treated as a cost of 0
        run_time = node_durations_and_run_times.get(path, (None, None))[1]
        downstream_cost = max(
                [compute_cost(downstream, node_durations_and_run_times)
                 for downstream in node.downstreams] or [0.0])
        node.cost = _as_float(downstream_cost, 0.0) + _as_float(run_time, 0.0)

    return node.cost


@functools.lru_cache(maxsize=None)
def format_duration(duration: float) -> str:
    """
    Formats a duration in human readable form

    Args:
        duration: A duration in seconds

    Returns:
        The duration as a string

    Examples:
        >>>> print(format_duration(0.12))
        0.12s

        >>>> print(format_duration(5.6))
        5.6s

        >>>> print(format_duration(70.2))
        1:10m

        >>>> print(format_duration(4000))
        1:06h
    """
    if duration is None or duration == '':
        return ''

    # durations may arrive as Decimal (NUMERIC columns); normalize to float
    duration = float(duration)

    hours = math.floor(duration / 3600)
    duration -= 3600 * hours

    minutes = math.floor(duration / 60)
    duration -= 60 * minutes

    seconds = math.floor(duration)

    if hours:
        return f"{hours}:{str(minutes).rjust(2, '0')[:2]}h"
    elif minutes:
        return f"{minutes}:{str(seconds).rjust(2, '0')[:2]}m"
    else:
        return f"{round(duration, 1)}s"

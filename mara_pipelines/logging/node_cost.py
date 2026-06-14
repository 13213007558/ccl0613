"""Computation of node duration, run time and cost"""

import functools
import math
from decimal import Decimal
from typing import Dict

import mara_db.config
import mara_db.dbs
from .. import pipelines


def _to_float(value) -> float:
    """Safely convert a database value to float.

    Handles ``None``, ``Decimal``, empty strings and any numeric type
    returned by PostgreSQL (``numeric`` columns come back as ``Decimal``).

    Returns:
        A plain ``float``. Missing / empty values become ``0.0``.
    """
    if value is None or value == '':
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def node_durations_and_run_times(node: pipelines.Node) -> Dict[tuple, object]:  # object = [float, float]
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

        # Coerce Decimal/None values from the database to plain floats so
        # downstream code (sorting, arithmetic, formatting) works reliably.
        return {tuple(row[0]): [_to_float(row[1]), _to_float(row[2])]
                for row in cursor.fetchall()}


def compute_cost(node: pipelines.Node, node_durations_and_run_times: Dict[tuple, object]) -> float:  # object = [float, float]
    """
    Computes the cost of a node as maximum cumulative run time of a node and all its downstreams.
    Stores the result in `node` and also returns it

    Args:
        node: The node for which to compute the cost
        node_durations_and_run_times: Duration and run time information as returned by
                                      the `node_durations_and_run_times` function
    """
    path = tuple(node.path())
    if node.cost is None:
        downstream_costs = [compute_cost(downstream, node_durations_and_run_times)
                            for downstream in node.downstreams]
        max_downstream_cost = max(downstream_costs) if downstream_costs else 0.0

        run_time_info = node_durations_and_run_times.get(path)
        # Safely extract the run-time component (index 1). The value may be
        # missing, None, or a Decimal when the DB returns ``numeric``.
        if run_time_info and len(run_time_info) > 1:
            own_run_time = _to_float(run_time_info[1])
        else:
            own_run_time = 0.0

        node.cost = max_downstream_cost + own_run_time

    # Guarantee a float even if node.cost was set externally (e.g. Decimal)
    if not isinstance(node.cost, float):
        node.cost = _to_float(node.cost)

    return node.cost


@functools.lru_cache(maxsize=None)
def format_duration(duration) -> str:
    """
    Formats a duration in human readable form

    Args:
        duration: A duration in seconds (float, int, Decimal, None, or empty string)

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

    # Coerce Decimal or string-numeric values to float so math.floor works
    # reliably. If the conversion fails, treat as empty.
    if not isinstance(duration, (int, float)):
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            return ''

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

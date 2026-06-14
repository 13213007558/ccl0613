"""Tests for mara_pipelines.logging.node_cost

Covers:
- ``_to_float`` helper: Decimal, None, empty string, invalid inputs
- ``compute_cost``: missing history, None run times, Decimal values, normal floats,
  pre-set ``node.cost``, and diamond dependency graphs
- ``format_duration``: Decimal inputs, None, empty string, boundary values
- Priority sort stability: the execution queue sort must not crash when nodes
  have mixed cost types (None, Decimal, float) — simulates what
  ``execution.py`` does before dequeuing.
"""

import pytest
from decimal import Decimal
from unittest.mock import patch, MagicMock

from mara_app.monkey_patch import patch as monkey_patch
import mara_db.config
monkey_patch(mara_db.config.databases)(lambda: {})

from mara_pipelines.pipelines import Pipeline, Task
from mara_pipelines.commands.python import RunFunction
from mara_pipelines.logging import node_cost


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_pipeline_with_tasks(task_specs, dependencies=None):
    """Build a pipeline with tasks and optional dependencies.

    Args:
        task_specs: list of (id, description) tuples
        dependencies: list of (upstream_id, downstream_id) tuples

    Returns:
        The pipeline object.
    """
    pipeline = Pipeline(id='test_pipeline', description='test')
    for tid, desc in task_specs:
        pipeline.add(Task(id=tid, description=desc,
                          commands=[RunFunction(function=lambda: True)]))
    if dependencies:
        for up, down in dependencies:
            pipeline.add_dependency(up, down)
    return pipeline


# ===========================================================================
# _to_float
# ===========================================================================

class TestToFloat:
    def test_none_returns_zero(self):
        assert node_cost._to_float(None) == 0.0

    def test_empty_string_returns_zero(self):
        assert node_cost._to_float('') == 0.0

    def test_decimal_is_converted(self):
        assert node_cost._to_float(Decimal('3.14')) == pytest.approx(3.14)
        assert isinstance(node_cost._to_float(Decimal('3.14')), float)

    def test_decimal_zero_returns_zero(self):
        # Decimal(0) is falsy — must still become 0.0, not be skipped
        assert node_cost._to_float(Decimal('0')) == 0.0
        assert isinstance(node_cost._to_float(Decimal('0')), float)

    def test_int_is_converted(self):
        assert node_cost._to_float(42) == 42.0
        assert isinstance(node_cost._to_float(42), float)

    def test_float_passes_through(self):
        assert node_cost._to_float(1.5) == 1.5

    def test_invalid_string_returns_zero(self):
        assert node_cost._to_float('not-a-number') == 0.0

    def test_negative_decimal(self):
        assert node_cost._to_float(Decimal('-2.5')) == pytest.approx(-2.5)


# ===========================================================================
# compute_cost
# ===========================================================================

class TestComputeCost:
    """Test compute_cost under various scenarios."""

    def _reset_costs(self, pipeline):
        """Reset all node.cost to None so compute_cost recomputes."""
        for node in pipeline.nodes.values():
            node.cost = None

    def test_no_history_returns_zero_cost(self):
        """Nodes without any historical data should get cost 0.0."""
        pipeline = _make_pipeline_with_tasks([
            ('task_a', 'A'), ('task_b', 'B')
        ])
        result = node_cost.compute_cost(pipeline.nodes['task_a'], {})
        assert result == 0.0
        assert isinstance(result, float)

    def test_float_run_time(self):
        """Normal float run times should be used directly."""
        pipeline = _make_pipeline_with_tasks([('task_a', 'A')])
        durations = {('task_a',): [10.0, 25.5]}
        result = node_cost.compute_cost(pipeline.nodes['task_a'], durations)
        assert result == pytest.approx(25.5)

    def test_decimal_run_time_is_coerced(self):
        """Decimal run times from the DB must be coerced to float."""
        pipeline = _make_pipeline_with_tasks([('task_a', 'A')])
        durations = {('task_a',): [Decimal('10.0'), Decimal('25.5')]}
        result = node_cost.compute_cost(pipeline.nodes['task_a'], durations)
        assert result == pytest.approx(25.5)
        assert isinstance(result, float)

    def test_none_run_time_treated_as_zero(self):
        """If the DB returned NULL for run time, cost should be 0."""
        pipeline = _make_pipeline_with_tasks([('task_a', 'A')])
        durations = {('task_a',): [None, None]}
        result = node_cost.compute_cost(pipeline.nodes['task_a'], durations)
        assert result == 0.0

    def test_missing_from_dict(self):
        """Node not present in durations dict at all → cost 0."""
        pipeline = _make_pipeline_with_tasks([('task_a', 'A')])
        result = node_cost.compute_cost(pipeline.nodes['task_a'], {})
        assert result == 0.0

    def test_downstream_chain_accumulates(self):
        """Cost should accumulate along a dependency chain: A → B → C."""
        pipeline = _make_pipeline_with_tasks(
            [('task_a', 'A'), ('task_b', 'B'), ('task_c', 'C')],
            dependencies=[('task_a', 'task_b'), ('task_b', 'task_c')]
        )
        durations = {
            ('task_a',): [10.0, 10.0],
            ('task_b',): [20.0, 20.0],
            ('task_c',): [30.0, 30.0],
        }
        # A depends on B depends on C.
        # C cost = 30 (no downstreams)
        # B cost = 30 (C) + 20 = 50
        # A cost = 50 (B) + 10 = 60
        result = node_cost.compute_cost(pipeline.nodes['task_a'], durations)
        assert result == pytest.approx(60.0)

    def test_diamond_dependency(self):
        """Diamond: A → {B, C} → D. Cost of A should take the max path."""
        pipeline = _make_pipeline_with_tasks(
            [('task_a', 'A'), ('task_b', 'B'), ('task_c', 'C'), ('task_d', 'D')],
            dependencies=[
                ('task_a', 'task_b'), ('task_a', 'task_c'),
                ('task_b', 'task_d'), ('task_c', 'task_d'),
            ]
        )
        durations = {
            ('task_a',): [0.0, 5.0],
            ('task_b',): [0.0, 10.0],
            ('task_c',): [0.0, 20.0],
            ('task_d',): [0.0, 15.0],
        }
        # D cost = 15
        # B cost = 15 + 10 = 25
        # C cost = 15 + 20 = 35
        # A cost = max(25, 35) + 5 = 40
        result = node_cost.compute_cost(pipeline.nodes['task_a'], durations)
        assert result == pytest.approx(40.0)

    def test_mixed_decimal_and_float_downstreams(self):
        """When some nodes have Decimal costs and others float, sorting must work."""
        pipeline = _make_pipeline_with_tasks(
            [('task_a', 'A'), ('task_b', 'B')],
            dependencies=[('task_a', 'task_b')]
        )
        durations = {
            ('task_a',): [Decimal('5'), Decimal('5')],
            ('task_b',): [10.0, 10.0],
        }
        result = node_cost.compute_cost(pipeline.nodes['task_a'], durations)
        # A cost = max(B cost) + own = 10 + 5 = 15
        assert result == pytest.approx(15.0)
        assert isinstance(result, float)

    def test_precomputed_cost_is_not_overwritten(self):
        """If node.cost is already set, compute_cost should return it as-is."""
        pipeline = _make_pipeline_with_tasks([('task_a', 'A')])
        pipeline.nodes['task_a'].cost = 42.0
        result = node_cost.compute_cost(pipeline.nodes['task_a'], {})
        assert result == 42.0

    def test_preset_decimal_cost_is_coerced(self):
        """If node.cost was set externally as Decimal, it should be coerced to float."""
        pipeline = _make_pipeline_with_tasks([('task_a', 'A')])
        pipeline.nodes['task_a'].cost = Decimal('99.9')
        result = node_cost.compute_cost(pipeline.nodes['task_a'], {})
        assert result == pytest.approx(99.9)
        assert isinstance(result, float)

    def test_empty_string_run_time(self):
        """Empty string run time (e.g. UI default) should be treated as 0."""
        pipeline = _make_pipeline_with_tasks([('task_a', 'A')])
        durations = {('task_a',): ['', '']}
        result = node_cost.compute_cost(pipeline.nodes['task_a'], durations)
        assert result == 0.0


# ===========================================================================
# format_duration
# ===========================================================================

class TestFormatDuration:
    def test_none_returns_empty(self):
        assert node_cost.format_duration(None) == ''

    def test_empty_string_returns_empty(self):
        assert node_cost.format_duration('') == ''

    def test_zero_seconds(self):
        assert node_cost.format_duration(0) == '0s'

    def test_sub_second(self):
        assert node_cost.format_duration(0.12) == '0.1s'

    def test_seconds(self):
        assert node_cost.format_duration(5.6) == '5.6s'

    def test_minutes(self):
        assert node_cost.format_duration(70.2) == '1:10m'

    def test_hours(self):
        assert node_cost.format_duration(4000) == '1:06h'

    def test_decimal_input(self):
        """Decimal from the database should be formatted correctly."""
        assert node_cost.format_duration(Decimal('5.6')) == '5.6s'

    def test_decimal_minutes(self):
        assert node_cost.format_duration(Decimal('70.2')) == '1:10m'

    def test_decimal_zero(self):
        # Decimal('0') → float(0.0) → round(0.0, 1) = 0.0 → "0.0s"
        assert node_cost.format_duration(Decimal('0')) == '0.0s'

    def test_integer_input(self):
        assert node_cost.format_duration(120) == '2:00m'

    def test_large_value(self):
        assert node_cost.format_duration(36000) == '10:00h'

    def test_invalid_string_returns_empty(self):
        """Non-numeric string should not crash."""
        assert node_cost.format_duration('bad') == ''


# ===========================================================================
# Priority sort stability (simulates execution.py queue logic)
# ===========================================================================

class TestPrioritySortStability:
    """
    These tests verify that the priority queue sort in execution.py
    does not crash or produce non-deterministic results when node costs
    are None, Decimal, float, or a mixture.
    """

    def test_sort_with_all_none_costs(self):
        """All nodes with None cost should sort without crashing."""
        pipeline = _make_pipeline_with_tasks(
            [('task_a', 'A'), ('task_b', 'B'), ('task_c', 'C')]
        )
        nodes = list(pipeline.nodes.values())
        # All costs are None by default — the sort key must handle this
        nodes.sort(key=lambda n: n.cost if n.cost is not None else 0.0, reverse=True)
        # Should not raise; order is undefined but stable
        assert len(nodes) == 3

    def test_sort_with_mixed_types(self):
        """Nodes with Decimal, float, and None costs should sort together."""
        pipeline = _make_pipeline_with_tasks(
            [('task_a', 'A'), ('task_b', 'B'), ('task_c', 'C')]
        )
        nodes = list(pipeline.nodes.values())
        nodes[0].cost = Decimal('10.5')
        nodes[1].cost = 20.0
        nodes[2].cost = None

        # This is the sort expression from execution.py (after our fix)
        nodes.sort(key=lambda n: n.cost if n.cost is not None else 0.0, reverse=True)

        # task_b (20.0) should be first, task_a (10.5) second, task_c (None→0) last
        assert nodes[0].id == 'task_b'
        assert nodes[1].id == 'task_a'
        assert nodes[2].id == 'task_c'

    def test_sort_all_decimals(self):
        """All Decimal costs should sort correctly."""
        pipeline = _make_pipeline_with_tasks(
            [('task_a', 'A'), ('task_b', 'B'), ('task_c', 'C')]
        )
        nodes = list(pipeline.nodes.values())
        nodes[0].cost = Decimal('5.0')
        nodes[1].cost = Decimal('15.0')
        nodes[2].cost = Decimal('10.0')

        nodes.sort(key=lambda n: n.cost if n.cost is not None else 0.0, reverse=True)
        assert [n.id for n in nodes] == ['task_b', 'task_c', 'task_a']

    def test_compute_cost_then_sort(self):
        """End-to-end: compute costs for a DAG then sort — must not crash."""
        pipeline = _make_pipeline_with_tasks(
            [('task_a', 'A'), ('task_b', 'B'), ('task_c', 'C'), ('task_d', 'D')],
            dependencies=[
                ('task_a', 'task_c'),
                ('task_b', 'task_c'),
                ('task_c', 'task_d'),
            ]
        )
        # Simulate mixed DB types: some Decimal, some float, one missing
        durations = {
            ('task_a',): [Decimal('5'), Decimal('5')],
            ('task_b',): [10.0, 10.0],
            # task_c intentionally missing from history
            ('task_d',): [Decimal('3'), Decimal('3')],
        }

        for node in pipeline.nodes.values():
            node_cost.compute_cost(node, durations)

        nodes = list(pipeline.nodes.values())
        nodes.sort(key=lambda n: n.cost if n.cost is not None else 0.0, reverse=True)

        # Verify all costs are float and sortable
        for n in nodes:
            assert isinstance(n.cost, float), f"{n.id}.cost is {type(n.cost)}, not float"
        # Verify descending order
        costs = [n.cost for n in nodes]
        assert costs == sorted(costs, reverse=True)

    def test_execution_queue_scenario_no_regression(self):
        """
        Simulate the exact execution.py queue() scenario:
        compute_cost for each node, append to queue, sort by cost descending.
        This must not raise and must produce a deterministic order.
        """
        pipeline = _make_pipeline_with_tasks(
            [('extract_users', 'extract users'),
             ('extract_orders', 'extract orders'),
             ('transform_users', 'transform users'),
             ('transform_orders', 'transform orders'),
             ('load_warehouse', 'load warehouse')],
            dependencies=[
                ('extract_users', 'transform_users'),
                ('extract_orders', 'transform_orders'),
                ('transform_users', 'load_warehouse'),
                ('transform_orders', 'load_warehouse'),
            ]
        )

        # Realistic mixed-type durations (as the DB might return)
        durations = {
            ('extract_users',): [Decimal('12.3'), Decimal('12.3')],
            ('extract_orders',): [45.6, 45.6],
            ('transform_users',): [Decimal('8.1'), Decimal('8.1')],
            ('transform_orders',): [22.0, 22.0],
            ('load_warehouse',): [Decimal('100.0'), Decimal('100.0')],
        }

        node_queue = []

        def queue(nodes):
            for node in nodes:
                node_cost.compute_cost(node, durations)
                node_queue.append(node)
            node_queue.sort(
                key=lambda n: n.cost if n.cost is not None else 0.0,
                reverse=True
            )

        queue(list(pipeline.nodes.values()))

        # load_warehouse (100) > transform_orders (122) > extract_orders (167.6)
        # Actually let's just verify the properties:
        assert len(node_queue) == 5
        costs = [n.cost for n in node_queue]
        # Must be descending
        assert costs == sorted(costs, reverse=True)
        # All must be floats
        for c in costs:
            assert isinstance(c, float)

        # Run it a second time to verify determinism
        for node in pipeline.nodes.values():
            node.cost = None
        node_queue.clear()
        queue(list(pipeline.nodes.values()))
        costs2 = [n.cost for n in node_queue]
        assert costs == costs2, "Sort is not deterministic across runs"

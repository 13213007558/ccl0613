"""
Unit tests for `mara_pipelines.logging.node_cost`.

These tests are deliberately database free: `compute_cost` and `format_duration`
take the historical duration/run-time information as a plain dict argument, so we
can exercise the tricky inputs (missing history, SQL NULL and ``Decimal`` values
coming from a ``NUMERIC`` column) without a `mara` database.
"""
from decimal import Decimal

import pytest

from mara_pipelines.pipelines import Pipeline, Task
from mara_pipelines.logging import node_cost


def _linear_pipeline():
    """Builds the chain a -> b -> c and returns (pipeline, a, b, c)."""
    pipeline = Pipeline(id='p', description='cost test pipeline')
    pipeline.add(Task(id='a', description=''))
    pipeline.add(Task(id='b', description=''), upstreams=['a'])
    pipeline.add(Task(id='c', description=''), upstreams=['b'])
    return pipeline, pipeline.nodes['a'], pipeline.nodes['b'], pipeline.nodes['c']


# --------------------------------------------------------------------------- #
# compute_cost: numeric type stability
# --------------------------------------------------------------------------- #

def test_compute_cost_missing_history_is_zero_float():
    """No history at all -> every cost is 0.0 and a real float (not int)."""
    _, a, b, c = _linear_pipeline()

    cost = node_cost.compute_cost(a, {})

    assert cost == pytest.approx(0.0)
    for node in (a, b, c):
        assert node.cost == pytest.approx(0.0)
        assert isinstance(node.cost, float)


def test_compute_cost_null_run_time_is_zero_float():
    """A NULL (None) run time is treated as a cost of 0."""
    _, a, b, c = _linear_pipeline()
    durations = {('a',): [None, None], ('b',): [None, None], ('c',): [None, None]}

    node_cost.compute_cost(a, durations)

    for node in (a, b, c):
        assert node.cost == pytest.approx(0.0)
        assert isinstance(node.cost, float)


def test_compute_cost_with_decimal_values_returns_float():
    """Decimal run times (as returned for NUMERIC columns) yield float costs."""
    _, a, b, c = _linear_pipeline()
    durations = {
        ('a',): [Decimal('1.0'), Decimal('1.0')],
        ('b',): [Decimal('2.0'), Decimal('2.0')],
        ('c',): [Decimal('3.0'), Decimal('3.0')],
    }

    node_cost.compute_cost(a, durations)

    # cost = cumulative run time along the path: c=3, b=3+2=5, a=5+1=6
    assert a.cost == pytest.approx(6.0)
    assert b.cost == pytest.approx(5.0)
    assert c.cost == pytest.approx(3.0)
    for node in (a, b, c):
        assert isinstance(node.cost, float)
        assert not isinstance(node.cost, Decimal)


def test_compute_cost_mixed_missing_and_decimal():
    """Mixing present Decimal history with missing entries stays consistent."""
    _, a, b, c = _linear_pipeline()
    # b has no history, a and c do (one float, one Decimal)
    durations = {('a',): [1.0, 1.0], ('c',): [Decimal('3.0'), Decimal('3.0')]}

    node_cost.compute_cost(a, durations)

    # c=3, b=3+0=3, a=3+1=4
    assert c.cost == pytest.approx(3.0)
    assert b.cost == pytest.approx(3.0)
    assert a.cost == pytest.approx(4.0)
    for node in (a, b, c):
        assert isinstance(node.cost, float)


# --------------------------------------------------------------------------- #
# compute_cost: graph semantics did not regress
# --------------------------------------------------------------------------- #

def test_compute_cost_chain_is_cumulative():
    """Cost of a node is the cumulative run time of itself and its downstreams."""
    _, a, b, c = _linear_pipeline()
    durations = {('a',): [1.0, 1.5], ('b',): [2.0, 2.5], ('c',): [3.0, 4.0]}

    assert node_cost.compute_cost(a, durations) == pytest.approx(1.5 + 2.5 + 4.0)
    assert b.cost == pytest.approx(2.5 + 4.0)
    assert c.cost == pytest.approx(4.0)


def test_compute_cost_diamond_takes_the_most_expensive_path():
    """For a diamond a->b->d, a->c->d the cost follows the most expensive path."""
    pipeline = Pipeline(id='p', description='')
    pipeline.add(Task(id='a', description=''))
    pipeline.add(Task(id='b', description=''), upstreams=['a'])
    pipeline.add(Task(id='c', description=''), upstreams=['a'])
    pipeline.add(Task(id='d', description=''), upstreams=['b', 'c'])
    a = pipeline.nodes['a']

    durations = {
        ('a',): [0, 1.0],
        ('b',): [0, 2.0],   # cheaper branch
        ('c',): [0, 5.0],   # more expensive branch
        ('d',): [0, 1.0],
    }

    # a -> max(b, c) -> d == 1 + max(2, 5) + 1 == 7
    assert node_cost.compute_cost(a, durations) == pytest.approx(7.0)


def test_compute_cost_is_cached_and_idempotent():
    """Computing twice returns the same value and does not double-count run time."""
    _, a, b, c = _linear_pipeline()
    durations = {('a',): [1.0, 1.0], ('b',): [1.0, 1.0], ('c',): [1.0, 1.0]}

    first = node_cost.compute_cost(a, durations)
    second = node_cost.compute_cost(a, durations)

    assert first == second == pytest.approx(3.0)


# --------------------------------------------------------------------------- #
# execution queue: priority ordering is stable
# --------------------------------------------------------------------------- #

def test_execution_queue_sorts_by_cost_with_mixed_values():
    """
    Replicates the cost-based ordering done in `execution.run_pipeline`'s queue
    for a set of independent nodes whose history mixes Decimal, plain float,
    missing entries and SQL NULL. The queue must come out highest-cost-first,
    with all costs normalized to float and no comparison errors.
    """
    pipeline = Pipeline(id='p', description='')
    pipeline.add(Task(id='a', description=''))   # missing from history -> 0.0
    pipeline.add(Task(id='b', description=''))   # Decimal -> 10.0
    pipeline.add(Task(id='c', description=''))   # plain float -> 3.0
    pipeline.add(Task(id='d', description=''))   # NULL -> 0.0

    durations = {
        ('b',): [Decimal('10.0'), Decimal('10.0')],
        ('c',): [3.0, 3.0],
        ('d',): [None, None],
    }

    # mirror execution.py: compute cost for every node, then sort the queue
    node_queue = []
    for node in pipeline.nodes.values():
        node_cost.compute_cost(node, durations)
        node_queue.append(node)
    node_queue.sort(key=lambda node: node.cost or 0.0, reverse=True)

    assert [node.id for node in node_queue] == ['b', 'c', 'a', 'd']
    assert node_queue[0].cost == pytest.approx(10.0)
    for node in node_queue:
        assert isinstance(node.cost, float)


# --------------------------------------------------------------------------- #
# format_duration: robust to None, '' and Decimal
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('value', [None, ''])
def test_format_duration_empty_for_missing(value):
    assert node_cost.format_duration(value) == ''


@pytest.mark.parametrize('value,expected', [
    (0.12, '0.1s'),   # seconds are rounded to one decimal
    (5.6, '5.6s'),
    (70.2, '1:10m'),
    (4000, '1:06h'),
])
def test_format_duration_float(value, expected):
    assert node_cost.format_duration(value) == expected


@pytest.mark.parametrize('value,expected', [
    (Decimal('0.12'), '0.1s'),
    (Decimal('70.2'), '1:10m'),
    (Decimal('4000'), '1:06h'),
])
def test_format_duration_decimal_matches_float(value, expected):
    """Decimal input formats identically to the equivalent float."""
    assert node_cost.format_duration(value) == expected
    assert node_cost.format_duration(value) == node_cost.format_duration(float(value))

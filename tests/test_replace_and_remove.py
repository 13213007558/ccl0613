"""
Tests for Pipeline.remove(), Pipeline.replace(), ParallelTask expansion,
and add() auto-wiring preservation.

These tests verify the fix for the bug where replace() called add() whose
auto-wiring created spurious edges to/from initial_node/final_node and
add_dependency()'s auto-cleanup destroyed legitimate upstream edges.
"""

import pytest
from mara_pipelines.pipelines import Pipeline, Task, ParallelTask
from mara_pipelines.commands.python import RunFunction


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _noop():
    """A no-op function for RunFunction commands."""
    return True


def _make_task(task_id: str) -> Task:
    return Task(id=task_id, description=f'Task {task_id}',
                commands=[RunFunction(function=_noop)])


def _upstream_ids(node) -> set:
    return {n.id for n in node.upstreams}


def _downstream_ids(node) -> set:
    return {n.id for n in node.downstreams}


class SimpleParallelTask(ParallelTask):
    """A concrete ParallelTask that adds a configurable set of sub-tasks."""

    def __init__(self, id: str, sub_task_ids: list, **kwargs):
        super().__init__(id=id, description=f'Parallel {id}', **kwargs)
        self._sub_task_ids = sub_task_ids

    def add_parallel_tasks(self, sub_pipeline: Pipeline) -> None:
        for tid in self._sub_task_ids:
            sub_pipeline.add(_make_task(tid))


# ===========================================================================
# TestPipelineRemove
# ===========================================================================

class TestPipelineRemove:

    def test_remove_middle_node_creates_bridge(self):
        """Removing B from A → B → C should create A → C."""
        p = Pipeline(id='p', description='test')
        a, b, c = _make_task('a'), _make_task('b'), _make_task('c')
        p.add(a)
        p.add(b)
        p.add(c)
        p.add_dependency('a', 'b')
        p.add_dependency('b', 'c')

        p.remove(b)

        assert 'b' not in p.nodes
        assert 'c' in _downstream_ids(a)
        assert 'a' in _upstream_ids(c)

    def test_remove_bridges_cartesian_product(self):
        """Removing a node with multiple upstreams and downstreams bridges all pairs."""
        p = Pipeline(id='p', description='test')
        a, b, mid, c, d = [_make_task(x) for x in ('a', 'b', 'mid', 'c', 'd')]
        for node in (a, b, mid, c, d):
            p.add(node)
        p.add_dependency('a', 'mid')
        p.add_dependency('b', 'mid')
        p.add_dependency('mid', 'c')
        p.add_dependency('mid', 'd')

        p.remove(mid)

        assert _downstream_ids(a) == {'c', 'd'}
        assert _downstream_ids(b) == {'c', 'd'}
        assert _upstream_ids(c) == {'a', 'b'}
        assert _upstream_ids(d) == {'a', 'b'}

    def test_remove_clears_initial_and_final(self):
        """Removing initial_node/final_node clears the references."""
        p = Pipeline(id='p', description='test')
        init = _make_task('init')
        fin = _make_task('fin')
        p.add_initial(init)
        p.add_final(fin)

        p.remove(init)
        assert p.initial_node is None

        p.remove(fin)
        assert p.final_node is None

    def test_remove_preserves_unrelated_edges(self):
        """Removing one node must not affect edges between other nodes."""
        p = Pipeline(id='p', description='test')
        a, b, c, d = [_make_task(x) for x in ('a', 'b', 'c', 'd')]
        for node in (a, b, c, d):
            p.add(node)
        p.add_dependency('a', 'b')
        p.add_dependency('c', 'd')

        p.remove(b)

        assert 'd' in _downstream_ids(c)
        assert 'c' in _upstream_ids(d)


# ===========================================================================
# TestPipelineReplace
# ===========================================================================

class TestPipelineReplace:

    def test_replace_intermediate_node_preserves_deps(self):
        """
        **Core bug reproduction.**
        Pipeline: A → B → C, replace B with B'.
        Expected: A → B' → C, no spurious edges.
        """
        p = Pipeline(id='p', description='test')
        a, b, c = _make_task('a'), _make_task('b'), _make_task('c')
        p.add(a)
        p.add(b)
        p.add(c)
        p.add_dependency('a', 'b')
        p.add_dependency('b', 'c')

        b_new = _make_task('b_new')
        result = p.replace(b, b_new)

        assert result is b_new
        assert 'b' not in p.nodes
        assert 'b_new' in p.nodes
        # Upstream check
        assert _upstream_ids(b_new) == {'a'}
        assert 'b_new' in _downstream_ids(a)
        # Downstream check
        assert _downstream_ids(b_new) == {'c'}
        assert 'b_new' in _upstream_ids(c)
        # Old node fully detached
        assert b.upstreams == set()
        assert b.downstreams == set()

    def test_replace_with_final_node_no_spurious_edge(self):
        """
        Pipeline: A → B → C (final), replace B with B'.
        B was NOT connected to C as final_node — B's downstream was just C.
        After replace, B' should have C as downstream (correct) but NO extra
        spurious edge to final_node beyond what B had.
        """
        p = Pipeline(id='p', description='test')
        a, b, c = _make_task('a'), _make_task('b'), _make_task('c')
        p.add(a)
        p.add(b)
        p.add_final(c)
        p.add_dependency('a', 'b')
        p.add_dependency('b', 'c')

        b_new = _make_task('b_new')
        p.replace(b, b_new)

        # B' should have exactly {c} as downstreams — no spurious extra edge
        assert _downstream_ids(b_new) == {'c'}
        # A should NOT have gained or lost edges
        assert _downstream_ids(a) == {'b_new'}
        # Critical: A must still be upstream of B'
        assert _upstream_ids(b_new) == {'a'}

    def test_replace_with_initial_node_no_spurious_edge(self):
        """
        Pipeline: A (initial) → B → C, replace B with B'.
        B' should have A as upstream, C as downstream, no extra edges.
        """
        p = Pipeline(id='p', description='test')
        a, b, c = _make_task('a'), _make_task('b'), _make_task('c')
        p.add_initial(a)
        p.add(b)
        p.add(c)
        p.add_dependency('a', 'b')
        p.add_dependency('b', 'c')

        b_new = _make_task('b_new')
        p.replace(b, b_new)

        assert _upstream_ids(b_new) == {'a'}
        assert _downstream_ids(b_new) == {'c'}
        # A should only have b_new as downstream
        assert _downstream_ids(a) == {'b_new'}

    def test_replace_with_both_initial_and_final(self):
        """
        Pipeline: A (initial) → B → C (final), replace B with B'.
        This is the exact scenario from the bug report.
        """
        p = Pipeline(id='p', description='test')
        a, b, c = _make_task('a'), _make_task('b'), _make_task('c')
        p.add_initial(a)
        p.add(b)
        p.add_final(c)
        p.add_dependency('a', 'b')
        p.add_dependency('b', 'c')

        b_new = _make_task('b_new')
        p.replace(b, b_new)

        # Critical assertions — these would FAIL with the old implementation
        assert _upstream_ids(b_new) == {'a'}, \
            f"Expected upstream {{'a'}}, got {_upstream_ids(b_new)}"
        assert _downstream_ids(b_new) == {'c'}, \
            f"Expected downstream {{'c'}}, got {_downstream_ids(b_new)}"
        assert _downstream_ids(a) == {'b_new'}
        assert _upstream_ids(c) == {'b_new'}

    def test_replace_multiple_upstreams_and_downstreams(self):
        """
        Pipeline: A ─┬→ B →─┬→ D   (B has 2 upstreams and 2 downstreams)
                C ─┘     └→ E
        Replace B with B'.
        """
        p = Pipeline(id='p', description='test')
        nodes = {x: _make_task(x) for x in ('a', 'b', 'c', 'd', 'e')}
        for n in nodes.values():
            p.add(n)
        p.add_dependency('a', 'b')
        p.add_dependency('c', 'b')
        p.add_dependency('b', 'd')
        p.add_dependency('b', 'e')

        b_new = _make_task('b_new')
        p.replace(nodes['b'], b_new)

        assert _upstream_ids(b_new) == {'a', 'c'}
        assert _downstream_ids(b_new) == {'d', 'e'}
        assert _downstream_ids(nodes['a']) == {'b_new'}
        assert _downstream_ids(nodes['c']) == {'b_new'}
        assert _upstream_ids(nodes['d']) == {'b_new'}
        assert _upstream_ids(nodes['e']) == {'b_new'}

    def test_replace_node_with_no_deps(self):
        """Replace a node that has no upstreams or downstreams."""
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        p.add(a)

        a_new = _make_task('a_new')
        p.replace(a, a_new)

        assert 'a' not in p.nodes
        assert 'a_new' in p.nodes
        assert a_new.upstreams == set()
        assert a_new.downstreams == set()

    def test_replace_returns_new_node(self):
        """replace() should return the new node."""
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        p.add(a)

        a_new = _make_task('a_new')
        result = p.replace(a, a_new)
        assert result is a_new

    def test_replace_duplicate_id_raises(self):
        """Replacing with a node whose id already exists should raise."""
        p = Pipeline(id='p', description='test')
        a, b = _make_task('a'), _make_task('b')
        p.add(a)
        p.add(b)

        b_dup = _make_task('b')  # same id as existing node
        with pytest.raises(ValueError, match='already exists'):
            p.replace(a, b_dup)

    def test_replace_initial_node(self):
        """Replace the initial_node itself."""
        p = Pipeline(id='p', description='test')
        a, b = _make_task('a'), _make_task('b')
        p.add_initial(a)
        p.add(b)
        p.add_dependency('a', 'b')

        a_new = _make_task('a_new')
        p.replace(a, a_new)

        assert p.initial_node is None  # cleared, since old initial was replaced
        assert _upstream_ids(b) == {'a_new'}
        assert _downstream_ids(a_new) == {'b'}

    def test_replace_final_node(self):
        """Replace the final_node itself."""
        p = Pipeline(id='p', description='test')
        a, b = _make_task('a'), _make_task('b')
        p.add(a)
        p.add_final(b)
        p.add_dependency('a', 'b')

        b_new = _make_task('b_new')
        p.replace(b, b_new)

        assert p.final_node is None  # cleared
        assert _downstream_ids(a) == {'b_new'}
        assert _upstream_ids(b_new) == {'a'}


# ===========================================================================
# TestParallelTaskExpansion
# ===========================================================================

class TestParallelTaskExpansion:

    def test_parallel_task_expansion_preserves_dag(self):
        """
        **End-to-end bug reproduction.**
        Simulate what the executor does:
          Pipeline: A (initial) → ParallelTask → B → C (final)
          1. Launch sub-pipeline from ParallelTask
          2. Replace ParallelTask with sub-pipeline
          3. Verify the resulting DAG is correct.
        """
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        pt = SimpleParallelTask(id='pt', sub_task_ids=['sub1', 'sub2'])
        b = _make_task('b')
        c = _make_task('c')

        p.add_initial(a)
        p.add(pt)
        p.add(b)
        p.add_final(c)
        p.add_dependency('a', 'pt')
        p.add_dependency('pt', 'b')
        p.add_dependency('b', 'c')

        # Simulate executor expansion (execution.py lines 245-247)
        sub_pipeline = pt.launch()
        p.replace(pt, sub_pipeline)

        # --- Verify macro-level DAG ---
        # sub_pipeline reuses the ParallelTask's id (by design from launch())
        assert p.nodes[sub_pipeline.id] is sub_pipeline
        assert p.nodes[sub_pipeline.id] is not pt

        # sub_pipeline should have A as upstream and B as downstream
        assert _upstream_ids(sub_pipeline) == {'a'}
        assert _downstream_ids(sub_pipeline) == {'b'}
        # A → sub_pipeline
        assert sub_pipeline.id in _downstream_ids(a)
        # sub_pipeline → B
        assert sub_pipeline.id in _upstream_ids(b)
        # B → C still intact
        assert 'c' in _downstream_ids(b)
        assert 'b' in _upstream_ids(c)

        # Critical: NO spurious edge sub_pipeline → C
        assert 'c' not in _downstream_ids(sub_pipeline)
        # Critical: A is NOT disconnected
        assert len(a.upstreams) == 0  # A is initial, no upstreams
        assert len(a.downstreams) == 1  # only sub_pipeline

    def test_parallel_task_expansion_with_before_after(self):
        """
        ParallelTask with commands_before and commands_after.
        Sub-pipeline should have initial (before) and final (after) nodes.
        """
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        pt = SimpleParallelTask(
            id='pt', sub_task_ids=['sub1', 'sub2'],
            commands_before=[RunFunction(function=_noop)],
            commands_after=[RunFunction(function=_noop)])
        b = _make_task('b')

        p.add(a)
        p.add(pt)
        p.add(b)
        p.add_dependency('a', 'pt')
        p.add_dependency('pt', 'b')

        sub_pipeline = pt.launch()
        p.replace(pt, sub_pipeline)

        # Macro-level: A → sub_pipeline → B
        assert _upstream_ids(sub_pipeline) == {'a'}
        assert _downstream_ids(sub_pipeline) == {'b'}

        # Sub-pipeline internal structure
        assert sub_pipeline.initial_node is not None
        assert sub_pipeline.initial_node.id == 'before'
        assert sub_pipeline.final_node is not None
        assert sub_pipeline.final_node.id == 'after'
        # Internal tasks exist
        assert 'sub1' in sub_pipeline.nodes
        assert 'sub2' in sub_pipeline.nodes

    def test_parallel_task_as_first_node(self):
        """ParallelTask with no upstreams (first node in pipeline)."""
        p = Pipeline(id='p', description='test')
        pt = SimpleParallelTask(id='pt', sub_task_ids=['sub1'])
        b = _make_task('b')

        p.add(pt)
        p.add(b)
        p.add_dependency('pt', 'b')

        sub_pipeline = pt.launch()
        p.replace(pt, sub_pipeline)

        assert sub_pipeline.upstreams == set()
        assert _downstream_ids(sub_pipeline) == {'b'}

    def test_parallel_task_as_last_node(self):
        """ParallelTask with no downstreams (last node in pipeline)."""
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        pt = SimpleParallelTask(id='pt', sub_task_ids=['sub1'])

        p.add(a)
        p.add(pt)
        p.add_dependency('a', 'pt')

        sub_pipeline = pt.launch()
        p.replace(pt, sub_pipeline)

        assert _upstream_ids(sub_pipeline) == {'a'}
        assert sub_pipeline.downstreams == set()

    def test_parallel_task_diamond_dependency(self):
        """
        Diamond: A → ParallelTask, A → C, ParallelTask → D, C → D
        After expansion: A → sub_pipeline, A → C, sub_pipeline → D, C → D
        """
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        pt = SimpleParallelTask(id='pt', sub_task_ids=['sub1'])
        c = _make_task('c')
        d = _make_task('d')

        p.add(a)
        p.add(pt)
        p.add(c)
        p.add(d)
        p.add_dependency('a', 'pt')
        p.add_dependency('a', 'c')
        p.add_dependency('pt', 'd')
        p.add_dependency('c', 'd')

        sub_pipeline = pt.launch()
        p.replace(pt, sub_pipeline)

        assert _downstream_ids(a) == {sub_pipeline.id, 'c'}
        assert _upstream_ids(sub_pipeline) == {'a'}
        assert _downstream_ids(sub_pipeline) == {'d'}
        assert _upstream_ids(c) == {'a'}
        assert _downstream_ids(c) == {'d'}
        assert _upstream_ids(d) == {sub_pipeline.id, 'c'}


# ===========================================================================
# TestAddAutoWiringPreserved (regression tests)
# ===========================================================================

class TestAddAutoWiringPreserved:
    """Ensure that add(), add_dependency(), remove() still work correctly
    for normal pipeline construction — the fix must not break existing behavior."""

    def test_add_auto_wires_to_final_node(self):
        """add() should auto-wire new node to final_node."""
        p = Pipeline(id='p', description='test')
        fin = _make_task('fin')
        p.add_final(fin)

        a = _make_task('a')
        p.add(a)

        assert fin.id in _downstream_ids(a)

    def test_add_auto_wires_from_initial_node(self):
        """add() should auto-wire initial_node to new node with no upstreams."""
        p = Pipeline(id='p', description='test')
        init = _make_task('init')
        p.add_initial(init)

        a = _make_task('a')
        p.add(a)

        assert init.id in _upstream_ids(a)

    def test_add_dependency_cleanup_removes_stale_final_edge(self):
        """add_dependency(A, B) should remove A → final_node if B != final_node."""
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        b = _make_task('b')
        fin = _make_task('fin')

        p.add(a)
        p.add(b)
        p.add_final(fin)
        # At this point: A → fin, B → fin (auto-wired)

        p.add_dependency('a', 'b')
        # Now A → B should exist, and A → fin should be removed
        assert 'b' in _downstream_ids(a)
        assert fin.id not in _downstream_ids(a)

    def test_add_dependency_cleanup_removes_stale_initial_edge(self):
        """add_dependency(A, B) should remove initial_node → B if A != initial_node."""
        p = Pipeline(id='p', description='test')
        init = _make_task('init')
        a = _make_task('a')
        b = _make_task('b')

        p.add_initial(init)
        p.add(a)
        p.add(b)
        # At this point: init → A, init → B (auto-wired)

        p.add_dependency('a', 'b')
        # Now A → B should exist, and init → B should be removed
        assert 'b' in _downstream_ids(a)
        assert init.id not in _upstream_ids(b)

    def test_remove_then_add_works_normally(self):
        """After removing a node, adding a new one should trigger normal auto-wiring."""
        p = Pipeline(id='p', description='test')
        a = _make_task('a')
        b = _make_task('b')
        fin = _make_task('fin')

        p.add(a)
        p.add(b)
        p.add_final(fin)
        p.add_dependency('a', 'b')
        p.add_dependency('b', 'fin')

        p.remove(b)

        # A should now be bridged to fin
        assert fin.id in _downstream_ids(a)

        # Adding a new node should auto-wire to fin
        c = _make_task('c')
        p.add(c)
        assert fin.id in _downstream_ids(c)

    def test_normal_pipeline_construction_unchanged(self):
        """Build a typical pipeline with initial, final, and dependencies.
        Verify the DAG is exactly as expected."""
        p = Pipeline(id='p', description='test')

        init = _make_task('init')
        a = _make_task('a')
        b = _make_task('b')
        fin = _make_task('fin')

        p.add_initial(init)
        p.add(a)
        p.add(b)
        p.add_final(fin)
        p.add_dependency('init', 'a')
        p.add_dependency('a', 'b')
        p.add_dependency('b', 'fin')

        assert _downstream_ids(init) == {'a'}
        assert _upstream_ids(a) == {'init'}
        assert _downstream_ids(a) == {'b'}
        assert _upstream_ids(b) == {'a'}
        assert _downstream_ids(b) == {'fin'}
        assert _upstream_ids(fin) == {'b'}

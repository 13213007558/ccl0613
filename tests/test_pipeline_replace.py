"""
Tests for `Pipeline.replace` / `Pipeline.remove` dependency handling.

These reproduce the bug where replacing a node (e.g. a `ParallelTask` swapped for its sub
pipeline at runtime) created spurious shortcut edges between the replaced node's upstreams and
downstreams, so the resulting DAG no longer matched the original one. The problem only surfaced
when the replaced node had *both* upstreams and downstreams.
"""

from mara_pipelines.pipelines import Pipeline, Task, ParallelTask


def _task(id: str) -> Task:
    return Task(id=id, description=f'task {id}')


def _assert_edges_symmetric(pipeline: Pipeline) -> None:
    """Every upstream/downstream relation must be reflected on both nodes."""
    for node in pipeline.nodes.values():
        for upstream in node.upstreams:
            assert node in upstream.downstreams, f'{node!r} lists {upstream!r} as upstream but not vice versa'
        for downstream in node.downstreams:
            assert node in downstream.upstreams, f'{node!r} lists {downstream!r} as downstream but not vice versa'


def test_replace_node_with_upstream_and_downstream():
    """a -> m -> b, replacing m must yield a -> n -> b without an a -> b shortcut."""
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('a'))
    pipeline.add(_task('m'), upstreams=['a'])
    pipeline.add(_task('b'), upstreams=['m'])

    a, m, b = pipeline.nodes['a'], pipeline.nodes['m'], pipeline.nodes['b']
    n = _task('n')
    pipeline.replace(m, n)

    assert 'm' not in pipeline.nodes
    assert pipeline.nodes['n'] is n

    # new node sits exactly where the old one was
    assert n.upstreams == {a}
    assert n.downstreams == {b}
    assert a.downstreams == {n}
    assert b.upstreams == {n}

    # the original DAG had no direct a -> b edge, so none must exist now
    assert b not in a.downstreams
    assert a not in b.upstreams

    _assert_edges_symmetric(pipeline)


def test_replace_node_with_multiple_upstreams_and_downstreams():
    """{a1, a2} -> m -> {b1, b2}: no cross shortcut edges may be created."""
    pipeline = Pipeline(id='p', description='')
    for id in ['a1', 'a2']:
        pipeline.add(_task(id))
    pipeline.add(_task('m'), upstreams=['a1', 'a2'])
    for id in ['b1', 'b2']:
        pipeline.add(_task(id), upstreams=['m'])

    a1, a2 = pipeline.nodes['a1'], pipeline.nodes['a2']
    b1, b2 = pipeline.nodes['b1'], pipeline.nodes['b2']
    n = _task('n')
    pipeline.replace(pipeline.nodes['m'], n)

    assert n.upstreams == {a1, a2}
    assert n.downstreams == {b1, b2}

    for upstream in (a1, a2):
        assert upstream.downstreams == {n}
        # no upstream may be wired directly to any downstream
        assert not (upstream.downstreams & {b1, b2})
    for downstream in (b1, b2):
        assert downstream.upstreams == {n}
        assert not (downstream.upstreams & {a1, a2})

    _assert_edges_symmetric(pipeline)


def test_replace_node_with_only_upstreams():
    """Replacing a terminal node (only upstreams) keeps working."""
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('a'))
    pipeline.add(_task('m'), upstreams=['a'])

    a = pipeline.nodes['a']
    n = _task('n')
    pipeline.replace(pipeline.nodes['m'], n)

    assert n.upstreams == {a}
    assert n.downstreams == set()
    assert a.downstreams == {n}
    _assert_edges_symmetric(pipeline)


def test_replace_node_with_only_downstreams():
    """Replacing a source node (only downstreams) keeps working."""
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('m'))
    pipeline.add(_task('b'), upstreams=['m'])

    b = pipeline.nodes['b']
    n = _task('n')
    pipeline.replace(pipeline.nodes['m'], n)

    assert n.upstreams == set()
    assert n.downstreams == {b}
    assert b.upstreams == {n}
    _assert_edges_symmetric(pipeline)


def test_replace_isolated_node():
    """Replacing a node without any dependencies keeps working."""
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('m'))

    n = _task('n')
    pipeline.replace(pipeline.nodes['m'], n)

    assert pipeline.nodes['n'] is n
    assert n.upstreams == set()
    assert n.downstreams == set()
    _assert_edges_symmetric(pipeline)


def test_replace_middle_node_with_initial_and_final_nodes():
    """
    init -> m1 -> m2 -> fin (built via add_initial/add_final).

    Replacing the middle node m1 must keep init -> n -> m2 -> fin intact, must not create an
    init -> m2 shortcut, and must not short-circuit n directly to the final node.
    """
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('m1'))
    pipeline.add(_task('m2'), upstreams=['m1'])
    pipeline.add_initial(_task('init'))
    pipeline.add_final(_task('fin'))

    init, m2, fin = pipeline.nodes['init'], pipeline.nodes['m2'], pipeline.nodes['fin']
    n = _task('n')
    pipeline.replace(pipeline.nodes['m1'], n)

    assert n.upstreams == {init}
    assert n.downstreams == {m2}
    assert init.downstreams == {n}
    assert m2.upstreams == {n}
    assert m2.downstreams == {fin}
    assert fin.upstreams == {m2}

    # no shortcuts past the replacement node
    assert m2 not in init.downstreams
    assert fin not in n.downstreams
    _assert_edges_symmetric(pipeline)


class _DemoParallelTask(ParallelTask):
    """A minimal ParallelTask whose `launch()` produces a real, non-empty sub pipeline."""

    def add_parallel_tasks(self, sub_pipeline: Pipeline) -> None:
        for id in ['part_1', 'part_2']:
            sub_pipeline.add(Task(id=id, description=f'part {id}'))

    def html_doc_items(self):
        return []


def test_parallel_task_replaced_by_sub_pipeline_keeps_dag():
    """
    Reproduces the executor flow: a ParallelTask with both an upstream and a downstream is
    replaced by its launched sub pipeline. The parent DAG must become a -> sub -> b with no
    a -> b shortcut.
    """
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('a'))
    pipeline.add(_DemoParallelTask(id='pt', description='runs things in parallel'), upstreams=['a'])
    pipeline.add(_task('b'), upstreams=['pt'])

    a, b = pipeline.nodes['a'], pipeline.nodes['b']
    parallel_task = pipeline.nodes['pt']

    # mirror mara_pipelines.execution.run_pipeline
    sub_pipeline = parallel_task.launch()
    parallel_task.parent.replace(parallel_task, sub_pipeline)

    # the sub pipeline reuses the ParallelTask's id
    assert pipeline.nodes['pt'] is sub_pipeline
    assert isinstance(pipeline.nodes['pt'], Pipeline)

    assert sub_pipeline.upstreams == {a}
    assert sub_pipeline.downstreams == {b}
    assert a.downstreams == {sub_pipeline}
    assert b.upstreams == {sub_pipeline}

    # the bug: a was wired straight to b, bypassing the sub pipeline
    assert b not in a.downstreams
    assert a not in b.upstreams

    _assert_edges_symmetric(pipeline)


def test_remove_still_bridges_upstreams_to_downstreams():
    """
    `remove` (used for partial runs in the executor) must keep bridging upstreams to downstreams
    so the transitive ordering is preserved. This guards against the replace fix changing it.
    """
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('a'))
    pipeline.add(_task('m'), upstreams=['a'])
    pipeline.add(_task('b'), upstreams=['m'])

    a, b = pipeline.nodes['a'], pipeline.nodes['b']
    pipeline.remove(pipeline.nodes['m'])

    assert 'm' not in pipeline.nodes
    # a and b are now directly connected to preserve ordering
    assert b in a.downstreams
    assert a in b.upstreams
    _assert_edges_symmetric(pipeline)


def test_remove_without_bridge_drops_dependencies():
    """`remove(bridge_dependencies=False)` must not connect upstreams to downstreams."""
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('a'))
    pipeline.add(_task('m'), upstreams=['a'])
    pipeline.add(_task('b'), upstreams=['m'])

    a, b = pipeline.nodes['a'], pipeline.nodes['b']
    pipeline.remove(pipeline.nodes['m'], bridge_dependencies=False)

    assert 'm' not in pipeline.nodes
    assert a.downstreams == set()
    assert b.upstreams == set()
    _assert_edges_symmetric(pipeline)


def test_plain_pipeline_dependencies_unchanged():
    """A normally built pipeline (no replace/remove) keeps a consistent, expected DAG."""
    pipeline = Pipeline(id='p', description='')
    pipeline.add(_task('a'))
    pipeline.add(_task('b'), upstreams=['a'])
    pipeline.add(_task('c'), upstreams=['a'])
    pipeline.add(_task('d'), upstreams=['b', 'c'])

    a, b, c, d = (pipeline.nodes[id] for id in ['a', 'b', 'c', 'd'])
    assert a.downstreams == {b, c}
    assert d.upstreams == {b, c}
    assert b.upstreams == {a} and c.upstreams == {a}
    _assert_edges_symmetric(pipeline)

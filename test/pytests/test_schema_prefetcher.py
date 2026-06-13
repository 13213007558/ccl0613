# type: ignore

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

from mycli import schema_prefetcher as schema_prefetcher_module
from mycli.schema_prefetcher import SchemaPrefetcher, parse_prefetch_config
from mycli.sqlcompleter import SQLCompleter


def test_parse_prefetch_config_never() -> None:
    assert parse_prefetch_config('never', []) == []
    assert parse_prefetch_config('NEVER', ['ignored', 'values']) == []
    assert parse_prefetch_config('  never  ', []) == []


def test_parse_prefetch_config_always() -> None:
    assert parse_prefetch_config('always', []) is None
    assert parse_prefetch_config('ALWAYS', []) is None
    assert parse_prefetch_config('  always  ', ['ignored']) is None


def test_parse_prefetch_config_listed() -> None:
    assert parse_prefetch_config('listed', ['foo', 'bar', 'baz']) == ['foo', 'bar', 'baz']
    assert parse_prefetch_config('LISTED', ['solo']) == ['solo']
    assert parse_prefetch_config('listed', []) == []


def test_parse_prefetch_config_unknown_mode_falls_back_to_always() -> None:
    assert parse_prefetch_config('unknown', ['ignored']) is None


def make_mycli(
    prefetch_mode: str = 'listed',
    prefetch_list: list[str] | None = None,
    dbname: str = 'current',
    databases=None,
):
    if prefetch_list is None:
        prefetch_list = []
    if databases is None:
        databases = ['current', 'other1', 'other2']
    completer = SQLCompleter(smart_completion=True)
    completer.set_dbname(dbname)
    sqlexecute = SimpleNamespace(
        dbname=dbname,
        user='u',
        password='p',
        host='h',
        port=3306,
        socket=None,
        character_set='utf8mb4',
        local_infile=False,
        ssl=None,
        ssh_user=None,
        ssh_host=None,
        ssh_port=22,
        ssh_password=None,
        ssh_key_filename=None,
        databases=MagicMock(return_value=list(databases)),
    )
    return SimpleNamespace(
        completer=completer,
        sqlexecute=sqlexecute,
        prefetch_schemas_mode=prefetch_mode,
        prefetch_schemas_list=prefetch_list,
        _completer_lock=threading.Lock(),
        prompt_session=None,
    )


def _fake_executor_factory(per_schema_tables, databases=None):
    """Build an executor stub whose schema-aware methods yield prebuilt rows."""

    def make(*_args, **_kwargs):
        executor = MagicMock()
        executor.databases.return_value = list(databases) if databases is not None else []
        executor.table_columns.side_effect = lambda schema=None: iter(per_schema_tables.get(schema, []))
        executor.foreign_keys.side_effect = lambda schema=None: iter([])
        executor.enum_values.side_effect = lambda schema=None: iter([])
        executor.functions.side_effect = lambda schema=None: iter([])
        executor.procedures.side_effect = lambda schema=None: iter([])
        executor.close = MagicMock()
        return executor

    return make


def test_start_configured_skips_current_and_prefetches_others(monkeypatch):
    mycli = make_mycli(prefetch_mode='listed', prefetch_list=['other1', 'current', 'other2'])
    tables = {
        'other1': [('users', 'id'), ('users', 'email')],
        'other2': [('orders', 'id')],
    }
    monkeypatch.setattr(schema_prefetcher_module, 'SQLExecute', _fake_executor_factory(tables))

    prefetcher = SchemaPrefetcher(mycli)
    prefetcher.start_configured()
    assert prefetcher._thread is not None
    prefetcher._thread.join(timeout=5)

    tables_meta = mycli.completer.dbmetadata['tables']
    assert 'other1' in tables_meta
    assert 'other2' in tables_meta
    # Current schema must be untouched by the prefetcher.
    assert 'current' not in tables_meta
    assert set(tables_meta['other1'].keys()) == {'users'}
    # Column list starts with '*' marker and contains escaped column names.
    assert tables_meta['other1']['users'][0] == '*'
    assert 'id' in tables_meta['other1']['users']


def test_start_configured_all_resolves_from_databases(monkeypatch):
    mycli = make_mycli(prefetch_mode='always', databases=['current', 'alpha', 'beta'])
    tables = {
        'alpha': [('t_a', 'c')],
        'beta': [('t_b', 'c')],
    }
    monkeypatch.setattr(
        schema_prefetcher_module,
        'SQLExecute',
        _fake_executor_factory(tables, databases=['current', 'alpha', 'beta']),
    )

    prefetcher = SchemaPrefetcher(mycli)
    prefetcher.start_configured()
    assert prefetcher._thread is not None
    prefetcher._thread.join(timeout=5)

    tables_meta = mycli.completer.dbmetadata['tables']
    assert 'alpha' in tables_meta
    assert 'beta' in tables_meta
    assert 'current' not in tables_meta


def test_start_configured_noop_when_disabled(monkeypatch):
    mycli = make_mycli(prefetch_mode='never')
    make_executor = MagicMock()
    monkeypatch.setattr(schema_prefetcher_module, 'SQLExecute', make_executor)

    prefetcher = SchemaPrefetcher(mycli)
    prefetcher.start_configured()

    assert prefetcher._thread is None
    make_executor.assert_not_called()


def test_prefetch_schema_now_loads_single_schema(monkeypatch):
    mycli = make_mycli(prefetch_mode='never')
    tables = {'target': [('t1', 'c1')]}
    monkeypatch.setattr(schema_prefetcher_module, 'SQLExecute', _fake_executor_factory(tables))

    prefetcher = SchemaPrefetcher(mycli)
    prefetcher.prefetch_schema_now('target')
    assert prefetcher._thread is not None
    prefetcher._thread.join(timeout=5)

    assert 'target' in mycli.completer.dbmetadata['tables']


def test_stop_interrupts_running_prefetch(monkeypatch):
    mycli = make_mycli(prefetch_mode='listed', prefetch_list=['a', 'b'])
    monkeypatch.setattr(
        schema_prefetcher_module,
        'SQLExecute',
        _fake_executor_factory({'a': [], 'b': []}),
    )

    prefetcher = SchemaPrefetcher(mycli)
    # Immediately cancel before any work runs.
    prefetcher._cancel.set()
    prefetcher._start(['a', 'b'])
    if prefetcher._thread is not None:
        prefetcher._thread.join(timeout=5)
    # stop() must be idempotent and leave the prefetcher ready to run again.
    prefetcher.stop()
    assert prefetcher._thread is None


def test_start_skips_schemas_already_in_completer(monkeypatch):
    """Previously-loaded schemas must not be re-fetched on refresh."""
    mycli = make_mycli(prefetch_mode='listed', prefetch_list=['keep', 'fresh'])
    # Simulate a schema that was already loaded (e.g., preserved via
    # copy_other_schemas_from after a completion refresh).
    mycli.completer.dbmetadata['tables']['keep'] = {'cached_table': ['*', 'c1']}

    executor_calls: list[str] = []

    def make(*_args, **_kwargs):
        executor = MagicMock()

        def _track(schema=None):
            executor_calls.append(schema)
            return iter([])

        executor.table_columns.side_effect = _track
        executor.foreign_keys.side_effect = lambda schema=None: iter([])
        executor.enum_values.side_effect = lambda schema=None: iter([])
        executor.functions.side_effect = lambda schema=None: iter([])
        executor.procedures.side_effect = lambda schema=None: iter([])
        executor.close = MagicMock()
        return executor

    monkeypatch.setattr(schema_prefetcher_module, 'SQLExecute', make)

    prefetcher = SchemaPrefetcher(mycli)
    prefetcher.start_configured()
    if prefetcher._thread is not None:
        prefetcher._thread.join(timeout=5)

    # Only 'fresh' is queried; 'keep' and 'current' are skipped.
    assert executor_calls == ['fresh']
    # Cached data for 'keep' is untouched.
    assert mycli.completer.dbmetadata['tables']['keep'] == {'cached_table': ['*', 'c1']}


def test_is_prefetching_and_clear_loaded() -> None:
    mycli = make_mycli()
    prefetcher = SchemaPrefetcher(mycli)

    assert prefetcher.is_prefetching() is False

    prefetcher._loaded.update({'alpha', 'beta'})
    prefetcher.clear_loaded()

    class FakeThread:
        def is_alive(self) -> bool:
            return True

    prefetcher._thread = FakeThread()
    assert prefetcher.is_prefetching() is True
    assert prefetcher._loaded == set()


def test_stop_joins_alive_thread_and_resets_state() -> None:
    mycli = make_mycli()
    prefetcher = SchemaPrefetcher(mycli)
    old_cancel = prefetcher._cancel

    class FakeThread:
        def __init__(self) -> None:
            self.join_timeout: float | None = None

        def is_alive(self) -> bool:
            return True

        def join(self, timeout: float) -> None:
            self.join_timeout = timeout

    fake_thread = FakeThread()
    prefetcher._thread = fake_thread

    prefetcher.stop(timeout=1.5)

    assert old_cancel.is_set()
    assert fake_thread.join_timeout == 1.5
    assert prefetcher._thread is None
    assert prefetcher._cancel is not old_cancel


def test_prefetch_schema_now_ignores_empty_schema(monkeypatch) -> None:
    mycli = make_mycli()
    prefetcher = SchemaPrefetcher(mycli)
    stop = MagicMock()
    start = MagicMock()
    monkeypatch.setattr(prefetcher, 'stop', stop)
    monkeypatch.setattr(prefetcher, '_start', start)

    prefetcher.prefetch_schema_now('')

    stop.assert_not_called()
    start.assert_not_called()


def test_run_returns_when_database_listing_fails(monkeypatch) -> None:
    mycli = make_mycli()
    prefetcher = SchemaPrefetcher(mycli)
    executor = MagicMock()
    executor.databases.side_effect = RuntimeError('boom')
    executor.close = MagicMock()
    invalidate = MagicMock()
    monkeypatch.setattr(prefetcher, '_make_executor', lambda: executor)
    monkeypatch.setattr(prefetcher, '_invalidate_app', invalidate)

    prefetcher._run(None)

    executor.databases.assert_called_once_with()
    executor.close.assert_called_once_with()
    invalidate.assert_called_once_with()


def test_run_returns_when_cancelled_before_prefetch(monkeypatch) -> None:
    mycli = make_mycli()
    prefetcher = SchemaPrefetcher(mycli)
    executor = MagicMock()
    executor.close = MagicMock()
    prefetch = MagicMock()
    invalidate = MagicMock()
    prefetcher._cancel.set()
    monkeypatch.setattr(prefetcher, '_make_executor', lambda: executor)
    monkeypatch.setattr(prefetcher, '_prefetch_one', prefetch)
    monkeypatch.setattr(prefetcher, '_invalidate_app', invalidate)

    prefetcher._run(['schema1'])

    prefetch.assert_not_called()
    assert prefetcher._loaded == set()
    executor.close.assert_called_once_with()
    invalidate.assert_called_once_with()


def test_run_logs_prefetch_error_and_continues(monkeypatch) -> None:
    mycli = make_mycli()
    prefetcher = SchemaPrefetcher(mycli)
    executor = MagicMock()
    executor.close = MagicMock()
    invalidate = MagicMock()
    calls: list[str] = []

    def fake_prefetch(_executor, schema: str) -> None:
        calls.append(schema)
        if schema == 'bad':
            raise RuntimeError('boom')

    monkeypatch.setattr(prefetcher, '_make_executor', lambda: executor)
    monkeypatch.setattr(prefetcher, '_prefetch_one', fake_prefetch)
    monkeypatch.setattr(prefetcher, '_invalidate_app', invalidate)

    prefetcher._run(['bad', 'good'])

    assert calls == ['bad', 'good']
    assert prefetcher._loaded == {'good'}
    executor.close.assert_called_once_with()
    invalidate.assert_called_once_with()


def test_prefetch_one_loads_foreign_keys_enums_functions_and_procedures(monkeypatch) -> None:
    mycli = make_mycli()
    load_schema_metadata = MagicMock()
    mycli.completer.load_schema_metadata = load_schema_metadata
    prefetcher = SchemaPrefetcher(mycli)
    invalidate = MagicMock()
    monkeypatch.setattr(prefetcher, '_invalidate_app', invalidate)

    executor = MagicMock()
    executor.table_columns.return_value = iter([('orders', 'id')])
    executor.foreign_keys.return_value = iter([('orders', 'user_id', 'users', 'id')])
    executor.enum_values.return_value = iter([('orders', 'status', ['pending', 'shipped'])])
    executor.functions.return_value = iter([(), ('calc_tax',), (None,)])
    executor.procedures.return_value = iter([None, ('rebuild_cache',), ('',)])

    prefetcher._prefetch_one(executor, 'analytics')

    load_schema_metadata.assert_called_once_with(
        schema='analytics',
        table_columns={'orders': ['*', 'id']},
        foreign_keys={
            'tables': {'orders': {'users'}, 'users': {'orders'}},
            'relations': [('orders', 'user_id', 'users', 'id')],
        },
        enum_values={'orders': {'status': ['pending', 'shipped']}},
        functions={'calc_tax': None},
        procedures={'rebuild_cache': None},
    )
    invalidate.assert_called_once_with()


def test_invalidate_app_calls_prompt_session_app() -> None:
    mycli = make_mycli()
    mycli.prompt_session = SimpleNamespace(app=SimpleNamespace(invalidate=MagicMock()))
    prefetcher = SchemaPrefetcher(mycli)

    prefetcher._invalidate_app()

    mycli.prompt_session.app.invalidate.assert_called_once_with()


def test_run_honors_captured_cancel_after_stop_swaps_event(monkeypatch) -> None:
    """A worker must keep watching the cancel event it was started with.

    ``stop()`` joins with a timeout and then swaps ``self._cancel`` for a fresh
    (unset) event, so a worker that is still mid-fetch when the join times out
    would miss the cancellation if it read ``self._cancel`` live.  It must watch
    the event captured at spawn time instead, and must not record the
    interrupted schema as loaded.
    """
    mycli = make_mycli()
    prefetcher = SchemaPrefetcher(mycli)
    executor = MagicMock()
    executor.close = MagicMock()
    monkeypatch.setattr(prefetcher, '_make_executor', lambda: executor)
    monkeypatch.setattr(prefetcher, '_invalidate_app', MagicMock())

    captured = prefetcher._cancel  # the event this worker is started with
    entered = threading.Event()
    release = threading.Event()
    processed: list[str] = []

    def fake_prefetch(_executor, schema: str) -> None:
        processed.append(schema)
        entered.set()
        # Block on the first schema so the test can interleave a stop().
        release.wait(5)

    monkeypatch.setattr(prefetcher, '_prefetch_one', fake_prefetch)

    worker = threading.Thread(target=prefetcher._run, args=(['s1', 's2'], captured))
    worker.start()
    assert entered.wait(5)  # worker is parked inside _prefetch_one('s1')

    # Simulate stop() on a timed-out join: signal *this* worker's event, then
    # swap in a fresh unset event exactly like stop() does.
    captured.set()
    prefetcher._cancel = threading.Event()  # fresh, NOT set
    release.set()
    worker.join(5)
    assert not worker.is_alive()

    # The worker stopped after the in-flight schema even though the live
    # ``self._cancel`` is unset, and never advanced to 's2'.
    assert processed == ['s1']
    # The interrupted pass left nothing in the loaded bookkeeping.
    assert prefetcher._loaded == set()


def test_stale_loaded_schema_is_refetched_and_existing_metadata_preserved(monkeypatch) -> None:
    """A schema marked loaded but missing from the completer must be re-fetched.

    Mirrors the post-refresh / post-DB-switch state: ``_loaded`` is preserved
    across refreshes, so it can name a schema whose metadata is no longer in
    the (rebuilt) completer.  That schema must not be skipped forever, while
    metadata that survived the refresh must be left untouched.
    """
    mycli = make_mycli(prefetch_mode='listed', prefetch_list=['kept', 'gone'])
    # 'kept' survived the refresh (copied via copy_other_schemas_from); 'gone'
    # lives only in the stale bookkeeping, its metadata having been dropped.
    mycli.completer.dbmetadata['tables']['kept'] = {'kept_table': ['*', 'c1']}
    tables = {'gone': [('gone_table', 'gid')]}
    monkeypatch.setattr(schema_prefetcher_module, 'SQLExecute', _fake_executor_factory(tables))

    prefetcher = SchemaPrefetcher(mycli)
    prefetcher._loaded.update({'kept', 'gone'})  # stale: 'gone' not in completer

    prefetcher.start_configured()
    if prefetcher._thread is not None:
        prefetcher._thread.join(timeout=5)

    meta = mycli.completer.dbmetadata['tables']
    # 'gone' is re-fetched despite being in _loaded, because its metadata was
    # missing from the completer.
    assert 'gone' in meta
    assert set(meta['gone'].keys()) == {'gone_table'}
    # 'kept' is preserved untouched (skipped because it is already present).
    assert meta['kept'] == {'kept_table': ['*', 'c1']}
    # Bookkeeping reconciled: stale 'gone' dropped then re-added after a real
    # fetch; 'kept' stays because it is in the completer.
    assert prefetcher._loaded == {'kept', 'gone'}

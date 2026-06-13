from supabase_auth import AsyncMemoryStorage, SyncMemoryStorage

from supabase import AClientOptions, ClientOptions


class TestClientOptions:
    async def test_replace_returns_updated_aclient_options(self) -> None:
        storage = AsyncMemoryStorage()
        await storage.set_item("key", "value")
        options = AClientOptions(
            schema="schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        actual = options.replace(schema="new schema")
        expected = AClientOptions(
            schema="new schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        assert actual == expected

    def test_replace_returns_updated_options(self) -> None:
        storage = SyncMemoryStorage()
        storage.set_item("key", "value")
        options = ClientOptions(
            schema="schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        actual = options.replace(schema="new schema")
        assert actual
        expected = ClientOptions(
            schema="new schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        assert actual == expected

    def test_replace_updates_only_new_options(self) -> None:
        # Arrange
        storage = SyncMemoryStorage()
        storage.set_item("key", "value")
        options = ClientOptions(storage=storage)
        new_options = options.replace()

        # Act
        new_options.storage.set_item("key", "new_value")

        # Assert
        assert options.storage.get_item("key") == "new_value"
        assert new_options.storage.get_item("key") == "new_value"

    # --- Falsy-value boundary tests ---

    def test_sync_replace_explicit_false_persist_session(self) -> None:
        """Explicitly passing persist_session=False must not be overridden by the old True value."""
        options = ClientOptions(persist_session=True)
        result = options.replace(persist_session=False)
        assert result.persist_session is False

    def test_sync_replace_explicit_false_auto_refresh_token(self) -> None:
        """Explicitly passing auto_refresh_token=False must not be overridden by the old True value."""
        options = ClientOptions(auto_refresh_token=True)
        result = options.replace(auto_refresh_token=False)
        assert result.auto_refresh_token is False

    def test_sync_replace_explicit_zero_timeout(self) -> None:
        """Explicitly passing 0 for timeout fields must not be overridden by old values."""
        options = ClientOptions(
            postgrest_client_timeout=30,
            storage_client_timeout=30,
            function_client_timeout=30,
        )
        result = options.replace(
            postgrest_client_timeout=0,
            storage_client_timeout=0,
            function_client_timeout=0,
        )
        assert result.postgrest_client_timeout == 0
        assert result.storage_client_timeout == 0
        assert result.function_client_timeout == 0

    def test_sync_replace_explicit_empty_string_schema(self) -> None:
        """Explicitly passing schema='' must not be overridden by the old value."""
        options = ClientOptions(schema="public")
        result = options.replace(schema="")
        assert result.schema == ""

    def test_sync_replace_explicit_empty_headers(self) -> None:
        """Explicitly passing headers={} must not be overridden by the old value."""
        options = ClientOptions(headers={"key": "value"})
        result = options.replace(headers={})
        assert result.headers == {}

    def test_sync_replace_preserves_custom_timeouts_when_not_passed(self) -> None:
        """Timeouts not passed to replace() must keep their original (non-default) values."""
        options = ClientOptions(
            postgrest_client_timeout=99,
            storage_client_timeout=88,
            function_client_timeout=77,
        )
        result = options.replace(schema="other")
        assert result.postgrest_client_timeout == 99
        assert result.storage_client_timeout == 88
        assert result.function_client_timeout == 77

    def test_sync_replace_no_args_preserves_all(self) -> None:
        """Calling replace() with no args must preserve every original value."""
        options = ClientOptions(
            schema="custom",
            auto_refresh_token=False,
            persist_session=False,
            postgrest_client_timeout=42,
            storage_client_timeout=43,
            function_client_timeout=44,
            flow_type="implicit",
        )
        result = options.replace()
        assert result.schema == "custom"
        assert result.auto_refresh_token is False
        assert result.persist_session is False
        assert result.postgrest_client_timeout == 42
        assert result.storage_client_timeout == 43
        assert result.function_client_timeout == 44
        assert result.flow_type == "implicit"

    async def test_async_replace_explicit_false_persist_session(self) -> None:
        """Explicitly passing persist_session=False must not be overridden by the old True value."""
        options = AClientOptions(persist_session=True)
        result = options.replace(persist_session=False)
        assert result.persist_session is False

    async def test_async_replace_explicit_false_auto_refresh_token(self) -> None:
        """Explicitly passing auto_refresh_token=False must not be overridden by the old True value."""
        options = AClientOptions(auto_refresh_token=True)
        result = options.replace(auto_refresh_token=False)
        assert result.auto_refresh_token is False

    async def test_async_replace_explicit_zero_timeout(self) -> None:
        """Explicitly passing 0 for timeout fields must not be overridden by old values."""
        options = AClientOptions(
            postgrest_client_timeout=30,
            storage_client_timeout=30,
            function_client_timeout=30,
        )
        result = options.replace(
            postgrest_client_timeout=0,
            storage_client_timeout=0,
            function_client_timeout=0,
        )
        assert result.postgrest_client_timeout == 0
        assert result.storage_client_timeout == 0
        assert result.function_client_timeout == 0

    async def test_async_replace_explicit_empty_string_schema(self) -> None:
        """Explicitly passing schema='' must not be overridden by the old value."""
        options = AClientOptions(schema="public")
        result = options.replace(schema="")
        assert result.schema == ""

    async def test_async_replace_explicit_empty_headers(self) -> None:
        """Explicitly passing headers={} must not be overridden by the old value."""
        options = AClientOptions(headers={"key": "value"})
        result = options.replace(headers={})
        assert result.headers == {}

    async def test_async_replace_preserves_custom_timeouts_when_not_passed(self) -> None:
        """Timeouts not passed to replace() must keep their original (non-default) values."""
        options = AClientOptions(
            postgrest_client_timeout=99,
            storage_client_timeout=88,
            function_client_timeout=77,
        )
        result = options.replace(schema="other")
        assert result.postgrest_client_timeout == 99
        assert result.storage_client_timeout == 88
        assert result.function_client_timeout == 77

    async def test_async_replace_no_args_preserves_all(self) -> None:
        """Calling replace() with no args must preserve every original value."""
        options = AClientOptions(
            schema="custom",
            auto_refresh_token=False,
            persist_session=False,
            postgrest_client_timeout=42,
            storage_client_timeout=43,
            function_client_timeout=44,
            flow_type="implicit",
        )
        result = options.replace()
        assert result.schema == "custom"
        assert result.auto_refresh_token is False
        assert result.persist_session is False
        assert result.postgrest_client_timeout == 42
        assert result.storage_client_timeout == 43
        assert result.function_client_timeout == 44
        assert result.flow_type == "implicit"

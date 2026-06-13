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

    def test_replace_honors_explicit_false_persist_session(self) -> None:
        options = ClientOptions(persist_session=True, auto_refresh_token=True)

        actual = options.replace(persist_session=False)

        # The explicit False must win over the truthy existing value.
        assert actual.persist_session is False
        # Fields that were not passed must keep their previous value.
        assert actual.auto_refresh_token is True

    def test_replace_honors_explicit_false_auto_refresh_token(self) -> None:
        options = ClientOptions(auto_refresh_token=True)

        actual = options.replace(auto_refresh_token=False)

        assert actual.auto_refresh_token is False

    def test_replace_honors_explicit_zero_timeouts(self) -> None:
        options = ClientOptions()

        actual = options.replace(
            postgrest_client_timeout=0,
            storage_client_timeout=0,
        )

        assert actual.postgrest_client_timeout == 0
        assert actual.storage_client_timeout == 0

    def test_replace_preserves_customized_timeout_when_omitted(self) -> None:
        options = ClientOptions(
            postgrest_client_timeout=999,
            storage_client_timeout=888,
        )

        actual = options.replace()

        assert actual.postgrest_client_timeout == 999
        assert actual.storage_client_timeout == 888

    def test_replace_honors_explicit_false_persist_session_async(self) -> None:
        options = AClientOptions(persist_session=True, auto_refresh_token=True)

        actual = options.replace(persist_session=False)

        assert actual.persist_session is False
        assert actual.auto_refresh_token is True

    def test_replace_honors_explicit_zero_timeout_async(self) -> None:
        options = AClientOptions()

        actual = options.replace(postgrest_client_timeout=0)

        assert actual.postgrest_client_timeout == 0

    def test_replace_preserves_customized_timeout_when_omitted_async(self) -> None:
        options = AClientOptions(postgrest_client_timeout=999)

        actual = options.replace()

        assert actual.postgrest_client_timeout == 999

import importlib.metadata
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests
from errbot.backend_plugin_manager import BackendPluginManager
from errbot.bootstrap import CORE_STORAGE, get_storage_plugin
from errbot.storage import StoreMixin
from errbot.storage.base import StoragePluginBase
from errbot.utils import entry_point_plugins, find_roots

from err_storage_firebase import FirebaseClient, FirebasePlugin, FirebaseStorage


def _make_bot_config(storage_config=None):
    return SimpleNamespace(
        STORAGE="Firebase",
        STORAGE_CONFIG=storage_config
        if storage_config is not None
        else {
            "data_url": "https://example-default-rtdb.firebaseio.com/",
            "secret": "test-secret",
            "email": "bot@example.com",
        },
    )


def _mock_response(json_data=None, status_error: Exception | None = None):
    response = MagicMock(spec=requests.Response)
    if status_error is not None:
        response.raise_for_status.side_effect = status_error
    else:
        response.raise_for_status.return_value = None
    response.json.return_value = json_data
    return response


class TestPackaging:
    def test_entry_point_registered(self):
        eps = importlib.metadata.entry_points(group="errbot.backend_plugins")
        names = [ep.name for ep in eps]
        assert "firebase" in names

        ep = next(ep for ep in eps if ep.name == "firebase")
        plugin_cls = ep.load()
        assert plugin_cls.__name__ == "FirebasePlugin"

    def test_entry_point_discovers_plug_file(self):
        paths = entry_point_plugins("errbot.backend_plugins")
        plug_files = [Path(p) / "firebase.plug" for p in paths if (Path(p) / "firebase.plug").exists()]
        assert plug_files, "Expected firebase.plug to be discoverable via errbot.backend_plugins entry point"

    def test_repo_root_discovers_plug_file(self):
        repo_root = Path(__file__).resolve().parent.parent
        roots = find_roots(str(repo_root))
        expected = str(repo_root / "src" / "err_storage_firebase")
        assert expected in roots

    def test_backend_plugin_manager_loads_storage_via_entry_point_only(self):
        bot_config = _make_bot_config()
        spm = BackendPluginManager(
            bot_config,
            "errbot.storage",
            "Firebase",
            StoragePluginBase,
            CORE_STORAGE,
        )
        assert spm.plugin_info is not None
        assert spm.plugin_info.name == "Firebase"

        plugin = spm.load_plugin()
        assert isinstance(plugin, StoragePluginBase)
        assert plugin.__class__.__name__ == "FirebasePlugin"

    def test_get_storage_plugin_loads_firebase_via_entry_point(self):
        bot_config = _make_bot_config()
        plugin = get_storage_plugin(bot_config)
        assert isinstance(plugin, StoragePluginBase)
        assert plugin.__class__.__name__ == "FirebasePlugin"


class TestFirebasePluginConfig:
    def test_missing_storage_config_raises(self):
        bot_config = SimpleNamespace()
        with pytest.raises(ValueError, match="data_url"):
            FirebasePlugin(bot_config)

    @pytest.mark.parametrize("data_url", [None, "", "   "])
    def test_invalid_data_url_raises(self, data_url):
        bot_config = _make_bot_config({"data_url": data_url, "secret": "abc"})
        with pytest.raises(ValueError, match="data_url"):
            FirebasePlugin(bot_config)

    def test_open_with_secret_and_timeout(self):
        bot_config = _make_bot_config(
            {
                "data_url": "https://example-default-rtdb.firebaseio.com/",
                "secret": "my-secret",
                "email": "legacy@example.com",
                "timeout": 10,
            }
        )
        plugin = FirebasePlugin(bot_config)
        storage = plugin.open("core")

        assert isinstance(storage, FirebaseStorage)
        assert storage.ns == "core"
        assert storage.fb.data_url == "https://example-default-rtdb.firebaseio.com"
        assert storage.fb.auth_token == "my-secret"
        assert storage.fb.timeout == 10
        storage.close()

    def test_open_without_secret_for_emulator(self):
        bot_config = _make_bot_config({"data_url": "http://localhost:9000"})
        plugin = FirebasePlugin(bot_config)
        storage = plugin.open("Health")

        assert storage.fb.data_url == "http://localhost:9000"
        assert storage.fb.auth_token is None
        storage.close()


class TestFirebaseClient:
    def test_get_with_key_and_auth(self):
        session = MagicMock(spec=requests.Session)
        session.get.return_value = _mock_response(json_data='"hello"')
        client = FirebaseClient("https://db.firebaseio.com/", "secret-123", timeout=15, session=session)

        result = client.get("core", "greeting")

        assert result == '"hello"'
        session.get.assert_called_once_with(
            "https://db.firebaseio.com/core/greeting.json",
            params={"auth": "secret-123"},
            timeout=15,
        )

    def test_get_shallow_without_auth(self):
        session = MagicMock(spec=requests.Session)
        session.get.return_value = _mock_response(json_data={"a": True, "b": True})
        client = FirebaseClient("https://db.firebaseio.com", session=session)

        result = client.get("my_plugin", None, shallow=True)

        assert result == {"a": True, "b": True}
        session.get.assert_called_once_with(
            "https://db.firebaseio.com/my_plugin.json",
            params={"shallow": "true"},
            timeout=30.0,
        )

    def test_url_encodes_special_characters(self):
        session = MagicMock(spec=requests.Session)
        session.put.return_value = _mock_response(json_data='"val"')
        client = FirebaseClient("https://db.firebaseio.com/", "tok", session=session)

        client.put("ns/one", "key with spaces/and#hash", '"val"')

        session.put.assert_called_once_with(
            "https://db.firebaseio.com/ns%2Fone/key%20with%20spaces%2Fand%23hash.json",
            params={"auth": "tok"},
            json='"val"',
            timeout=30.0,
        )

    def test_delete_calls_session_delete(self):
        session = MagicMock(spec=requests.Session)
        session.delete.return_value = _mock_response(json_data=None)
        client = FirebaseClient("https://db.firebaseio.com", "tok", session=session)

        client.delete("core", "old_key")

        session.delete.assert_called_once_with(
            "https://db.firebaseio.com/core/old_key.json",
            params={"auth": "tok"},
            timeout=30.0,
        )

    def test_http_error_propagates(self):
        session = MagicMock(spec=requests.Session)
        session.get.return_value = _mock_response(status_error=requests.HTTPError("401 Unauthorized"))
        client = FirebaseClient("https://db.firebaseio.com", "bad-token", session=session)

        with pytest.raises(requests.HTTPError, match="401 Unauthorized"):
            client.get("core", "secret_key")

    def test_close_only_closes_owned_session(self):
        external_session = MagicMock(spec=requests.Session)
        client = FirebaseClient("https://db.firebaseio.com", session=external_session)
        client.close()
        external_session.close.assert_not_called()

        owned_client = FirebaseClient("https://db.firebaseio.com")
        owned_client._session = MagicMock(spec=requests.Session)
        owned_client.close()
        owned_client._session.close.assert_called_once()


class _InMemoryFirebaseClient:
    """In-memory fake matching FirebaseClient for FirebaseStorage and StoreMixin tests."""

    def __init__(self):
        self.data: dict[str, dict[str, str]] = {}
        self.closed = False

    def get(self, namespace: str, key: str | None = None, *, shallow: bool = False):
        ns_data = self.data.get(namespace)
        if key is None:
            if not ns_data:
                return None
            return {k: True for k in ns_data} if shallow else dict(ns_data)
        if not ns_data:
            return None
        return ns_data.get(key)

    def put(self, namespace: str, key: str, value):
        self.data.setdefault(namespace, {})[key] = value
        return value

    def delete(self, namespace: str, key: str):
        ns_data = self.data.get(namespace)
        if ns_data and key in ns_data:
            del ns_data[key]

    def close(self):
        self.closed = True


class TestFirebaseStorage:
    def test_set_and_get_roundtrip_types(self):
        client = _InMemoryFirebaseClient()
        storage = FirebaseStorage(client, "core")

        storage.set("str_key", "value")
        storage.set("dict_key", {"nested": [1, 2, 3], "flag": True})
        storage.set("none_key", None)

        assert storage.get("str_key") == "value"
        assert storage.get("dict_key") == {"nested": [1, 2, 3], "flag": True}
        assert storage.get("none_key") is None

    def test_get_missing_key_raises_key_error(self):
        storage = FirebaseStorage(_InMemoryFirebaseClient(), "core")
        with pytest.raises(KeyError, match="missing"):
            storage.get("missing")

    def test_remove_existing_and_missing_key(self):
        storage = FirebaseStorage(_InMemoryFirebaseClient(), "core")
        storage.set("temp", 42)
        assert storage.get("temp") == 42

        storage.remove("temp")
        with pytest.raises(KeyError):
            storage.get("temp")

        with pytest.raises(KeyError, match="temp"):
            storage.remove("temp")

    def test_keys_and_len(self):
        storage = FirebaseStorage(_InMemoryFirebaseClient(), "core")
        assert storage.keys() == set()
        assert storage.len() == 0

        storage.set("alpha", 1)
        storage.set("beta", 2)
        assert set(storage.keys()) == {"alpha", "beta"}
        assert storage.len() == 2

    def test_close_closes_client(self):
        client = _InMemoryFirebaseClient()
        storage = FirebaseStorage(client, "core")
        storage.close()
        assert client.closed is True

    def test_store_mixin_integration(self):
        client = _InMemoryFirebaseClient()

        class _FakePlugin(StoragePluginBase):
            def open(self, namespace: str):
                return FirebaseStorage(client, namespace)

        mixin = StoreMixin()
        mixin.open_storage(_FakePlugin(_make_bot_config()), "MyPlugin")

        mixin["count"] = 1
        assert "count" in mixin
        assert "other" not in mixin
        assert mixin["count"] == 1
        assert len(mixin) == 1
        assert list(mixin) == ["count"]

        with mixin.mutable("items", default=[]) as items:
            items.append("a")
            items.append("b")
        assert mixin["items"] == ["a", "b"]
        assert len(mixin) == 2

        del mixin["count"]
        assert "count" not in mixin
        assert len(mixin) == 1

        mixin.close_storage()
        assert client.closed is True

import logging
from collections.abc import Collection
from typing import Any
from urllib.parse import quote

import requests
from errbot.storage.base import StorageBase, StoragePluginBase
from jsonpickle import decode, encode

log = logging.getLogger("errbot.storage.firebase")

SECRET_ENTRY = "secret"
DATA_URL_ENTRY = "data_url"
EMAIL = "email"
TIMEOUT_ENTRY = "timeout"

DEFAULT_TIMEOUT = 30.0


class FirebaseClient:
    """Minimal Firebase Realtime Database REST API client."""

    def __init__(
        self,
        data_url: str,
        auth_token: str | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
    ) -> None:
        self.data_url = data_url.rstrip("/")
        self.auth_token = auth_token
        self.timeout = timeout
        self._owns_session = session is None
        self._session = session or requests.Session()

    def _build_url(self, namespace: str, key: str | None = None) -> str:
        ns_part = quote(namespace.strip("/"), safe="")
        if key is None:
            return f"{self.data_url}/{ns_part}.json"
        key_part = quote(key, safe="")
        return f"{self.data_url}/{ns_part}/{key_part}.json"

    def _params(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        params: dict[str, str] = {}
        if self.auth_token:
            params["auth"] = self.auth_token
        if extra:
            params.update(extra)
        return params

    def get(self, namespace: str, key: str | None = None, *, shallow: bool = False) -> Any:
        extra = {"shallow": "true"} if shallow else None
        response = self._session.get(
            self._build_url(namespace, key),
            params=self._params(extra),
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def put(self, namespace: str, key: str, value: Any) -> Any:
        response = self._session.put(
            self._build_url(namespace, key),
            params=self._params(),
            json=value,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def delete(self, namespace: str, key: str) -> None:
        response = self._session.delete(
            self._build_url(namespace, key),
            params=self._params(),
            timeout=self.timeout,
        )
        response.raise_for_status()

    def close(self) -> None:
        if self._owns_session:
            self._session.close()


class FirebaseStorage(StorageBase):
    def __init__(self, firebase_client: FirebaseClient, namespace: str) -> None:
        self.fb = firebase_client
        self.ns = namespace

    def get(self, key: str) -> Any:
        result = self.fb.get(self.ns, key)
        if result is None:
            raise KeyError(f"{key} doesn't exist.")
        return decode(result, keys=True)

    def remove(self, key: str) -> None:
        if self.fb.get(self.ns, key) is None:
            raise KeyError(f"{key} doesn't exist.")
        self.fb.delete(self.ns, key)

    def set(self, key: str, value: Any) -> None:
        encoded = encode(value, keys=True)
        log.debug("Setting value '/%s/%s' at %s", self.ns, key, encoded)
        self.fb.put(self.ns, key, encoded)

    def len(self) -> int:
        return len(self.keys())

    def keys(self) -> Collection[str]:
        result = self.fb.get(self.ns, None, shallow=True)
        if result is None:
            return set()
        return result.keys()

    def close(self) -> None:
        self.fb.close()


class FirebasePlugin(StoragePluginBase):
    def __init__(self, bot_config: Any) -> None:
        super().__init__(bot_config)
        data_url = self._storage_config.get(DATA_URL_ENTRY)
        if not isinstance(data_url, str) or not data_url.strip():
            raise ValueError(
                "You need to specify a Firebase Realtime Database URL in your config.py like this:\n"
                "STORAGE_CONFIG = {\n"
                '    "data_url": "https://your-project-default-rtdb.firebaseio.com/",\n'
                '    "secret": "your-auth-token-or-database-secret",\n'
                "}"
            )

    def open(self, namespace: str) -> StorageBase:
        config = self._storage_config
        client = FirebaseClient(
            data_url=config[DATA_URL_ENTRY],
            auth_token=config.get(SECRET_ENTRY),
            timeout=config.get(TIMEOUT_ENTRY, DEFAULT_TIMEOUT),
        )
        return FirebaseStorage(client, namespace)

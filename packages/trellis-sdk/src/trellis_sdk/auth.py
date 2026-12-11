"""Credentials for the SDK: bearer tokens, or the backend's trusted-service key. Workers live longer than tokens, so tokens are fetched per request.

``TokenProvider.get_token`` is called before every request; :class:`CachingTokenProvider` makes
that cheap and refreshes ``refresh_before`` ahead of expiry, so a request never leaves with a token
that expires in flight. On a 401 the client calls :meth:`TokenProvider.invalidate` and retries once.

:class:`InternalKeyProvider` is the other mode: a service the backend trusts sends
``X-Internal-Key`` plus ``X-User-Id`` and no ``Authorization`` header. There is nothing to refresh,
so a 401 is a configuration error and is surfaced instead of retried.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Protocol

from pydantic import SecretStr

from trellis_core.secrets import SecretRegistry

DEFAULT_REFRESH_BEFORE = timedelta(minutes=5)
INTERNAL_KEY_HEADER: Final = "X-Internal-Key"
DELEGATED_USER_HEADER: Final = "X-User-Id"


@dataclass(frozen=True)
class TokenResult:
    token: SecretStr
    expires_at: datetime | None = None  # None = does not expire (personal access token)


class CredentialProvider(Protocol):
    """What the HTTP client needs from any auth mode."""

    #: True when a 401 may be fixed by fetching a fresh credential; False when it is a misconfiguration.
    refreshable: bool

    def headers(self) -> dict[str, str]:
        """Auth headers for one request."""
        ...

    def invalidate(self) -> None:
        """Forget any cached credential (after a 401)."""
        ...


class TokenProvider(Protocol):
    def get_token(self) -> TokenResult: ...

    def invalidate(self) -> None:
        """Forget any cached token (after a 401)."""
        ...


class StaticTokenProvider:
    """A personal access token from config or a profile."""

    def __init__(self, token: SecretStr) -> None:
        SecretRegistry.default().register("api token", token)
        self._result = TokenResult(token)

    def get_token(self) -> TokenResult:
        return self._result

    def invalidate(self) -> None:
        return None


class CachingTokenProvider:
    """Wraps a fetching function (OIDC client credentials, k8s service account, ...)."""

    def __init__(
        self,
        fetch: Callable[[], TokenResult],
        refresh_before: timedelta = DEFAULT_REFRESH_BEFORE,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._fetch = fetch
        self._refresh_before = refresh_before
        self._clock = clock
        self._lock = threading.Lock()
        self._current: TokenResult | None = None

    def get_token(self) -> TokenResult:
        with self._lock:
            if self._current is None or self._expiring(self._current):
                self._current = self._fetch()
                SecretRegistry.default().register("api token", self._current.token)
            return self._current

    def invalidate(self) -> None:
        with self._lock:
            self._current = None

    def _expiring(self, result: TokenResult) -> bool:
        if result.expires_at is None:
            return False
        return self._clock() >= result.expires_at - self._refresh_before


class BearerCredentials:
    """Adapts a :class:`TokenProvider` to the HTTP client: ``Authorization: Bearer``, refreshed on 401."""

    refreshable = True

    def __init__(self, tokens: TokenProvider) -> None:
        self._tokens = tokens

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._tokens.get_token().token.get_secret_value()}"}

    def invalidate(self) -> None:
        self._tokens.invalidate()


class InternalKeyProvider:
    """A trusted service acting as one backend user: ``X-Internal-Key`` + ``X-User-Id``.

    Never sends ``Authorization``. The key is static, so a 401 cannot be fixed by retrying: it means
    the key or the user id is wrong, and the client raises it instead.
    """

    refreshable = False

    def __init__(self, key: SecretStr, user_id: str) -> None:
        SecretRegistry.default().register("api internal key", key)
        self._key = key
        self._user_id = user_id

    def headers(self) -> dict[str, str]:
        return {
            INTERNAL_KEY_HEADER: self._key.get_secret_value(),
            DELEGATED_USER_HEADER: self._user_id,
        }

    def invalidate(self) -> None:
        return None

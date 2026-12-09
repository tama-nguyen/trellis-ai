"""The trusted-service mode must match the backend's header contract and never fall back to bearer."""

import httpx
import pytest
from pydantic import SecretStr

from trellis_core.env_vars import reset_settings_cache
from trellis_core.errors import ConfigurationError
from trellis_sdk.auth import (
    DELEGATED_USER_HEADER,
    INTERNAL_KEY_HEADER,
    BearerCredentials,
    InternalKeyProvider,
    StaticTokenProvider,
)
from trellis_sdk.client import TrellisClient
from trellis_sdk.errors import UnauthorizedError
from trellis_sdk.http import HttpClientConfig, TrellisHttpClient

KEY = "internal-key-value-for-tests"
CONFIG = HttpClientConfig.model_validate({"base_url": "https://api.example.test"})


def test_internal_key_sends_both_headers_and_no_authorization() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    http = TrellisHttpClient(
        CONFIG, InternalKeyProvider(SecretStr(KEY), "42"), transport=httpx.MockTransport(handler)
    )
    http.request("PUT", "/api/ping")

    assert seen[0].headers[INTERNAL_KEY_HEADER] == KEY
    assert seen[0].headers[DELEGATED_USER_HEADER] == "42"
    assert "authorization" not in seen[0].headers


def test_unauthorized_with_internal_key_is_raised_without_a_retry() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, json={"title": "Unauthorized", "status": 401})

    http = TrellisHttpClient(
        CONFIG, InternalKeyProvider(SecretStr(KEY), "42"), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(UnauthorizedError):
        http.request("PUT", "/api/ping")

    assert calls == 1


def test_bearer_token_is_still_refreshed_once_on_unauthorized() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, json={"title": "Unauthorized", "status": 401})

    http = TrellisHttpClient(
        CONFIG,
        BearerCredentials(StaticTokenProvider(SecretStr("bearer-token-value"))),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(UnauthorizedError):
        http.request("GET", "/api/ping")

    assert calls == 2


@pytest.mark.parametrize(
    "env",
    [
        {"TRELLIS_API_INTERNAL_KEY": KEY},
        {
            "TRELLIS_API_TOKEN": "t",
            "TRELLIS_API_INTERNAL_KEY": KEY,
            "TRELLIS_API_DELEGATED_USER_ID": "1",
        },
        {"TRELLIS_API_DELEGATED_USER_ID": "1"},
    ],
)
def test_from_env_rejects_incomplete_or_ambiguous_credentials(
    env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRELLIS_API_URL", "https://api.example.test")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    reset_settings_cache()

    with pytest.raises(ConfigurationError):
        TrellisClient.from_env()


def test_from_env_accepts_the_internal_key_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRELLIS_API_URL", "https://api.example.test")
    monkeypatch.setenv("TRELLIS_API_INTERNAL_KEY", KEY)
    monkeypatch.setenv("TRELLIS_API_DELEGATED_USER_ID", "9007199254740993")
    reset_settings_cache()

    with TrellisClient.from_env() as client:
        assert isinstance(client.http._credentials, InternalKeyProvider)


@pytest.mark.parametrize("user_id", ["0", "-1", "abc", "1.5", "007", "9" * 20])
def test_delegated_user_id_must_be_a_positive_decimal_long(
    user_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRELLIS_API_URL", "https://api.example.test")
    monkeypatch.setenv("TRELLIS_API_INTERNAL_KEY", KEY)
    monkeypatch.setenv("TRELLIS_API_DELEGATED_USER_ID", user_id)
    reset_settings_cache()

    with pytest.raises(ValueError):  # noqa: PT011 - pydantic ValidationError is a ValueError
        TrellisClient.from_env()

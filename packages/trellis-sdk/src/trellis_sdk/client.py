"""``TrellisClient``: the SDK facade.

Typed operations come from the OpenAPI-generated client (``trellis_sdk.generated``, built from
``contracts/openapi/openapi.json``): one property per backend resource, e.g.
``client.notification.publish_notification(code, idempotency_key=key)``. Each resource calls
:attr:`TrellisClient.http`, so retries, 429, token refresh and typed ``ApiError``s apply. ``http`` stays
available for endpoints outside the contract. Never hand-write per-endpoint models here: they belong to
the generator's output.
"""

from typing import Self

from pydantic import SecretStr

from trellis_core.env_vars import get_settings
from trellis_core.errors import ConfigurationError
from trellis_sdk.auth import (
    BearerCredentials,
    CredentialProvider,
    InternalKeyProvider,
    StaticTokenProvider,
)
from trellis_sdk.generated.resource_registry import GeneratedResources
from trellis_sdk.http import HttpClientConfig, TrellisHttpClient


class TrellisClient(GeneratedResources):
    def __init__(
        self, config: HttpClientConfig, credentials: CredentialProvider | None = None
    ) -> None:
        self.http = TrellisHttpClient(config, credentials)

    @classmethod
    def from_env(cls) -> Self:
        """``TRELLIS_API_URL`` plus at most one credential.

        * ``TRELLIS_API_INTERNAL_KEY`` (+ required ``TRELLIS_API_DELEGATED_USER_ID``): trusted-service mode.
        * ``TRELLIS_API_TOKEN``: bearer token. Setting both is a configuration error.
        * neither: anonymous requests.
        """
        settings = get_settings()
        if not settings.api_url:
            raise ConfigurationError("TRELLIS_API_URL is not set")
        if settings.api_internal_key is None:
            if settings.api_delegated_user_id is not None:
                raise ConfigurationError(
                    "TRELLIS_API_DELEGATED_USER_ID is set without TRELLIS_API_INTERNAL_KEY"
                )
            return cls.from_values(settings.api_url, settings.api_token)
        if settings.api_token is not None:
            raise ConfigurationError(
                "TRELLIS_API_TOKEN and TRELLIS_API_INTERNAL_KEY are mutually exclusive"
            )
        if settings.api_delegated_user_id is None:
            raise ConfigurationError("TRELLIS_API_INTERNAL_KEY needs TRELLIS_API_DELEGATED_USER_ID")
        config = HttpClientConfig.model_validate({"base_url": settings.api_url})
        return cls(
            config, InternalKeyProvider(settings.api_internal_key, settings.api_delegated_user_id)
        )

    @classmethod
    def from_values(cls, api_url: str, token: SecretStr | None) -> Self:
        config = HttpClientConfig.model_validate({"base_url": api_url})
        credentials = BearerCredentials(StaticTokenProvider(token)) if token is not None else None
        return cls(config, credentials)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self.http.close()

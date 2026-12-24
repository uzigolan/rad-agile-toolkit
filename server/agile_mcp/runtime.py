import os
from dataclasses import dataclass, field

import httpx


class AgileAPIError(RuntimeError):
    pass


@dataclass(frozen=True)
class AgileSettings:
    api_url: httpx.URL
    username: str = field(repr=False)
    password: str = field(repr=False)
    footprint_attribute: str = "footprint"
    symbol1_attribute: str = "symbol1"

    @classmethod
    def from_env(cls) -> "AgileSettings":
        try:
            url = httpx.URL(os.environ.get("AGILE_API_URL", ""))
        except httpx.InvalidURL:
            raise AgileAPIError("AGILE_API_URL is not a valid HTTPS URL.") from None
        allow_http = os.environ.get("AGILE_ALLOW_INSECURE_HTTP", "").strip().lower() == "true"
        schemes = {"https", "http"} if allow_http else {"https"}
        if (url.scheme not in schemes or not url.host or url.userinfo or url.query or url.fragment
                or not url.path.rstrip("/").endswith("/services")):
            raise AgileAPIError(
                "Set AGILE_API_URL to the approved HTTPS SOAP services base URL "
                "(ending in /services, without credentials, query, or fragment). "
                "A plain HTTP URL also requires AGILE_ALLOW_INSECURE_HTTP=true."
            )
        username = os.environ.get("AGILE_USERNAME", "")
        password = os.environ.get("AGILE_PASSWORD", "")
        if not username or not password:
            raise AgileAPIError("Set AGILE_USERNAME and AGILE_PASSWORD in the server environment.")
        return cls(
            url.copy_with(path=url.path.rstrip("/")),
            username,
            password,
            os.environ.get("AGILE_FOOTPRINT_ATTRIBUTE", "footprint"),
            os.environ.get("AGILE_SYMBOL1_ATTRIBUTE", "symbol1"),
        )

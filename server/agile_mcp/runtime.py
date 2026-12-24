import os
from dataclasses import dataclass, field

import httpx


class AgileAPIError(RuntimeError):
    """Error codes: NOT_FOUND, PERMISSION_DENIED, NOT_SIGNED_IN, UNREACHABLE, TIMEOUT,
    CONFIG_ERROR, INVALID_ARGUMENT, AGILE_ERROR."""

    def __init__(self, message: str, code: str = "AGILE_ERROR"):
        super().__init__(message)
        self.code = code


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise AgileAPIError(f"{name} must be a positive whole number.", "CONFIG_ERROR") from None
    if value <= 0:
        raise AgileAPIError(f"{name} must be a positive whole number.", "CONFIG_ERROR")
    return value


@dataclass(frozen=True)
class AgileSettings:
    api_url: httpx.URL
    username: str = field(repr=False)
    password: str = field(repr=False)
    footprint_attribute: str = "footprint"
    symbol1_attribute: str = "symbol1"
    download_max_mb: int = 300
    search_result_cap: int = 1999

    @classmethod
    def from_env(cls) -> "AgileSettings":
        try:
            url = httpx.URL(os.environ.get("AGILE_API_URL", ""))
        except httpx.InvalidURL:
            raise AgileAPIError("AGILE_API_URL is not a valid HTTPS URL.", "CONFIG_ERROR") from None
        allow_http = os.environ.get("AGILE_ALLOW_INSECURE_HTTP", "").strip().lower() == "true"
        schemes = {"https", "http"} if allow_http else {"https"}
        if (url.scheme not in schemes or not url.host or url.userinfo or url.query or url.fragment
                or not url.path.rstrip("/").endswith("/services")):
            raise AgileAPIError(
                "Set AGILE_API_URL to the approved HTTPS SOAP services base URL "
                "(ending in /services, without credentials, query, or fragment). "
                "A plain HTTP URL also requires AGILE_ALLOW_INSECURE_HTTP=true.",
                "CONFIG_ERROR",
            )
        username = os.environ.get("AGILE_USERNAME", "")
        password = os.environ.get("AGILE_PASSWORD", "")
        if not username or not password:
            raise AgileAPIError("Set AGILE_USERNAME and AGILE_PASSWORD in the server environment.", "NOT_SIGNED_IN")
        return cls(
            url.copy_with(path=url.path.rstrip("/")),
            username,
            password,
            os.environ.get("AGILE_FOOTPRINT_ATTRIBUTE", "footprint"),
            os.environ.get("AGILE_SYMBOL1_ATTRIBUTE", "symbol1"),
            _positive_int("AGILE_DOWNLOAD_MAX_MB", 300),
            _positive_int("AGILE_SEARCH_RESULT_CAP", 1999),
        )

from collections.abc import Callable
from typing import TypeVar

import httpx
from fastmcp.exceptions import ToolError

from ..client import AgileClient
from ..runtime import AgileAPIError, AgileSettings

T = TypeVar("T")


def run_agile(action: Callable[[AgileClient], T], timeout: float = 120) -> T:
    try:
        settings = AgileSettings.from_env()
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=15)) as http:
            return action(AgileClient(settings, http))
    except AgileAPIError as exc:
        raise ToolError(f"{exc.code}: {exc}") from None


def required(value: str, label: str) -> str:
    value = value.strip()
    if not value:
        raise ToolError(f"INVALID_ARGUMENT: A non-empty {label} is required.")
    return value

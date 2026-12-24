from typing import Literal

import httpx
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from ..client import AgileClient, PartInfo
from ..runtime import AgileAPIError, AgileSettings


def register_parts_tools(mcp: FastMCP) -> None:
    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
    def agile_part_info(
        part: str,
        download: Literal["none"] = "none",
        where_used: Literal[False] = False,
    ) -> PartInfo:
        """Read part details and manufacturer rows from Agile PLM. Downloads and where-used are not supported."""
        part = part.strip()
        if not part:
            raise ToolError("A non-empty Agile part number is required.")
        try:
            settings = AgileSettings.from_env()
            with httpx.Client(timeout=15) as http:
                return AgileClient(settings, http).part_info(part)
        except AgileAPIError as exc:
            raise ToolError(str(exc)) from None

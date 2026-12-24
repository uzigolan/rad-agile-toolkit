from typing import Literal

from fastmcp import FastMCP

from ..client import PartInfo
from ._common import required, run_agile


def register_parts_tools(mcp: FastMCP) -> None:
    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
    def agile_part_info(
        part: str,
        download: Literal["none"] = "none",
        where_used: Literal[False] = False,
    ) -> PartInfo:
        """Read part details and manufacturer rows from Agile PLM.

        For where-used, BOM, search and attachments use the dedicated agile_* tools;
        the download and where_used arguments are kept only for backward compatibility.
        """
        part = required(part, "Agile part number")
        return run_agile(lambda client: client.part_info(part), timeout=60)

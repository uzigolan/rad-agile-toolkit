from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from .. import structure
from ._common import required, run_agile

CRITERIA = {
    "number": "[Title Block.Number]",
    "description": "[Title Block.Description]",
    "mpn": "[Manufacturers.Mfr. Part Number]",
}
OPERATORS = {"contains": "contains", "starts_with": "starts with"}


def register_search_tools(mcp: FastMCP) -> None:
    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
    def agile_search(
        text: str,
        field: Literal["number", "description", "mpn"] = "number",
        match: Literal["contains", "starts_with"] = "contains",
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=500)] = 50,
    ) -> dict[str, Any]:
        """Find Agile items by partial number, description or manufacturer part number (mpn).

        Returns number, description, revision, lifecycle and item type. If
        agile_limit_reached is true, Agile stopped at its row cap: the total is unknown
        and the search should be narrowed.
        """
        text = required(text, "search text")
        if len(text) > 100:
            raise ToolError("INVALID_ARGUMENT: Search text must be at most 100 characters.")
        criteria = f"{CRITERIA[field]} {OPERATORS[match]} %0"
        rows, cap = run_agile(lambda client: (client.search(criteria, text), client.settings.search_result_cap))
        limit_reached = len(rows) >= cap
        return {
            "text": text,
            "field": field,
            "match": match,
            **structure.page(rows, offset, limit),
            "rows_from_agile": len(rows),
            "total": None if limit_reached else len(rows),
            "agile_limit_reached": limit_reached,
        }

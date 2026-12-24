from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from pydantic import Field

from .. import structure
from ._common import required, run_agile

Offset = Annotated[int, Field(ge=0, description="Index of the first row to return.")]


def register_structure_tools(mcp: FastMCP) -> None:
    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
    def agile_where_used(
        part: str,
        levels: Literal["direct", "all"] = "direct",
        max_depth: Annotated[int, Field(ge=1, le=25)] = 10,
        max_items: Annotated[int, Field(ge=1, le=2000, description="Max items whose where-used is read.")] = 300,
        offset: Offset = 0,
        limit: Annotated[int, Field(ge=1, le=1000)] = 200,
    ) -> dict[str, Any]:
        """List the assemblies that use an Agile item.

        levels="direct" returns immediate parents only; levels="all" walks up to the
        top-level products. Each parent has number, description, revision, lifecycle,
        quantity, RefDes (from the parent's BOM) and the BOM path down to the part.
        Loops are flagged, duplicate rows are removed, and complete=false means the walk
        stopped early or some rows could not be read (see stopped_reason and warnings).
        """
        part = required(part, "Agile item number")
        result = run_agile(lambda client: structure.where_used(
            client, part, levels == "all", max_depth, max_items,
        ))
        paged = structure.page(result.pop("parents"), offset, limit)
        return {"part": part, "levels": levels, **_rename(paged, "parents"), **result}

    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": True})
    def agile_bom(
        part: str,
        levels: Literal["single", "multi"] = "single",
        max_depth: Annotated[int, Field(ge=1, le=20)] = 10,
        offset: Offset = 0,
        limit: Annotated[int, Field(ge=1, le=2000)] = 500,
    ) -> dict[str, Any]:
        """Return the BOM of an Agile item, single-level or multi-level.

        Each line has level, number, description, revision, quantity, find number,
        RefDes, parent and the BOM path from the requested item.
        """
        part = required(part, "Agile item number")
        result = run_agile(lambda client: structure.bom(client, part, levels == "multi", max_depth))
        paged = structure.page(result.pop("lines"), offset, limit)
        return {"part": part, "levels": levels, **_rename(paged, "lines"), **result}


def _rename(paged: dict[str, Any], key: str) -> dict[str, Any]:
    paged[key] = paged.pop("items")
    return paged

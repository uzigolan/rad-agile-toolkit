import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from fastmcp import FastMCP

from . import __version__
from .tools import (
    register_attachment_tools, register_parts_tools, register_search_tools, register_structure_tools,
)

INSTRUCTIONS = (
    "Read-only access to Oracle Agile PLM: part details and manufacturers, where-used, BOM, "
    "item search and attachments. Nothing is created, changed or deleted in Agile."
)


def build_server(allow_downloads: bool) -> FastMCP:
    server = FastMCP("agile-mcp", version=__version__, instructions=INSTRUCTIONS)
    register_parts_tools(server)
    register_structure_tools(server)
    register_search_tools(server)
    register_attachment_tools(server, allow_downloads)
    return server


mcp = build_server(allow_downloads=True)


def load_config() -> Path:
    override = os.environ.get("AGILE_MCP_ENV_FILE")
    path = Path(override).resolve() if override else Path(__file__).resolve().parents[1] / ".env"
    load_dotenv(path)
    return path


def main() -> None:
    config = load_config()
    print(f"Agile MCP configuration file: {config} (edit it and restart the MCP to apply changes).", file=sys.stderr)
    mcp.run(transport="stdio", show_banner=False)


if __name__ == "__main__":
    main()

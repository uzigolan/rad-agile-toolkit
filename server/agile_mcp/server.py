import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from fastmcp import FastMCP

from . import __version__
from .tools import register_parts_tools

mcp = FastMCP(
    "agile-mcp",
    version=__version__,
    instructions="Look up parts and manufacturer rows in Oracle Agile PLM. All tools are read-only.",
)
register_parts_tools(mcp)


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

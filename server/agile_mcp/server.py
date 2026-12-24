import os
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


def load_config() -> None:
    load_dotenv(os.environ.get("AGILE_MCP_ENV_FILE") or Path(__file__).resolve().parents[1] / ".env")


def main() -> None:
    load_config()
    mcp.run(transport="stdio", show_banner=False)


if __name__ == "__main__":
    main()

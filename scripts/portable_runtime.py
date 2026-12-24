"""Entrypoint for the frozen Agile stdio executable."""

import os
import sys
from pathlib import Path

from agile_mcp.server import main


def configure_environment(executable: Path, home: Path, legacy: Path | None = None) -> None:
    if os.environ.get("AGILE_MCP_ENV_FILE"):
        return
    # Microsoft Store (MSIX) apps such as Claude Desktop redirect AppData writes into a
    # private package folder, so the config lives in the profile root instead.
    env_file = home / ".agile-mcp" / ".env"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    if not env_file.is_file():
        source = legacy if legacy and legacy.is_file() else (
            executable.resolve().parents[2] / "config" / ".env.example"
        )
        content = source.read_bytes()
        try:
            with env_file.open("xb") as config:
                config.write(content)
        except FileExistsError:
            if not env_file.is_file():
                raise
    os.environ["AGILE_MCP_ENV_FILE"] = str(env_file)


if __name__ == "__main__":
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    configure_environment(Path(sys.executable), Path.home(), local_app_data / "Agile-MCP" / ".env")
    main()

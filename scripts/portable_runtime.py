"""Entrypoint for the frozen Agile stdio executable."""

import os
import sys
from pathlib import Path

from agile_mcp.server import main


def configure_environment(executable: Path, local_app_data: Path) -> None:
    if os.environ.get("AGILE_MCP_ENV_FILE"):
        return
    env_file = local_app_data / "Agile-MCP" / ".env"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    if not env_file.is_file():
        template = executable.resolve().parents[2] / "config" / ".env.example"
        content = template.read_bytes()
        try:
            with env_file.open("xb") as config:
                config.write(content)
        except FileExistsError:
            if not env_file.is_file():
                raise
    os.environ["AGILE_MCP_ENV_FILE"] = str(env_file)


if __name__ == "__main__":
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    configure_environment(Path(sys.executable), local_app_data)
    main()

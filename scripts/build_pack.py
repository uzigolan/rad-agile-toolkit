"""Build distributable Agile skills and MCP packs for AgentPack."""

import argparse
import importlib.util
import json
import os
import platform
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = "windows-amd64"
EXECUTABLE = "agile-mcp-runtime"
PACKAGE_ROOT = "${packageRoot}"
MUTABLE_CONFIG = r"%USERPROFILE%\.agile-mcp\.env"


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def freeze_runtime(build_dir: Path, out: Path) -> None:
    if os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64") or sys.maxsize <= 2**32:
        raise SystemExit("Portable Agile packs require 64-bit x86 Python on Windows.")
    if importlib.util.find_spec("PyInstaller") is None:
        raise SystemExit("Install the server with its [pack] extra to build the portable runtime. See INSTALL.md.")

    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--onedir",
        "--name", EXECUTABLE, "--distpath", str(build_dir / "dist"),
        "--workpath", str(build_dir / "work"), "--specpath", str(build_dir),
        "--paths", str(ROOT / "server"), "--copy-metadata", "fastmcp",
        "--copy-metadata", "mcp", "--collect-data", "jsonschema_specifications",
        str(ROOT / "scripts" / "portable_runtime.py"),
    ], check=True)
    runtime = out / "runtime"
    runtime.mkdir()
    shutil.copytree(build_dir / "dist" / EXECUTABLE, runtime / RUNTIME)
    config = out / "config"
    config.mkdir()
    shutil.copy2(ROOT / "server" / ".env.example", config / ".env.example")


def build_pack(transport: str, out: Path, build_dir: Path) -> None:
    out.mkdir()
    version = runpy.run_path(str(ROOT / "server" / "agile_mcp" / "__init__.py"))["__version__"]
    skill_names = []
    for skill in sorted((ROOT / "skills").glob("*/SKILL.md")):
        skill_names.append(skill.parent.name)
        destination = out / "skills" / skill.parent.name / skill.name
        destination.parent.mkdir(parents=True)
        shutil.copy2(skill, destination)

    mcps = out / "mcps"
    mcps.mkdir()
    filename = f"{transport}.json"
    descriptor = {
        "version": version,
        "transports": [transport],
        "skills": skill_names,
        "mcps": [filename],
        "portable": transport == "stdio",
    }
    if transport == "stdio":
        freeze_runtime(build_dir, out)
        entry = {"type": "stdio", "command": f"{PACKAGE_ROOT}/runtime/{RUNTIME}/{EXECUTABLE}.exe", "args": []}
        descriptor.update(
            runtime=RUNTIME, package_root_placeholder=PACKAGE_ROOT, mutable_config=MUTABLE_CONFIG,
        )
        instructions = (
            "Import the extracted pack directory with `agentpack pack import PATH`.\n\n"
            "On first start, the runtime creates `%USERPROFILE%\\.agile-mcp\\.env` from\n"
            "`config/.env.example` if it does not exist. Configure Agile there, then restart\n"
            "the MCP. The startup logs show the active configuration path. The target does\n"
            "not need Python.\n"
        )
    else:
        entry = {
            "type": "http",
            "url": "https://mcp.example.com/mcp",
            "headers": {"Authorization": "<AGILE_MCP_HTTP_TOKEN>"},
        }
        instructions = (
            "Install and run the Agile HTTP MCP separately behind an HTTPS reverse proxy.\n"
            "Set the deployed URL in a local copy of `mcps/http.json`. Leave the token\n"
            "placeholder intact when importing the MCP definition into AgentPack so it\n"
            "declares a secret user input. Import `skills/agile-core` separately.\n"
        )
    write_json(mcps / filename, {"mcpServers": {"agile-mcp": entry}})
    write_json(out / "pack.json", descriptor)
    (out / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    (out / "README.md").write_text(f"# Agile MCP {transport} pack\n\n{instructions}", encoding="utf-8")


def is_link(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def matches_previous_build(directory: Path, archive: Path, transport: str) -> bool:
    if not directory.is_dir() or not archive.is_file() or is_link(directory) or is_link(archive):
        return False
    prefix = directory.name + "/"
    try:
        with ZipFile(archive) as previous:
            manifest = json.loads(previous.read(prefix + "pack.json"))
            if (not isinstance(manifest, dict) or manifest.get("transports") != [transport]
                    or manifest.get("mcps") != [f"{transport}.json"]):
                return False
            expected = set(previous.namelist())
            actual = {prefix}
            pending = [directory]
            while pending:
                for path in pending.pop().iterdir():
                    if is_link(path):
                        return False
                    name = prefix + path.relative_to(directory).as_posix()
                    if path.is_dir():
                        actual.add(name + "/")
                        pending.append(path)
                    elif path.is_file() and name in expected:
                        actual.add(name)
                        with path.open("rb") as local, previous.open(name) as original:
                            for chunk in iter(lambda: original.read(1024 * 1024), b""):
                                if local.read(len(chunk)) != chunk:
                                    return False
                            if local.read(1):
                                return False
                    else:
                        return False
            return actual == expected
    except (BadZipFile, KeyError, ValueError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist", help="parent directory for packs and ZIPs")
    parser.add_argument("--transports", default="stdio", help="stdio, http, or stdio,http")
    args = parser.parse_args()
    transports = list(dict.fromkeys(args.transports.split(",")))
    if any(transport not in {"stdio", "http"} for transport in transports):
        parser.error("--transports must be stdio, http, or stdio,http")

    out = args.out.resolve()
    names = [f"pack_{transport}" for transport in transports]

    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="agile-build-", dir=out) as temp:
        stage = Path(temp)
        for transport, name in zip(transports, names):
            build_pack(transport, stage / name, stage / "freeze")
            shutil.make_archive(str(stage / name), "zip", stage, name)
        previous = set()
        for transport, name in zip(transports, names):
            directory = out / name
            archive = out / f"{name}.zip"
            if any(os.path.lexists(output) for output in (directory, archive)):
                if not matches_previous_build(directory, archive, transport):
                    parser.error(
                        f"existing output is incomplete or differs from its ZIP: {directory}. "
                        "Move the folder and ZIP aside or use another --out directory."
                    )
                previous.add(name)
        for name in names:
            directory = out / name
            archive = out / f"{name}.zip"
            if name in previous:
                shutil.rmtree(directory)
            shutil.copytree(stage / name, directory)
            (stage / archive.name).replace(archive)
            print(f"Built {directory}")
            print(f"Built {archive}")


if __name__ == "__main__":
    main()

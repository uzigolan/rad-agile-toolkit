import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.portable_runtime import configure_environment

ROOT = Path(__file__).resolve().parents[2]


class PackTests(unittest.TestCase):
    def test_http_pack_has_only_a_remote_definition_and_no_local_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            command = [
                sys.executable, str(ROOT / "scripts" / "build_pack.py"),
                "--transports", "http", "--out", directory,
            ]
            subprocess.run(command, check=True, capture_output=True)
            pack = out / "pack_http"
            with ZipFile(out / "pack_http.zip") as archive:
                self.assertEqual({item.filename for item in archive.infolist() if not item.is_dir()}, {
                    "pack_http/README.md",
                    "pack_http/VERSION",
                    "pack_http/mcps/http.json",
                    "pack_http/pack.json",
                    "pack_http/skills/agile-core/SKILL.md",
                })
                definition = json.loads(archive.read("pack_http/mcps/http.json"))
                self.assertEqual(definition["mcpServers"]["agile-mcp"], {
                    "type": "http",
                    "url": "https://mcp.example.com/mcp",
                    "headers": {"Authorization": "<AGILE_MCP_HTTP_TOKEN>"},
                })
            subprocess.run(command, check=True, capture_output=True)
            with ZipFile(out / "pack_http.zip") as archive:
                self.assertIsNone(archive.testzip())

            (pack / "preserve.txt").write_text("existing output", encoding="utf-8")
            rebuilt = (out / "pack_http.zip").read_bytes()
            duplicate = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn("differs from its ZIP", duplicate.stderr)
            self.assertEqual((pack / "preserve.txt").read_text(encoding="utf-8"), "existing output")
            self.assertEqual((out / "pack_http.zip").read_bytes(), rebuilt)

    def test_portable_config_is_seeded_once_in_user_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "relocated" / "runtime" / "windows-amd64" / "runtime.exe"
            template = root / "relocated" / "config" / ".env.example"
            template.parent.mkdir(parents=True)
            template.write_text("AGILE_USERNAME=\n", encoding="utf-8")
            home = root / "home"
            legacy = root / "appdata" / "Agile-MCP" / ".env"
            with patch.dict(os.environ, {"AGILE_MCP_ENV_FILE": ""}):
                configure_environment(executable, home, legacy)
                config = home / ".agile-mcp" / ".env"
                self.assertEqual(Path(os.environ["AGILE_MCP_ENV_FILE"]), config)
                self.assertEqual(config.read_bytes(), template.read_bytes())
                config.write_text("AGILE_USERNAME=local-user\n", encoding="utf-8")
                del os.environ["AGILE_MCP_ENV_FILE"]
                configure_environment(executable, home, legacy)
                self.assertEqual(config.read_text(encoding="utf-8"), "AGILE_USERNAME=local-user\n")

    def test_portable_config_migrates_existing_app_data_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "runtime" / "windows-amd64" / "runtime.exe"
            legacy = root / "appdata" / "Agile-MCP" / ".env"
            legacy.parent.mkdir(parents=True)
            legacy.write_text("AGILE_USERNAME=old-user\n", encoding="utf-8")
            with patch.dict(os.environ, {"AGILE_MCP_ENV_FILE": ""}):
                configure_environment(executable, root / "home", legacy)
            config = root / "home" / ".agile-mcp" / ".env"
            self.assertEqual(config.read_text(encoding="utf-8"), "AGILE_USERNAME=old-user\n")

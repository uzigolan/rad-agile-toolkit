"""Call the RAD Agile MCP server from Python. Install the server package first.

    with AgileMCP(r"C:\\Tools\\rad-agile") as agile:
        info = agile.call("agile_part_info", part="IC-ADN4661BR", download="none")
"""
import json
import subprocess
import sys
from pathlib import Path


class AgileError(RuntimeError):
    pass


class AgileMCP:
    def __init__(self, server_dir, data_dir=None, *, python=None):
        # Keep the old data-folder argument for callers; read-only lookup needs no storage.
        venv_python = Path(server_dir).resolve() / "server" / ".venv" / "Scripts" / "python.exe"
        executable = python or (str(venv_python) if venv_python.is_file() else sys.executable)
        self._p = subprocess.Popen(
            [executable, "-X", "utf8", "-m", "agile_mcp.server"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
        )
        self._id = 0
        try:
            self._request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "agile_client", "version": "1.0"}})
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except (AgileError, OSError, ValueError):
            self.close()
            raise

    def _send(self, message):
        self._p.stdin.write(json.dumps(message) + "\n")
        self._p.stdin.flush()

    def _request(self, method, params):
        self._id += 1
        self._send({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params})
        for line in self._p.stdout:
            reply = json.loads(line)
            if reply.get("id") == self._id:
                if "error" in reply:
                    raise AgileError(reply["error"]["message"])
                return reply["result"]
        raise AgileError("The Agile MCP server stopped")

    def tools(self):
        """Tool definitions (name, description, inputSchema), ready to pass to a language model."""
        return self._request("tools/list", {})["tools"]

    def call(self, name, **arguments):
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise AgileError(result["content"][0]["text"])
        if "structuredContent" in result:
            return result["structuredContent"]
        return json.loads(result["content"][0]["text"])

    def close(self):
        self._p.stdin.close()
        try:
            self._p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._p.kill()
            self._p.wait()
        finally:
            self._p.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit("Usage: python agile_client.py <server folder> [legacy data folder] <part number>")
    with AgileMCP(sys.argv[1]) as agile:
        info = agile.call("agile_part_info", part=sys.argv[-1], download="none", where_used=False)
        for key in ("Description", "Footprint", "Symbol1", "Lifecycle Phase"):
            print(f"{key}: {info['fields'].get(key, '')}")
        for m in info["manufacturers"]:
            print(f"{m['mfr']} | {m['mpn']} | {m['lifecycle']}")

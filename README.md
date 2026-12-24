# RAD Agile Toolkit

A read-only MCP server for the existing Oracle Agile PLM system. It follows
the RADview toolkit layout: a Python server package, section tool modules,
MCP client configuration, API mapping documentation, and a workflow skill.

```text
VS Code / Python client -> agile_mcp.server (stdio) -> Agile PLM (HTTPS SOAP)
```

## Quick start (Windows)

From the repository root, run:

```powershell
.\scripts\install\install-agile-mcp-copilot-vscode.ps1
```

The installer sets up the checkout's Python environment, preserves any existing
`server\.env`, and verifies that the MCP responds over stdio without contacting Agile.

For a live lookup, set the approved HTTPS SOAP URL and read-only credentials
in the Git-ignored `server\.env`. Follow [INSTALL.md](INSTALL.md) for the
connection settings, VS Code startup, manual setup, and troubleshooting.

To run the stdio server manually in PowerShell:

```powershell
.\scripts\run-agile-mcp.ps1
```

## First lookup

Call `agile_part_info` with your part number, or try the Python client:

```powershell
.\server\.venv\Scripts\python.exe .\agile_client.py . YOUR_PART_NUMBER
```

The result includes part fields and manufacturer rows. This release does not
support downloads, where-used lookups, or changes to Agile. See the
[API mapping](docs/api-groups.md) for field configuration and live verification status.

## Build a pack

```powershell
.\server\.venv\Scripts\python.exe -m pip install -e ".\server[pack]"
.\scripts\install\pack\build-pack.ps1 -Transports stdio,http
```

Builds a portable Windows stdio pack and a separate remote MCP definition
pack for AgentPack. See [build requirements and import steps](INSTALL.md#build-agentpack-distributions)
and [remote deployment](INSTALL.md#run-the-remote-mcp). For end users installing
the portable pack in Claude Desktop, share [docs/install-claude.html](docs/install-claude.html).

## Tests

```powershell
.\server\.venv\Scripts\python.exe -m unittest discover -s server\tests -v
```

Tests use mock SOAP responses and do not require Agile credentials.

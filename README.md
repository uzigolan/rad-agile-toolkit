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

## Tools

| Tool | Use |
| --- | --- |
| `agile_part_info` | Part fields and manufacturer rows for an exact part number (unchanged from 0.1.0) |
| `agile_search` | Find items by partial number, description, or manufacturer part number |
| `agile_where_used` | Parent assemblies, direct or all levels up to top-level products, with quantity, RefDes, lifecycle, and BOM path |
| `agile_bom` | Single-level or multi-level BOM with quantity, RefDes, and revision |
| `agile_attachments_list` | Files attached to an item: name, type, size, revision, date |
| `agile_attachments_download` | Save selected attachments to `%USERPROFILE%\Downloads\Agile` (or a folder you name); never overwrites without `overwrite=true` (over HTTP, the folder is on the server host) |

All tools are read-only toward Agile and use the configured user's own
privileges. Lists are paged (`total`, `truncated`, `next_offset`), and errors
start with a stable code such as `NOT_FOUND`, `PERMISSION_DENIED`,
`NOT_SIGNED_IN`, `UNREACHABLE`, or `TIMEOUT`, so a failure is never shown as an
empty result. See [CHANGELOG.md](CHANGELOG.md).

## First lookup

Call `agile_part_info` with your part number, or try the Python client:

```powershell
.\server\.venv\Scripts\python.exe .\agile_client.py . YOUR_PART_NUMBER
```

Example prompts: "Where is IC-ADN4661BR used, all levels up to the products?",
"Show the multi-level BOM of ASSEMBLY-X", "Find Agile parts with MPN ADN4661",
"List the attachments of IC-ADN4661BR and download the datasheet".
See the [API mapping](docs/api-groups.md) for the Agile calls and field configuration.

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

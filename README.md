# RAD Agile Toolkit

A read-only MCP server for the existing Oracle Agile PLM system. It follows
the RADview toolkit layout: a Python server package, section tool modules,
MCP client configuration, API mapping documentation, and a workflow skill.

```text
VS Code / Python client -> agile_mcp.server (stdio) -> Agile PLM (HTTPS SOAP)
```

## Quick start (Windows)

From the repository root:

```powershell
python -m venv server\.venv
.\server\.venv\Scripts\python.exe -m pip install -e .\server
Copy-Item .\server\.env.example .\server\.env
```

Keep the real Agile URLs and credentials in the Git-ignored `server\.env`.
`AGILE_WEB_URL` is optional and records the browser login URL for reference;
the MCP does not use it. Set `AGILE_API_URL` to the approved HTTPS base for
the SOAP services (ending in `/CoreService/services`, not a login or WSDL URL).
Set `AGILE_USERNAME` and `AGILE_PASSWORD` for a read-only account in the same
file or in the process environment. Restart the MCP server after changes.
Do not put real URLs or secrets in chat, source control, or MCP configuration.

The server loads `server\.env` for an editable install, or the file named by
`AGILE_MCP_ENV_FILE`; process environment variables take precedence. TLS
verification stays enabled. For an internal CA, set `SSL_CERT_FILE` to the
path of the approved PEM CA bundle.

VS Code uses `.vscode\mcp.json`. For clients that use a project `.mcp.json`,
run from the repository root or change the interpreter path to an absolute
path. To start the stdio server manually:

```powershell
.\server\.venv\Scripts\python.exe -m agile_mcp.server
```

## First lookup

Call `agile_part_info` with `{"part":"IC-ADN4661BR"}` or try the Python client:

```powershell
.\server\.venv\Scripts\python.exe .\agile_client.py . IC-ADN4661BR
```

The result includes part fields and manufacturer rows. This release does not
support downloads, where-used lookups, or changes to Agile. See the
[API mapping](docs/api-groups.md) for field configuration and live verification status.

## Tests

```powershell
.\server\.venv\Scripts\python.exe -m unittest discover -s server\tests -v
```

Tests use mock SOAP responses and do not require Agile credentials.

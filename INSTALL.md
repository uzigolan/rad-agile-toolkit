# Install and run the Agile MCP

## 1. Install for GitHub Copilot in VS Code (Windows)

Requirements: Python 3.10+, VS Code with GitHub Copilot, and access to a Python package index. For live lookups, you also need the approved Agile HTTPS SOAP endpoint and a read-only account.

From the repository root, run in PowerShell:

```powershell
.\scripts\install\install-agile-mcp-copilot-vscode.ps1
```

The installer creates or reuses `server\.venv`, installs the MCP package there, creates a Git-ignored `server\.env` **only if it is missing**, and checks that the server starts and lists `agile_part_info` over stdio. It does not contact Agile or change any global VS Code configuration. The checkout's [VS Code MCP configuration](.vscode/mcp.json) is already wired to its own virtual environment.

If Python is not on `PATH`, pass `-Python "C:\Path\To\python.exe"` when creating the virtual environment. If a previous install left a broken `server\.venv`, move it aside and rerun. If your PowerShell policy blocks scripts, use the [manual setup](#manual-setup) below.

## 2. Configure the local Agile connection

Edit `server\.env` within the checkout you want to run. Use the [example](server/.env.example) for variable names:

| Variable | What to set |
| --- | --- |
| `AGILE_API_URL` | Approved HTTPS SOAP base (for example, `https://agile.example/CoreService/services`). Do not use the browser login URL or add `?WSDL`. |
| `AGILE_ALLOW_INSECURE_HTTP` | Optional. Set to `true` only when the Agile SOAP API has no HTTPS, to allow an `http://…/CoreService/services` URL. Credentials are then sent unencrypted. |
| `AGILE_USERNAME`, `AGILE_PASSWORD` | Credentials for a read-only Agile account. |
| `AGILE_WEB_URL` | Optional browser login URL for reference only. The MCP does not use it. |
| `AGILE_DOWNLOAD_DIR` | Optional. Absolute folder `agile_attachments_download` uses when no folder is given (default `%USERPROFILE%\Downloads\Agile`, created if missing). |
| `AGILE_DOWNLOAD_MAX_MB` | Optional. Largest attachment `agile_attachments_download` saves, in MB (default `300`). |
| `AGILE_SEARCH_RESULT_CAP` | Optional. Agile's search row cap (default `1999`); a search returning this many rows is reported as `agile_limit_reached` with an unknown total. |

Keep real URLs and credentials out of Git, MCP configuration, and chat. Values set in the MCP process environment override the file. If set, `AGILE_MCP_ENV_FILE` points the server to a different configuration file. If Agile uses an internal CA, set `SSL_CERT_FILE` to the approved PEM CA bundle in the server's environment or in the local file. TLS verification remains enabled.

## 3. Start the MCP and look up a part

1. Open the repository folder you want to use in VS Code. Keep dev and `agile-1` in separate windows to use the intended local configuration.
2. In the Command Palette, run **MCP: List Servers**, select **agile-mcp**, and start it. Accept the trust prompt if you recognize this checkout. After changing `server\.env`, restart the MCP server so it reloads the file.
3. In Copilot Chat **Agent** mode, enable the `agile_*` tools in the tool picker if needed. Ask: “Use `agile_part_info` to look up part `<part-number>` and show its manufacturer rows.” The other tools cover where-used, BOM, search, and attachments; see the [README](README.md#tools).

`agile_attachments_download` saves files to `%USERPROFILE%\Downloads\Agile` (or `AGILE_DOWNLOAD_DIR`) unless you name another absolute folder that already exists, never replaces an existing file unless the request says `overwrite=true`, and never opens downloaded files.

The MCP client launches the server as a local child process over **stdio**. There is no MCP HTTP listener or MCP token. The child process makes HTTPS SOAP requests to Agile when you call the tool.

### Run without VS Code

To start the MCP in the foreground, run this PowerShell command from the repository root:

```powershell
.\scripts\run-agile-mcp.ps1
```

The startup message prints the active `.env` path on stderr, without showing its contents. Edit that file and restart the server to apply changes. The server waits for MCP messages on stdin. It does not open an HTTP port, and VS Code starts its own server rather than connecting to this terminal. Press Ctrl+C to stop it.

To make one live lookup from the terminal, use the included Python client instead; it starts and stops its own MCP process. Replace `YOUR_PART_NUMBER` with a part you can read:

```powershell
.\server\.venv\Scripts\python.exe .\agile_client.py . YOUR_PART_NUMBER
```

For another MCP client, see the [project MCP config](.mcp.json). Use the absolute path to that checkout's `server\.venv\Scripts\python.exe` as the command if your client doesn't resolve relative commands from the repo root, with `["-m", "agile_mcp.server"]` as its arguments and `stdio` as its transport.

## Update a test checkout

In `agile-1`, pull from GitHub and rerun the installer; don't copy source files from dev. The installer preserves that checkout's local `server\.env`.

```powershell
git pull --ff-only
.\scripts\install\install-agile-mcp-copilot-vscode.ps1
```

## Install in Claude Desktop (portable pack)

The portable runtime reads its Agile settings from one per-user file:

```
%USERPROFILE%\.agile-mcp\.env
```

The pack never contains settings or credentials. The easiest setup is to
create this file **before** installing the extension. The runtime never
overwrites an existing file.

1. Create the folder and open the file:

   ```powershell
   New-Item -ItemType Directory -Force "$env:USERPROFILE\.agile-mcp" | Out-Null
   notepad "$env:USERPROFILE\.agile-mcp\.env"
   ```

   With Explorer instead, type `%USERPROFILE%` in the address bar, create a
   `.agile-mcp` folder, and save `.env` there with **Save as type: All files**
   so Notepad doesn't add `.txt`.

2. Add your values:

   ```
   AGILE_API_URL=http://<agile-host>:<port>/CoreService/services
   AGILE_ALLOW_INSECURE_HTTP=true
   AGILE_USERNAME=<your Agile user>
   AGILE_PASSWORD=<your Agile password>
   ```

   Use `https://` and omit `AGILE_ALLOW_INSECURE_HTTP` if your Agile SOAP API
   supports HTTPS.

3. Install the extension package built with AgentPack (see the next section).
4. Fully quit Claude from the tray icon (**Quit**) and reopen it. The server
   reads the file only when it starts, so restart Claude after every edit.
5. Ask Claude: “Where is `<part-number>` used, all levels up to the
   products?” or “Use `agile_part_info` to look up part `<part-number>`.”

If the file doesn't exist, the first start creates it: from an older
`%LOCALAPPDATA%\Agile-MCP\.env` if present, otherwise from the blank
template in the extension. Don't edit the `config\.env.example` inside
Claude's extension folder; the runtime doesn't read it. To use another
path, set the `AGILE_MCP_ENV_FILE` environment variable and restart Claude.

The file is kept out of AppData because Microsoft Store apps, including
Claude Desktop, redirect AppData into a private package folder, so a file
you edit there may not be the one Claude reads. Claude's server logs are
under `%LOCALAPPDATA%\Packages\Claude_<id>\LocalCache\Local\Claude\logs`
(Store install) or `%APPDATA%\Claude\logs`. The Agile log's
`Agile MCP configuration file:` line shows the file in use.

A step-by-step version of this section is in
[docs/install-claude.html](docs/install-claude.html).

## Build AgentPack distributions

Run the PowerShell pack builder from the repository root. For the portable
pack, install the build extra in the existing Agile MCP venv first:

```powershell
.\server\.venv\Scripts\python.exe -m pip install -e ".\server[pack]"
.\scripts\install\pack\build-pack.ps1 -Transports stdio,http
```

Use `-Transports stdio` (default) or `-Transports http` to build one pack.
Portable builds require 64-bit x86 Windows and Python. An HTTP-only build
does not need the server venv or PyInstaller. `-Out` changes the output
parent directory; the default is `dist`. Rerun the same command to replace
a generated pack folder and ZIP. If the folder was edited or no longer
matches its ZIP, move both aside or choose another output directory.

| Pack directory and ZIP | Contents | Install |
| --- | --- | --- |
| `dist\pack_stdio` / `dist\pack_stdio.zip` | Skill, `mcps\stdio.json`, bundled Windows runtime, and a config template | Import the directory with `agentpack pack import`. The target does not need Python. |
| `dist\pack_http` / `dist\pack_http.zip` | Skill and `mcps\http.json` with an example URL and secret-token placeholder | Import the skill and remote MCP definition separately. The target connects to an existing MCP service. |

Both include `pack.json`, `VERSION`, and a short README. Neither includes a
local `.env`, a live Agile URL, or credentials. The portable MCP definition
uses `${packageRoot}` rather than a checkout path so AgentPack can resolve
it at install time.

In AgentPack, initialize the intended package first. Then import from the
pack directory, not the ZIP (extract the ZIP if needed):

```powershell
agentpack pack import "C:\path\to\pack_stdio" -n agile-mcp
```

Start the installed portable MCP once to create
`%USERPROFILE%\.agile-mcp\.env`, or create it in advance as described in
[Install in Claude Desktop](#install-in-claude-desktop-portable-pack). Set the [Agile connection variables](#2-configure-the-local-agile-connection)
there, then fully restart the MCP client. The runtime preserves this per-user file on
subsequent launches. If an older `%LOCALAPPDATA%\Agile-MCP\.env` exists, the first
start copies it instead of the blank template. The config is kept out of AppData
because Microsoft Store apps, including Claude Desktop, redirect AppData into a
private package folder. `AGILE_MCP_ENV_FILE` can override its path. If you're
not sure which file to edit, check the MCP client's startup logs for
`Agile MCP configuration file:`.

## Run the remote MCP

Install the Python server on a machine that can reach Agile and configure
its local `server\.env` as above. In that file set `AGILE_MCP_HTTP_TOKEN` to
a separate random token (for example, generate one locally with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Do not reuse
the upstream Agile password or put the token in a pack.

On Windows, start the HTTP backend from the server checkout:

```powershell
.\server\.venv\Scripts\python.exe -m agile_mcp.http_server
```

On Linux, install the same server package in a venv, activate it, and run
`python -m agile_mcp.http_server`.

The backend serves **Streamable HTTP** on loopback `127.0.0.1:8000` at `/mcp`.
For remote access, configure a trusted HTTPS reverse proxy on the same host
to forward `/mcp` to that backend, preserving `Authorization` and using
`127.0.0.1:8000` as the upstream `Host`. Keep the backend port private.
Requests require `Authorization: Bearer <token>`. All clients use the same
read-only Agile account configured on that server, so give the MCP token
only to users authorized to see that account's data.

The remote server also offers `agile_attachments_download`. It saves files on
the **server host**, into any existing absolute folder the caller names (or
the server's default download folder when none is named), under
the server process's Windows account. Run the server under a low-privilege
account that can write only to the folders you want remote users to use.

Set the deployed **MCP** URL in a local copy of `pack_http\mcps\http.json`,
but keep the `Authorization` placeholder intact so AgentPack imports it as
a user-supplied secret. Then import into an initialized AgentPack package:

```powershell
agentpack skill import "C:\path\to\pack_http\skills" -n agile-mcp-remote
agentpack mcp import "C:\path\to\pack_http\mcps\http.json" -n agile-mcp-remote
```

Supply the MCP token in your client at install or run time. AgentPack's
Authorization secret takes the raw token, not the `Bearer ` prefix. Do not
give client users the upstream Agile credentials.

## Manual setup

From the repository root:

```powershell
python -m venv server\.venv
.\server\.venv\Scripts\python.exe -m pip install -e .\server
if (-not (Test-Path -LiteralPath .\server\.env)) {
    Copy-Item -LiteralPath .\server\.env.example -Destination .\server\.env
}
```

## Troubleshooting

- **MCP tool missing:** Open the correct repository folder, check **MCP: List Servers** for startup errors, and confirm that the venv interpreter was created by the installer.
- **“Set AGILE_API_URL” error:** Use the approved `https://…/CoreService/services` URL; a plain HTTP login link is not a valid API URL. If the SOAP API is HTTP-only, also set `AGILE_ALLOW_INSECURE_HTTP=true`. Restart the server after editing the file.
- **“Set AGILE_USERNAME and AGILE_PASSWORD” although the file has them:** The server read the file before you saved it, or it reads a different file. Fully quit and reopen the MCP client, then check the `Agile MCP configuration file:` line in its log. For Claude Desktop, the file must be `%USERPROFILE%\.agile-mcp\.env`.
- **Access denied:** Verify the account credentials and that the Agile account can read the part and its Manufacturers table.
- **Cannot reach the endpoint:** Check network or VPN access, the service address and port, and, for HTTPS, trust for the internal CA. Do not disable TLS verification.

For credentials-free validation, rerun the installer smoke check or run the tests listed in [README.md](README.md#tests).

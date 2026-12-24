$ErrorActionPreference = 'Stop'
$repoDir = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoDir 'server\.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Agile MCP is not installed in this checkout. Run scripts\install\install-agile-mcp-copilot-vscode.ps1 first.'
}

Push-Location -LiteralPath $repoDir
try {
    & $python -X utf8 -m agile_mcp.server
    $serverExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $serverExitCode

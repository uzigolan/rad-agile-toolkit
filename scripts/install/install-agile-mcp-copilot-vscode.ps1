param(
    [string]$Python = 'python'
)

$ErrorActionPreference = 'Stop'
$repoDir = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$serverDir = Join-Path $repoDir 'server'
$venvDir = Join-Path $serverDir '.venv'
$venvPython = Join-Path $venvDir 'Scripts\python.exe'
$envFile = Join-Path $serverDir '.env'

function Assert-PythonVersion {
    param([string]$Executable)

    & $Executable -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not run Python 3.10 or newer using '$Executable'. See INSTALL.md."
    }
}

if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    if (Test-Path -LiteralPath $venvDir) {
        throw "The virtual environment exists without Scripts\python.exe. Move '$venvDir' aside and rerun."
    }
    if (-not (Get-Command -Name $Python -CommandType Application -ErrorAction SilentlyContinue)) {
        throw "Python executable '$Python' was not found. Install Python 3.10+ or use -Python with its full path."
    }
    Assert-PythonVersion $Python
    & $Python -m venv $venvDir
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create the virtual environment at '$venvDir'."
    }
}
Assert-PythonVersion $venvPython

& $venvPython -m pip --disable-pip-version-check install -e $serverDir
if ($LASTEXITCODE -ne 0) {
    throw 'Could not install the Agile MCP package. See the pip error above.'
}

if (Test-Path -LiteralPath $envFile -PathType Leaf) {
    Write-Host 'Keeping existing server\.env.'
} else {
    [System.IO.File]::Copy((Join-Path $serverDir '.env.example'), $envFile)
    Write-Host 'Created server\.env from the example.'
}

Push-Location -LiteralPath $repoDir
try {
    @'
import sys
from agile_client import AgileMCP

with AgileMCP(".", python=sys.executable) as client:
    if not any(tool["name"] == "agile_part_info" for tool in client.tools()):
        raise SystemExit("Expected agile_part_info in the MCP tool list.")
'@ | & $venvPython -X utf8 -
    if ($LASTEXITCODE -ne 0) {
        throw 'Agile MCP did not pass the local stdio smoke test.'
    }
} finally {
    Pop-Location
}

Write-Host 'Agile MCP started over stdio and exposed agile_part_info. No live Agile request was made.'
Write-Host 'Next: complete server\.env, open this repository folder in VS Code, and start agile-mcp from MCP: List Servers.'
Write-Host 'See INSTALL.md for the first live lookup and troubleshooting.'

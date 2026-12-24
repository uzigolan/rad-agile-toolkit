param(
    [ValidateSet('stdio', 'http')]
    [string[]]$Transports = @('stdio'),
    [string]$Out
)

$ErrorActionPreference = 'Stop'
$repoDir = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\..')).Path
$python = Join-Path $repoDir 'server\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    if ($Transports -contains 'stdio') {
        throw 'Install the Agile MCP and its [pack] dependencies first. See INSTALL.md.'
    }
    $python = 'python'
}

$builder = Join-Path $repoDir 'scripts\build_pack.py'
$buildArgs = @($builder, '--transports', ($Transports -join ',').ToLowerInvariant())
if ($Out) { $buildArgs += @('--out', $Out) }
& $python @buildArgs
if ($LASTEXITCODE -ne 0) { throw 'Agile pack build failed.' }

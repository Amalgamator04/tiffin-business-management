$ErrorActionPreference = 'Stop'

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$frontendDirectory = Join-Path $repositoryRoot 'frontend'

if (-not (Test-Path (Join-Path $frontendDirectory 'node_modules'))) {
    throw 'Frontend dependencies not found. Run npm --prefix frontend install first.'
}

Set-Location $frontendDirectory
npm run dev -- --host 127.0.0.1
exit $LASTEXITCODE

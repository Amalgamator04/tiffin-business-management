$ErrorActionPreference = 'Stop'

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendDirectory = Join-Path $repositoryRoot 'backend'
$python = Join-Path $backendDirectory '.venv\Scripts\python.exe'
$environmentFile = Join-Path $repositoryRoot '.env'

if (-not (Test-Path $environmentFile)) {
    throw 'Create the repository-root .env file from .env.example before starting Django.'
}
if (-not (Test-Path $python)) {
    throw 'Backend virtual environment not found. Follow the dependency installation steps in README.md.'
}

Set-Location $backendDirectory
& $python manage.py runserver 127.0.0.1:8000
exit $LASTEXITCODE

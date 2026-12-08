param(
    [ValidateRange(1, 3650)]
    [int]$Days = 90,
    [ValidateRange(1, 1000)]
    [int]$Customers = 30
)

$ErrorActionPreference = 'Stop'

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendDirectory = Join-Path $repositoryRoot 'backend'
$python = Join-Path $backendDirectory '.venv\Scripts\python.exe'
$environmentFile = Join-Path $repositoryRoot '.env'

if (-not (Test-Path $environmentFile)) {
    throw 'Create the repository-root .env file from .env.example before generating demo data.'
}
if (-not (Test-Path $python)) {
    throw 'Backend virtual environment not found. Follow the dependency installation steps in README.md.'
}

Set-Location $backendDirectory
& $python manage.py seed_demo_data --days $Days --customers $Customers
exit $LASTEXITCODE

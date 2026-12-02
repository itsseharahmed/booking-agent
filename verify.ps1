# Local replacement for the removed GitHub Actions CI workflow.
# Runs the same checks the pipeline used to run, in the same order.
# Usage from the repository root:  .\verify.ps1

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$failures = @()

function Invoke-Check {
    param(
        [string]$Name,
        [string]$WorkingDirectory,
        [string]$Command
    )

    Write-Host ""
    Write-Host "=== $Name ===" -ForegroundColor Cyan

    $logDir = Join-Path $root "logs"
    if (-not (Test-Path $logDir)) {
        New-Item -ItemType Directory -Path $logDir | Out-Null
    }

    $logFile = Join-Path $logDir ("{0}.log" -f ($Name -replace '\s+', '-'))

    Push-Location $WorkingDirectory
    try {
        # capture stdout and stderr; native exit code decides pass/fail
        Invoke-Expression "$Command 2>&1" | Tee-Object -FilePath $logFile

        if ($LASTEXITCODE -ne 0) {
            throw "exit code $LASTEXITCODE (see $logFile)"
        }

        Write-Host "PASS: $Name" -ForegroundColor Green
    }
    catch {
        Write-Host "FAIL: $Name -- $_" -ForegroundColor Red
        Write-Host "--- last 40 lines of $logFile ---" -ForegroundColor Yellow
        if (Test-Path $logFile) {
            Get-Content $logFile -Tail 40 | ForEach-Object { Write-Host $_ }
        }
        $script:failures += $Name
    }
    finally {
        Pop-Location
    }
}

function Initialize-TestDatabase {
    param(
        [string]$WorkingDirectory,
        [string]$Python
    )

    Write-Host ""
    Write-Host "=== migrate test database ===" -ForegroundColor Cyan

    Push-Location $WorkingDirectory
    $original = $env:DATABASE_URL

    try {
        # TEST_DATABASE_URL lives in .env, which only Python reads
        $testUrl = & $Python -c "import optometry.core.config, os; print(os.environ.get('TEST_DATABASE_URL', ''))"

        if (-not $testUrl) {
            throw "TEST_DATABASE_URL is not set in .env"
        }

        $env:DATABASE_URL = $testUrl

        & $Python -m alembic upgrade head

        if ($LASTEXITCODE -ne 0) {
            throw "alembic upgrade failed (exit code $LASTEXITCODE)"
        }

        Write-Host "PASS: test database migrated" -ForegroundColor Green
    }
    catch {
        Write-Host "FAIL: test database migration -- $_" -ForegroundColor Red
        $script:failures += "test database migration"
    }
    finally {
        # never leak the test URL into the rest of the run
        if ($null -eq $original) {
            Remove-Item Env:\DATABASE_URL -ErrorAction SilentlyContinue
        }
        else {
            $env:DATABASE_URL = $original
        }

        Pop-Location
    }
}

$apiDir = Join-Path $root "apps\api"
$webDir = Join-Path $root "apps\web"
$python = Join-Path $apiDir ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "Backend virtual environment not found at $python" -ForegroundColor Red
    Write-Host "Create it first:  cd apps\api; python -m venv .venv" -ForegroundColor Yellow
    exit 1
}

# Backend checks
# Backend checks
Initialize-TestDatabase -WorkingDirectory $apiDir -Python $python

Invoke-Check -Name "backend tests"      -WorkingDirectory $apiDir -Command "& '$python' -m pytest -q"
Invoke-Check -Name "backend lint"       -WorkingDirectory $apiDir -Command "& '$python' -m ruff check ."
Invoke-Check -Name "backend format"     -WorkingDirectory $apiDir -Command "& '$python' -m ruff format --check ."
Invoke-Check -Name "backend types"      -WorkingDirectory $apiDir -Command "& '$python' -m mypy src"

# Frontend checks
Invoke-Check -Name "frontend tests"     -WorkingDirectory $webDir -Command "npm run test"
Invoke-Check -Name "frontend types"     -WorkingDirectory $webDir -Command "npm run typecheck"
Invoke-Check -Name "frontend lint"      -WorkingDirectory $webDir -Command "npm run lint"
Invoke-Check -Name "frontend build"     -WorkingDirectory $webDir -Command "npm run build"

Write-Host ""
if ($failures.Count -gt 0) {
    Write-Host "FAILED checks: $($failures -join ', ')" -ForegroundColor Red
    exit 1
}

Write-Host "All checks passed." -ForegroundColor Green
exit 0
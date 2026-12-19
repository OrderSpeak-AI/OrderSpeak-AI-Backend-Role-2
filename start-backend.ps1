$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"
if (!(Test-Path $python)) {
    python -m venv backend\.venv
    if (!(Test-Path $python)) { py -3 -m venv backend\.venv }
}
if (!(Test-Path $python)) { throw "Python was not found. Install Python 3.11+ and retry." }
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
& $python -m pip install -r backend\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Backend dependencies could not be installed." }
& $python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000

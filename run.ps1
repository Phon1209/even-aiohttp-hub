# Windows launcher: finds Python and runs run.py (all the logic is in run.py).
# Usage: .\run.ps1 [--sim] [--preflight] [--simulator] [--no-glasses] ...   (python run.py --help)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
if (Get-Command python -ErrorAction SilentlyContinue) {
    & python "$here\run.py" @args
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 "$here\run.py" @args
} else {
    Write-Error 'Python 3.10+ not found. Install it from https://www.python.org/downloads/ (tick "Add to PATH").'
    exit 1
}
exit $LASTEXITCODE

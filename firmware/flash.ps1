# Windows: flash a device.   .\flash.ps1 clicker | receiver | remote   [--port COM7] [--monitor] [--list]
$ErrorActionPreference = 'Stop'
if (Get-Command python -ErrorAction SilentlyContinue) {
    & python "$PSScriptRoot\flash.py" @args
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 "$PSScriptRoot\flash.py" @args
} else {
    Write-Error 'Python 3 not found. Install it from https://www.python.org/downloads/'
    exit 1
}
exit $LASTEXITCODE

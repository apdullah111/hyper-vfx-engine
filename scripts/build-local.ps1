# Build the exe on a Windows machine, outside CI.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
python -m pip install --upgrade pip
python -m pip install -r requirements-build.txt
powershell -NoProfile -File (Join-Path $PSScriptRoot 'fetch-wrappers.ps1')
python -m pytest -q
pyinstaller --noconfirm hypervfx.spec
Write-Host "Built: $root\dist\HYPER-VFX-ENGINE.exe"

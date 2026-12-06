$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

python -m PyInstaller --noconfirm --clean anastruct_builder.spec

$inno = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if ($null -ne $inno) {
    & $inno.Source "scripts\anaStruct-Builder.iss"
} else {
    Write-Host "PyInstaller build complete. Inno Setup was not found; the executable is in dist."
}

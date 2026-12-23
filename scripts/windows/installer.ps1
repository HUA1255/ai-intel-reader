#requires -Version 7.3
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Join-Path $PSScriptRoot '../..')
node --test tests/macos/connection.test.cjs
python scripts/desktop/backend.py
& ./scripts/windows/build-folo.ps1 -ServiceUrl 'https://reader.invalid' -WebOnly
if (Test-Path -LiteralPath dist/Windows) {
    Rename-Item -LiteralPath dist/Windows -NewName ("previous-Windows-" + [guid]::NewGuid().ToString('N'))
}
python scripts/desktop/assemble.py
$env:READER_TEST_BINARY = (Resolve-Path 'dist/Windows/AI Intel Reader.exe').Path
node tests/macos/bundle.cjs
node tests/macos/smoke.cjs
$version = (Get-Content macos/package.json -Raw | ConvertFrom-Json).version
$iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6/ISCC.exe'
& $iscc /Q "/DVersion=$version" scripts/windows/reader.iss

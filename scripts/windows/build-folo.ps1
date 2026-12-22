#requires -Version 7.3
[CmdletBinding()]
param(
    [uri]$ServiceUrl = 'http://127.0.0.1:18000',
    [switch]$Baseline,
    [switch]$SkipInstall,
    [string]$FoloZip,
    [string]$ElectronZip
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if ($Baseline) { $ServiceUrl = 'http://127.0.0.1:38537' }
if ($ServiceUrl.Scheme -notin 'http','https' -or $ServiceUrl.UserInfo -or $ServiceUrl.PathAndQuery -ne '/' -or $ServiceUrl.Fragment) {
    throw 'ServiceUrl 必须是 HTTP(S) 服务根地址，不能含凭据或参数'
}
if ($FoloZip) { $FoloZip = (Resolve-Path -LiteralPath $FoloZip).Path }
if ($ElectronZip) { $ElectronZip = (Resolve-Path -LiteralPath $ElectronZip).Path }

$previous = @{}
foreach ($name in 'VITE_API_URL','VITE_WEB_URL','VITE_FOLO_BASELINE','WEB_BUILD','NODE_OPTIONS') {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name)
}
Push-Location $root
try {
    python tests/client/test_folo_import.py
    Set-Location client
    if (!$SkipInstall) {
        if ($FoloZip) { python restore_icons.py $FoloZip } else { python restore_icons.py }
        $pnpm = '.generated/tools/node_modules/@pnpm/exe.win32-x64/pnpm.exe'
        if (!(Test-Path -LiteralPath $pnpm)) {
            npm install --prefix .generated/tools --ignore-scripts --no-audit --no-fund pnpm@12.5.1
        }
        & $pnpm install --frozen-lockfile --ignore-scripts --filter 'Folo...' --filter './apps/desktop/layer/*...' --filter '@follow/monorepo'
        if ($ElectronZip) {
            $archiveName = 'electron-v44.4.3-win32-x64.zip'
            $expected = (Get-Content node_modules/electron/checksums.json -Raw | ConvertFrom-Json).$archiveName
            if ((Get-FileHash -LiteralPath $ElectronZip).Hash -ne $expected) { throw 'Electron ZIP 校验失败' }
            New-Item -ItemType Directory -Force node_modules/electron/dist | Out-Null
            tar.exe -xf $ElectronZip -C node_modules/electron/dist
            'electron.exe' | Set-Content node_modules/electron/path.txt -NoNewline -Encoding ascii
        } else {
            node node_modules/electron/install.js
        }
    }
    $env:VITE_API_URL = $env:VITE_WEB_URL = $ServiceUrl.GetLeftPart('Authority')
    $env:VITE_FOLO_BASELINE = if ($Baseline) { '1' } else { '0' }
    $env:NODE_OPTIONS = '--max-old-space-size=8192'
    Set-Location packages/readability
    & ../../node_modules/.bin/tsdown.cmd
    Set-Location ../../apps/desktop
    & ../../node_modules/.bin/tsc.cmd -p layer/main
    $env:WEB_BUILD = '1'
    & ../../node_modules/.bin/vite.cmd build --emptyOutDir
    $env:WEB_BUILD = $null
    & ../../node_modules/.bin/electron-vite.cmd build

    Set-Location $root
    git archive --format=zip --output=client/apps/desktop/out/web/folo-source.zip HEAD -- client scripts/windows/build-folo.ps1 tests/client
    if ($Baseline) { node tests/client/baseline.mjs }
} finally {
    Pop-Location
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name])
    }
}

# 一键构建：清理 → 编译 → 测试 → 打包。任一步失败立即中止。
# 用法：powershell -ExecutionPolicy Bypass -File scripts/build.ps1 [-SkipTests]
param([switch]$SkipTests)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$artifacts = Join-Path $root 'artifacts'
$python = $env:IMPACT_PYTHON
if (-not $python) { $python = Join-Path $root '.venv\Scripts\python.exe' }
if (-not (Test-Path $python)) { $python = 'python' }

$package = Get-Content (Join-Path $frontend 'package.json') -Raw | ConvertFrom-Json
$version = $package.version
$results = [System.Collections.Generic.List[object]]::new()

function Invoke-Step {
    param([string]$Name, [scriptblock]$Action)
    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    & $Action
    if ($LASTEXITCODE -ne 0 -and $null -ne $LASTEXITCODE) {
        throw "构建步骤 [$Name] 失败（退出码 $LASTEXITCODE），已中止。"
    }
    $watch.Stop()
    $results.Add([pscustomobject]@{ 步骤 = $Name; 耗时秒 = [math]::Round($watch.Elapsed.TotalSeconds, 1) })
    Write-Host ("[OK] {0} 用时 {1:N1}s" -f $Name, $watch.Elapsed.TotalSeconds)
}

Invoke-Step 'clean' {
    foreach ($path in @(
        (Join-Path $frontend 'dist'),
        (Join-Path $backend '.pytest_cache'),
        $artifacts,
        (Join-Path $root 'tmp')
    )) {
        if (Test-Path $path) { Remove-Item $path -Recurse -Force }
    }
    Get-ChildItem $backend -Directory -Filter '__pycache__' -Recurse -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $artifacts | Out-Null
}

Invoke-Step 'compile' {
    Push-Location $backend
    & $python -m compileall -q app
    Pop-Location
    Push-Location $frontend
    & npx.cmd vue-tsc --noEmit
    Pop-Location
}

if (-not $SkipTests) {
    Invoke-Step 'test' {
        Push-Location $backend
        & $python -m pytest -q
        Pop-Location
        Push-Location $frontend
        & npm.cmd run test -- --run
        Pop-Location
    }
}

Invoke-Step 'package' {
    Push-Location $frontend
    & npm.cmd run build
    Pop-Location
    $staging = Join-Path $root 'tmp\package'
    New-Item -ItemType Directory -Force -Path $staging | Out-Null
    Copy-Item (Join-Path $frontend 'dist') (Join-Path $staging 'frontend-dist') -Recurse -Force
    Copy-Item (Join-Path $backend 'app') (Join-Path $staging 'backend-app') -Recurse -Force
    Copy-Item (Join-Path $backend 'requirements.lock') $staging -Force
    Copy-Item (Join-Path $root 'README.md') $staging -Force
    $zip = Join-Path $artifacts "impacttrace-$version.zip"
    if (Test-Path $zip) { Remove-Item $zip -Force }
    Compress-Archive -Path (Join-Path $staging '*') -DestinationPath $zip
    $size = [math]::Round((Get-Item $zip).Length / 1KB, 1)
    Write-Host "产物：$zip（$size KB）"
}

$results | Format-Table -AutoSize | Out-String | Write-Host
Write-Host ("构建完成：version={0}" -f $version)

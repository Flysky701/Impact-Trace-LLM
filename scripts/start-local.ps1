param([ValidateRange(1, 65535)][int]$Port = 8765)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$workspace = Split-Path -Parent $PSScriptRoot
$pythonExecutable = Join-Path $workspace '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonExecutable -PathType Leaf)) {
    throw "找不到虚拟环境中的 Python（$pythonExecutable）。请先按 docs/local-development.md 创建 .venv 并安装依赖。"
}
if (-not (Test-Path -LiteralPath (Join-Path $workspace 'frontend/dist/index.html') -PathType Leaf)) {
    throw '缺少前端构建产物，请先在 frontend 目录运行 npm ci 和 npm run build。'
}

$bindAddress = '127.0.0.1'
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Parse($bindAddress), $Port)
try {
    $listener.ExclusiveAddressUse = $true
    $listener.Start()
} catch [System.Net.Sockets.SocketException] {
    throw "无法监听 ${bindAddress}:$Port，端口已被占用或无法绑定。请释放端口或通过 -Port 指定其他端口。"
} finally {
    $listener.Stop()
}

$previousMode = $env:IMPACT_MODE
$previousRoots = $env:IMPACT_REPOSITORY_ROOTS
Push-Location (Join-Path $workspace 'backend')
try {
    $env:IMPACT_MODE = 'local'
    # 沿用后端的环境变量和 .env 优先级，始终保留 data/local。用 JSON 传递含中文的路径。
    $rootsJson = & $pythonExecutable -c @'
import json
import os
from app.config import ROOT, Settings

local = (ROOT / 'data' / 'local').resolve()
roots = Settings.from_env().repository_roots
local.mkdir(parents=True, exist_ok=True)
paths = dict.fromkeys((local, *roots))
print(json.dumps(os.pathsep.join(map(str, paths))))
'@
    if ($LASTEXITCODE -ne 0) { throw '读取本地配置失败，请检查环境变量和 .env。' }
    $env:IMPACT_REPOSITORY_ROOTS = ConvertFrom-Json -InputObject $rootsJson

    & $pythonExecutable -m app.bootstrap
    if ($LASTEXITCODE -ne 0) { throw '本地演示账号初始化失败。' }

    Write-Host "正在启动本地服务。待 Uvicorn 开始监听后访问 http://${bindAddress}:$Port，按 Ctrl+C 停止。"
    & $pythonExecutable -m uvicorn app.main:create_app --factory --host $bindAddress --port $Port
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        [Console]::Error.WriteLine("Uvicorn 启动或运行失败，退出码为 $exitCode。")
        exit $exitCode
    }
} finally {
    $env:IMPACT_MODE = $previousMode
    $env:IMPACT_REPOSITORY_ROOTS = $previousRoots
    Pop-Location
}

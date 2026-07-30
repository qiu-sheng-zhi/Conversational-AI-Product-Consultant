$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$BundledPython = "C:\Users\86158\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$Python = if (Get-Command python -ErrorAction SilentlyContinue) {
    "python"
} elseif (Test-Path -LiteralPath $BundledPython) {
    $BundledPython
} else {
    throw "未找到 Python 3.11+，请先安装 Python。"
}

if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    & $Python -m venv .venv
}

$VenvPython = ".venv\Scripts\python.exe"
& $VenvPython -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple setuptools wheel
& $VenvPython -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple --prefer-binary --no-build-isolation -e ".[dev]"
& $VenvPython -m pytest -q

Write-Host "安装和测试完成。启动命令：.venv\Scripts\python.exe -m uvicorn app.main:app --reload" -ForegroundColor Green


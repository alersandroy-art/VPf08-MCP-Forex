# Скрипт создания и настройки виртуального окружения проекта Forex MCP
param(
    [switch]$SkipInstall  # Пропустить установку зависимостей (только создать/активировать venv)
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$VenvPath = Join-Path $ProjectRoot ".venv"
$Python = Join-Path $VenvPath "Scripts\python.exe"
$Activate = Join-Path $VenvPath "Scripts\Activate.ps1"

Write-Host "==> Forex MCP: настройка виртуального окружения" -ForegroundColor Cyan

# Создать .venv, если ещё не существует
if (-not (Test-Path $VenvPath)) {
    Write-Host "Создание .venv ..." -ForegroundColor Yellow
    python -m venv $VenvPath
} else {
    Write-Host ".venv уже существует" -ForegroundColor Green
}

# Установить зависимости из корневого requirements.txt
if (-not $SkipInstall) {
    Write-Host "Установка зависимостей ..." -ForegroundColor Yellow
    $env:PIP_NO_PROXY = "*"  # Обход ошибки SOCKS proxy на Windows
    & $Python -m pip install --upgrade pip
    & $Python -m pip install -r (Join-Path $ProjectRoot "requirements.txt")
}

# Активировать окружение в текущей сессии PowerShell
if (Test-Path $Activate) {
    Write-Host "Активация .venv ..." -ForegroundColor Yellow
    . $Activate
}

Write-Host ""
Write-Host "Готово. Виртуальное окружение активно в этой сессии." -ForegroundColor Green
Write-Host "Python: $( & $Python --version )"
Write-Host "Путь:   $Python"
Write-Host ""
Write-Host "В Cursor новые терминалы активируют .venv автоматически (.vscode/settings.json)" -ForegroundColor DarkGray

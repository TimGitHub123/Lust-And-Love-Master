param(
    [int]$Port = 0,
    [string]$Subdomain = ""
)

$ErrorActionPreference = "Stop"

# Очищаем прокси-переменные для локального адреса, чтобы VPN/прокси не мешали
$env:NO_PROXY = "127.0.0.1,localhost"

# Подхватываем PORT, TUNA_SUBDOMAIN и TUNA_API_KEY из .env в корне проекта
$envFile = Join-Path $PSScriptRoot "..\.env"
$envPort = 0
$envSubdomain = ""
if (Test-Path $envFile) {
    foreach ($rawLine in Get-Content -Path $envFile -Encoding UTF8) {
        $line = $rawLine.Trim()
        if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) {
            continue
        }
        $parts = $line.Split("=", 2)
        $k = $parts[0].Trim()
        $v = $parts[1].Trim().Trim('"').Trim("'")
        if ($k -eq "PORT" -and $v -match "^\d+$") {
            $envPort = [int]$v
        } elseif ($k -eq "TUNA_SUBDOMAIN" -and $v) {
            $envSubdomain = $v
        } elseif ($k -eq "TUNA_API_KEY" -and $v -and -not $env:TUNA_API_KEY) {
            $env:TUNA_API_KEY = $v
        }
    }
}

if ($Port -le 0) {
    $Port = if ($envPort -gt 0) { $envPort } else { 8000 }
}
if (-not $Subdomain) {
    $Subdomain = $envSubdomain
}

# Нормализуем поддомен: если передали полный адрес со схемой или доменом, берём только имя поддомена
$Subdomain = $Subdomain.Trim()
$Subdomain = $Subdomain -replace '^[a-zA-Z]+://', ''
$Subdomain = ($Subdomain -split '/')[0]
if ($Subdomain.Contains('.')) {
    $Subdomain = ($Subdomain -split '\.')[0]
}
$Subdomain = $Subdomain.Trim().ToLowerInvariant()

# Ищем tuna в PATH или в локальной папке tools\tuna.exe
$tunaCmd = Get-Command tuna -ErrorAction SilentlyContinue
$localExe = Join-Path $PSScriptRoot "..\tools\tuna.exe"

if ($tunaCmd) {
    $tunaBin = $tunaCmd.Source
} elseif (Test-Path $localExe) {
    $tunaBin = (Resolve-Path $localExe).Path
} else {
    Write-Host "Утилита tuna не найдена." -ForegroundColor Yellow
    Write-Host "Установите её одной командой в PowerShell:" -ForegroundColor Cyan
    Write-Host "  winget install --id yuccastream.tuna" -ForegroundColor White
    Write-Host ""
    Write-Host "Или скачайте архив с https://releases.tuna.am/tuna/latest/tuna_windows_amd64.zip" -ForegroundColor Gray
    Write-Host "и распакуйте tuna.exe в папку: tools\tuna.exe" -ForegroundColor Gray
    exit 1
}

# Если задан TUNA_API_KEY (из .env или окружения), пропускаем whoami/login и работаем напрямую по ключу
if ($env:TUNA_API_KEY) {
    Write-Host "Используется TUNA_API_KEY из .env / окружения (вход через браузер не требуется)." -ForegroundColor Green
} else {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $whoamiOut = & $tunaBin whoami 2>&1
    $whoamiExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap

    if ($whoamiExit -ne 0) {
        $whoamiTxt = ($whoamiOut | Out-String)
        if ($whoamiTxt -match "Timeout|deadline exceeded|connection|dial tcp|EOF") {
            Write-Host "Предупреждение: api.tuna.am долго отвечает (возможно, мешает VPN/прокси). Пробуем поднять туннель напрямую..." -ForegroundColor Yellow
        } else {
            Write-Host "Требуется один раз войти в аккаунт Tuna (откроется браузер) или задать TUNA_API_KEY в .env..." -ForegroundColor Cyan
            & $tunaBin login
            if ($LASTEXITCODE -ne 0) {
                Write-Host "Авторизация в Tuna не завершена." -ForegroundColor Red
                exit 1
            }
        }
    }
}

# Проверяем, запущен ли локальный сервер приложения
$localUrl = "http://127.0.0.1:$Port"
try {
    $resp = Invoke-WebRequest -Uri "$localUrl/api/health" -Method GET -TimeoutSec 3 -UseBasicParsing -ErrorAction Stop
    Write-Host "Локальный сервер отвечает ($localUrl)." -ForegroundColor Green
} catch {
    Write-Host "Внимание: локальный сервер $localUrl сейчас не отвечает." -ForegroundColor Yellow
    Write-Host "Ожидайте запуска python run.py в первом окне PowerShell." -ForegroundColor Yellow
    Write-Host ""
}

Write-Host "Запускаем быстрый HTTPS-туннель Tuna к $localUrl..." -ForegroundColor Cyan
Write-Host "Откройте выданную https://... ссылку в Safari на iPhone (работает без VPN)." -ForegroundColor Green
Write-Host "Чтобы закрыть доступ, нажмите Ctrl+C." -ForegroundColor Gray
Write-Host ""

$tunaArgs = @("http", "127.0.0.1:$Port")
if ($Subdomain) {
    $tunaArgs += "--subdomain=$Subdomain"
}
if ($env:TUNA_API_KEY) {
    $tunaArgs += "--api-key=$($env:TUNA_API_KEY)"
}

& $tunaBin @tunaArgs

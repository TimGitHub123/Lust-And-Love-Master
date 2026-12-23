param(
    [int]$Port = 8000,
    [ValidateSet("http2", "quic", "auto")]
    [string]$Protocol = "http2"
)

$ErrorActionPreference = "Stop"

# Поиск cloudflared в PATH или в локальной папке tools\cloudflared.exe
$cfCmd = Get-Command cloudflared -ErrorAction SilentlyContinue
$localExe = Join-Path $PSScriptRoot "..\tools\cloudflared.exe"

if ($cfCmd) {
    $cfBin = $cfCmd.Source
} elseif (Test-Path $localExe) {
    $cfBin = (Resolve-Path $localExe).Path
} else {
    Write-Host "Утилита cloudflared не найдена." -ForegroundColor Yellow
    Write-Host "Установите её одной командой в PowerShell:" -ForegroundColor Cyan
    Write-Host "  winget install --id Cloudflare.cloudflared" -ForegroundColor White
    Write-Host ""
    Write-Host "Или скачайте cloudflared-windows-amd64.exe вручную с GitHub Releases" -ForegroundColor Gray
    Write-Host "и сохраните как: tools\cloudflared.exe" -ForegroundColor Gray
    exit 1
}

$localUrl = "http://127.0.0.1:$Port"
try {
    $resp = Invoke-WebRequest -Uri "$localUrl/api/health" -Method GET -TimeoutSec 3 -UseBasicParsing -ErrorAction Stop
    Write-Host "Локальный сервер отвечает ($localUrl)." -ForegroundColor Green
} catch {
    Write-Host "Внимание: локальный сервер $localUrl сейчас не отвечает." -ForegroundColor Yellow
    Write-Host "Сначала запустите приложение в другом окне PowerShell: python run.py" -ForegroundColor Yellow
    Write-Host ""
}

Write-Host "Запускаем защищённый HTTPS-туннель Cloudflare к $localUrl (протокол: $Protocol)..." -ForegroundColor Cyan
Write-Host "Через пару секунд ниже появится ссылка вида https://....trycloudflare.com" -ForegroundColor Green
Write-Host "Откройте её в Safari на iPhone. Чтобы выключить доступ, нажмите Ctrl+C." -ForegroundColor Gray
Write-Host ""

& $cfBin tunnel --url $localUrl --protocol $Protocol

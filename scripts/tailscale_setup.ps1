param(
    [int]$Port = 8000,
    [switch]$Stop
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) {
    Write-Error "Tailscale не найден. Установите его с https://tailscale.com/download и войдите в аккаунт."
    exit 1
}

if ($Stop) {
    Write-Host "Отключаем публикацию Tailscale Serve..."
    tailscale serve reset
    Write-Host "Готово: доступ из сети Tailscale отключён."
    exit 0
}

Write-Host "Проверяем статус Tailscale..."
$statusJson = tailscale status --json | ConvertFrom-Json
if ($statusJson.BackendState -ne "Running") {
    Write-Error "Tailscale не запущен или не авторизован. Откройте приложение Tailscale и войдите."
    exit 1
}

$dnsName = $statusJson.Self.DNSName.TrimEnd(".")

Write-Host "Публикуем http://127.0.0.1:$Port ТОЛЬКО внутри вашей приватной сети Tailscale (HTTPS)..."
tailscale serve --bg "http://127.0.0.1:$Port"

Write-Host ""
Write-Host "Готово! Приложение доступно ТОЛЬКО с ваших устройств Tailscale по адресу:" -ForegroundColor Green
Write-Host "  https://$dnsName" -ForegroundColor Cyan
Write-Host ""
Write-Host "Проверить статус: tailscale serve status"
Write-Host "Отключить доступ: .\scripts\tailscale_setup.ps1 -Stop"

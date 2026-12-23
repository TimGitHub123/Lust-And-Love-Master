#!/usr/bin/env bash
set -euo pipefail

PORT="${PORT:-8000}"

if ! command -v tailscale >/dev/null 2>&1; then
  echo "Ошибка: Tailscale не установлен. Скачайте его с https://tailscale.com/download" >&2
  exit 1
fi

if [[ "${1:-}" == "--stop" ]]; then
  echo "Отключаем публикацию Tailscale Serve..."
  tailscale serve reset
  echo "Готово: доступ из сети Tailscale отключён."
  exit 0
fi

echo "Публикуем http://127.0.0.1:${PORT} ТОЛЬКО внутри вашей приватной сети Tailscale (HTTPS)..."
tailscale serve --bg "http://127.0.0.1:${PORT}"

DNS_NAME="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
echo ""
echo "Готово! Приложение доступно ТОЛЬКО с ваших устройств Tailscale по адресу:"
echo "  https://${DNS_NAME}"
echo ""
echo "Проверить статус: tailscale serve status"
echo "Отключить доступ: ./scripts/tailscale_setup.sh --stop"

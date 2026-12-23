import errno
import os
import socket
import sys

import uvicorn

from backend.config import settings


def main() -> int:
    host, port = settings.host, settings.port
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    address = f"[{host}]" if family == socket.AF_INET6 else host
    # Reserve the actual socket before importing the application or starting models.
    try:
        listener = socket.create_server((host, port), family=family)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(
                f"Адрес {address}:{port} уже занят. Проверьте, не запущен ли сервер, "
                "или задайте свободный порт в параметре PORT файла .env.",
                file=sys.stderr,
            )
        else:
            print(f"Не удалось открыть {address}:{port}. {exc}", file=sys.stderr)
        return 1

    with listener:
        bound_port = listener.getsockname()[1]
        print(f"Запуск Lust & Love Master на http://{address}:{bound_port}", flush=True)
        config = uvicorn.Config(
            "backend.main:app",
            host=host,
            port=bound_port,
            timeout_graceful_shutdown=3,
            timeout_keep_alive=5,
        )
        server = uvicorn.Server(config)
        try:
            server.run(sockets=[listener])
        except KeyboardInterrupt:
            return 0
        return 0 if server.started else 1


if __name__ == "__main__":
    result = main()
    if result:
        sys.exit(result)
    # После штатной остановки не ждём зависшие фоновые потоки.
    os._exit(0)

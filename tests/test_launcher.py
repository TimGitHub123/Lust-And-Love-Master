import os
from pathlib import Path
import socket
import subprocess
import sys

import run


def test_busy_port_exits_before_app_startup(tmp_path: Path) -> None:
    db_path = tmp_path / "unused.db"
    with socket.create_server(("127.0.0.1", 0)) as busy:
        port = str(busy.getsockname()[1])
        result = subprocess.run(
            [sys.executable, str(Path(run.__file__))],
            env=dict(
                os.environ, HOST="127.0.0.1", PORT=port, PYTHONIOENCODING="utf-8",
                DB_PATH=str(db_path), LLM_BACKEND="mock", PRELOAD_MODEL="false",
                LLAMA_AUTOSTART="false",
            ),
            capture_output=True, encoding="utf-8", timeout=15,
        )
    assert result.returncode != 0
    assert f"127.0.0.1:{port}" in result.stderr
    assert "PORT" in result.stderr and ".env" in result.stderr
    assert not db_path.exists()


def test_launcher_passes_reserved_socket_to_uvicorn(monkeypatch, capsys) -> None:
    from dataclasses import replace

    monkeypatch.setattr(run, "settings", replace(run.settings, host="127.0.0.1", port=0))

    def run_server(server, sockets):
        listener, = sockets
        assert listener.getsockname() == ("127.0.0.1", server.config.port)
        assert server.config.port > 0
        assert f"http://127.0.0.1:{server.config.port}" in capsys.readouterr().out
        server.started = True

    monkeypatch.setattr(run.uvicorn.Server, "run", run_server)
    assert run.main() == 0

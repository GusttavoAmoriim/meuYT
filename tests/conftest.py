import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="meuyt_cfg_")  # QSettings fora do seu ~/.config
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def _dados_temporarios(tmp_path, monkeypatch):
    monkeypatch.setenv("MEUYT_DADOS", str(tmp_path / "dados"))


@pytest.fixture(autouse=True)
def _sem_esperas(monkeypatch):
    """Os testes não esperam as pausas entre vídeos nem a espera antes de repetir 403."""
    from meuyt import servicos
    monkeypatch.setattr(servicos, "ESCALA_ESPERA", 0.0)


@pytest.fixture(scope="session")
def servidor_local(tmp_path_factory):
    """Serve um MP4 de 2 s gerado pelo ffmpeg em http://127.0.0.1:<porta>/teste.mp4."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg não encontrado")
    pasta = tmp_path_factory.mktemp("site")
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=15",
         "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "libx264", "-c:a", "aac",
         "-pix_fmt", "yuv420p", str(pasta / "teste.mp4")],
        check=True,
    )

    class Quieto(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = functools.partial(Quieto, directory=str(pasta))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()

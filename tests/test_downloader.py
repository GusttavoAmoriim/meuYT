import http.server
import threading
import time
from pathlib import Path

import pytest
from yt_dlp.utils import DownloadCancelled

from meuyt import downloader
from meuyt.dominio import Opcoes, classificar_erro, formatar_tamanho


def test_analisar_video_direto(servidor_local):
    titulo, itens = downloader.analisar(f"{servidor_local}/teste.mp4")
    assert titulo is None and len(itens) == 1


def test_baixar_video(servidor_local, tmp_path):
    eventos = []
    arq = downloader.baixar(f"{servidor_local}/teste.mp4", Opcoes(pasta=tmp_path),
                            lambda *e: eventos.append(e), downloader.AdaptadorYdl(), lambda: False)
    assert arq.endswith(".mp4") and (tmp_path / arq.split("/")[-1]).exists()
    progresso = [e for e in eventos if e[0] == "baixando"]
    assert progresso and " / " in progresso[0][2]


@pytest.mark.parametrize(("tamanho", "esperado"), [(0, "0 B"), (1024, "1.0 KB"), (1048576, "1.0 MB")])
def test_formatar_tamanho(tamanho, esperado):
    assert formatar_tamanho(tamanho) == esperado


def test_tamanho_desconhecido():
    assert formatar_tamanho(None) == ""


def test_baixar_audio_mp3(servidor_local, tmp_path):
    arq = downloader.baixar(f"{servidor_local}/teste.mp4", Opcoes(pasta=tmp_path, formato="audio"),
                            lambda *e: None, downloader.AdaptadorYdl(), lambda: False)
    assert arq.endswith(".mp3")


def test_cancelar(servidor_local, tmp_path):
    with pytest.raises(DownloadCancelled):
        downloader.baixar(f"{servidor_local}/teste.mp4", Opcoes(pasta=tmp_path),
                          lambda *e: None, downloader.AdaptadorYdl(), lambda: True)


def test_erro_404_vira_explicacao(servidor_local, tmp_path):
    with pytest.raises(Exception) as exc:
        downloader.baixar(f"{servidor_local}/nao_existe.mp4", Opcoes(pasta=tmp_path),
                          lambda *e: None, downloader.AdaptadorYdl(), lambda: False)
    assert classificar_erro(str(exc.value)) != "Erro não identificado (veja o detalhe)"


def test_extensao_segura_em_link_php():
    url = "https://srv.test/remote_control.php?file=video.mp4&token=abc"
    info = {"ext": "php", "formats": [{"ext": "php"}]}
    corrigido = downloader._corrigir_extensao_direta(url, info)
    assert corrigido["ext"] == "mp4"
    assert len(corrigido["id"]) == 12
    assert "?" not in corrigido["id"] and "&" not in corrigido["id"]
    assert corrigido["formats"][0]["ext"] == "mp4"


def test_link_php_reutiliza_info_analisada(monkeypatch, servidor_local, tmp_path):
    from yt_dlp import YoutubeDL as YoutubeDLOriginal

    url = "https://srv.test/remote_control.php?file=video.mp4&token=abc"
    info = {
        "id": "video",
        "title": "Video",
        "url": f"{servidor_local}/teste.mp4",
        "webpage_url": url,
        "original_url": url,
        "ext": "php",
        "extractor": "generic",
        "extractor_key": "Generic",
        "formats": [{
            "format_id": "direto",
            "url": f"{servidor_local}/teste.mp4",
            "ext": "php",
            "protocol": "http",
            "vcodec": "h264",
            "acodec": "aac",
            "width": 320,
            "height": 240,
        }],
    }
    chamadas = []

    class YdlFalso:
        def __init__(self, opcoes):
            self.real = YoutubeDLOriginal(opcoes)

        def __enter__(self):
            self.real.__enter__()
            return self

        def __exit__(self, *args):
            return self.real.__exit__(*args)

        def extract_info(self, _url, download=False):
            chamadas.append(download)
            return info.copy()

        def process_ie_result(self, dados, download=True):
            assert download
            assert dados["ext"] == "mp4"
            assert dados["formats"][0]["ext"] == "mp4"
            return self.real.process_ie_result(dados, download=download)

    monkeypatch.setattr(downloader, "YoutubeDL", YdlFalso)
    downloader.analisar(url)
    caminho = downloader.baixar(
        url, Opcoes(pasta=tmp_path), lambda *_args: None,
        downloader.AdaptadorYdl(), lambda: False,
    )
    assert caminho.endswith(".mp4") and (tmp_path / Path(caminho).name).is_file()
    assert chamadas == [False]


def test_link_php_baixa_em_intervalos_paralelos(monkeypatch, tmp_path):
    conteudo = bytes(range(256)) * (10 * 1024 * 1024 // 256)
    estado = {"ativos": 0, "max_ativos": 0}
    trava = threading.Lock()

    class ServidorFaixas(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            faixa = self.headers.get("Range", "")
            inicio, fim = (int(n) for n in faixa.removeprefix("bytes=").split("-"))
            with trava:
                estado["ativos"] += 1
                estado["max_ativos"] = max(estado["max_ativos"], estado["ativos"])
            time.sleep(0.05)
            dados = conteudo[inicio:fim + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {inicio}-{fim}/{len(conteudo)}")
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self.wfile.write(dados)
            with trava:
                estado["ativos"] -= 1

        def log_message(self, *_args):
            pass

    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ServidorFaixas)
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{servidor.server_address[1]}/remote_control.php?file=video.mp4"
    info = {"id": "original", "title": "Video", "url": url, "ext": "php"}

    class YdlFalso:
        def __init__(self, _opcoes):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def prepare_filename(self, _info):
            return str(tmp_path / "video.mp4")

        def process_ie_result(self, *_args, **_kwargs):
            raise AssertionError("deveria usar o download por intervalos")

    monkeypatch.setattr(downloader, "YoutubeDL", YdlFalso)
    downloader._guardar_info_analisada(url, info)
    try:
        caminho = downloader.baixar(
            url, Opcoes(pasta=tmp_path, conexoes=4), lambda *_args: None,
            downloader.AdaptadorYdl(), lambda: False,
        )
    finally:
        servidor.shutdown()
        servidor.server_close()
        thread.join(timeout=2)

    assert Path(caminho).read_bytes() == conteudo
    assert estado["max_ativos"] >= 2


def test_link_php_intervalos_respeitam_cancelamento():
    with pytest.raises(DownloadCancelled):
        downloader._baixar_http_fragmentado(
            None, {}, Opcoes(pasta=Path("."), conexoes=4), lambda *_args: None, lambda: True,
        )

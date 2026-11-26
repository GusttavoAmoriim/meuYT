import pytest
from yt_dlp.utils import DownloadCancelled

from meuyt import downloader
from meuyt.dominio import Opcoes, classificar_erro


def test_analisar_video_direto(servidor_local):
    titulo, itens = downloader.analisar(f"{servidor_local}/teste.mp4")
    assert titulo is None and len(itens) == 1


def test_baixar_video(servidor_local, tmp_path):
    eventos = []
    arq = downloader.baixar(f"{servidor_local}/teste.mp4", Opcoes(pasta=tmp_path),
                            lambda *e: eventos.append(e), downloader.AdaptadorYdl(), lambda: False)
    assert arq.endswith(".mp4") and (tmp_path / arq.split("/")[-1]).exists()
    assert any(e[0] == "baixando" for e in eventos)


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

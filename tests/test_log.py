import logging
from pathlib import Path

import pytest
from PyQt6.QtCore import QCoreApplication, qWarning

from meuyt import APLICATIVO, ORGANIZACAO
from meuyt import caminhos
from meuyt.logsetup import configurar_log, instalar_diagnosticos


def test_pasta_de_log_e_criada_sem_erro_nenhum():
    pasta = caminhos.pasta_logs()
    assert pasta.is_dir() and pasta.name == "logs"


def test_pasta_fica_em_appdata_da_organizacao(monkeypatch, tmp_path):
    monkeypatch.delenv("MEUYT_DADOS")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))  # no Windows seria %APPDATA%
    nome_antigo = QCoreApplication.applicationName()
    QCoreApplication.setApplicationName(APLICATIVO)  # o app real faz isso em principal()
    pasta = caminhos.pasta_logs()
    assert pasta == tmp_path / "xdg" / ORGANIZACAO / APLICATIVO / "logs" and pasta.is_dir()
    assert QCoreApplication.organizationName() == ORGANIZACAO
    QCoreApplication.setApplicationName(nome_antigo)


def test_arquivo_de_log_recebe_mensagens_e_esconde_segredos():
    configurar_log(caminhos.pasta_logs())
    log = logging.getLogger("meuyt")
    log.info("GET https://x/y?token=SEGREDO123&id=5 Cookie: sessao=abc")
    for h in log.handlers:
        h.flush()
    texto = (caminhos.pasta_logs() / "meuyt.log").read_text(encoding="utf-8")
    assert "id=5" in texto and "SEGREDO123" not in texto and "sessao=abc" not in texto


def test_mensagens_do_qt_e_faulthandler_vao_para_a_pasta_de_log():
    pasta = caminhos.pasta_logs()
    configurar_log(pasta)
    capturadas = []

    class Coleta(logging.Handler):
        def emit(self, r):
            capturadas.append(r.getMessage())

    logging.getLogger("meuyt").addHandler(Coleta())
    instalar_diagnosticos(pasta)
    qWarning("aviso-do-qt-de-teste")
    assert any("aviso-do-qt-de-teste" in m for m in capturadas)
    assert (pasta / "faulthandler.log").exists()
    import faulthandler
    assert faulthandler.is_enabled()


def test_botao_abrir_pasta_de_logs_chama_openurl_com_a_pasta(qtbot, monkeypatch):
    from meuyt.janela import JanelaPrincipal
    from meuyt.servicos import (ServicoAnalise, ServicoAtualizacao, ServicoConversao,
                                ServicoDeteccao, ServicoDownload)
    abertas = []

    class FalsoDesktop:
        @staticmethod
        def openUrl(url):
            abertas.append(url.toLocalFile())
            return True

    monkeypatch.setattr(caminhos, "QDesktopServices", FalsoDesktop)
    j = JanelaPrincipal(ServicoAnalise(), ServicoDownload(), ServicoAtualizacao(),
                        configurar_log(caminhos.pasta_logs()), ServicoConversao(), ServicoDeteccao())
    qtbot.addWidget(j)
    j.bt_abrir_logs.click()
    assert abertas == [str(caminhos.pasta_logs())]
    assert Path(abertas[0]).is_dir()


def test_ip_e_ids_do_googlevideo_sao_ocultados():
    from meuyt.relatorio import ocultar_sensiveis
    url = ("https://rr2---sn-x.googlevideo.com/videoplayback?expire=1&ei=abc&ip=2804%3A14d%3A8c83&id=o-AB&itag=140"
           "&bui=XYZ&spc=QQQ&vprv=1&sig=SEGREDO&lsparams=cps&lsig=APaTxx%3D")
    saida = ocultar_sensiveis(url)
    for segredo in ("2804", "abc", "XYZ", "QQQ", "SEGREDO", "APaTxx"):
        assert segredo not in saida
    assert "itag=140" in saida and "id=o-AB" in saida


def test_ruido_de_travamento_de_arquivo_nao_vai_para_o_log(caplog):
    import logging
    from meuyt.downloader import AdaptadorYdl
    with caplog.at_level(logging.DEBUG, logger="meuyt"):
        AdaptadorYdl().debug("File locking is not supported. Proceeding without locking")
        AdaptadorYdl().debug("[debug] ffmpeg command line: x")
    assert [r.getMessage() for r in caplog.records] == ["yt-dlp: ffmpeg command line: x"]

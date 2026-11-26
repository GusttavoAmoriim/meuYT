"""Composição das peças: QApplication, log, serviços e janela."""

from __future__ import annotations

import logging
import sys
import threading
import traceback

from PyQt6.QtWidgets import QApplication, QMessageBox

from . import APLICATIVO, ORGANIZACAO, VERSAO
from .ambiente import coletar_ambiente
from .caminhos import pasta_logs
from .logsetup import configurar_log, instalar_diagnosticos
from .servicos import (ServicoAnalise, ServicoAtualizacao, ServicoConversao, ServicoDeteccao,
                       ServicoDownload)

log = logging.getLogger("meuyt")


def instalar_excepthook() -> None:
    """Exceção não tratada vira log + aviso, e o app continua aberto."""

    def tratar(tipo, valor, tb) -> None:
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        log.critical("Exceção não tratada:\n%s", texto)
        caixa = QMessageBox(QMessageBox.Icon.Critical, "Erro inesperado",
                            f"{tipo.__name__}: {valor}\n\nO detalhe foi gravado no log:\n{pasta_logs()}")
        caixa.setDetailedText(texto)
        caixa.exec()

    sys.excepthook = tratar
    threading.excepthook = lambda args: tratar(args.exc_type, args.exc_value, args.exc_traceback)


def autoteste() -> int:
    """Imprime o ambiente e grava em logs/autoteste.txt (o .exe não tem console)."""
    import importlib.util
    import shutil

    linhas = [f"{k}: {v}" for k, v in coletar_ambiente().items()]
    linhas.append(f"congelado (.exe): {getattr(sys, 'frozen', False)}")
    linhas.append("yt-dlp-ejs (desafios do YouTube): "
                  + ("ok" if importlib.util.find_spec("yt_dlp_ejs") else "AUSENTE"))
    linhas.append(f"deno: {shutil.which('deno') or 'não encontrado'}")
    linhas.append(f"pasta de logs: {pasta_logs()}")
    texto = "\n".join(linhas)
    (pasta_logs() / "autoteste.txt").write_text(texto, encoding="utf-8")
    print(texto)
    return 0


def principal(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setOrganizationName(ORGANIZACAO)
    app.setApplicationName(APLICATIVO)
    app.setApplicationVersion(VERSAO)
    if sys.platform == "win32":  # agrupa na barra de tarefas com o ícone do MeuYT, não o do Python
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{ORGANIZACAO}.{APLICATIVO}")
        except Exception:
            pass
    from PyQt6.QtGui import QIcon
    from .caminhos import recurso
    app.setWindowIcon(QIcon(str(recurso("meuyt/recursos/icone.png"))))

    if "--autoteste" in argv:  # verificação do executável empacotado
        return autoteste()

    pasta = pasta_logs()  # cria a pasta logo no início, mesmo sem nenhum erro
    ponte = configurar_log(pasta)
    instalar_diagnosticos(pasta)
    instalar_excepthook()
    log.info("MeuYT %s iniciado", VERSAO)
    for chave, valor in coletar_ambiente().items():
        log.info("%s: %s", chave, valor)

    from .janela import JanelaPrincipal  # importa depois do log pronto

    janela = JanelaPrincipal(ServicoAnalise(), ServicoDownload(), ServicoAtualizacao(), ponte,
                             ServicoConversao(), ServicoDeteccao())
    janela.show()
    return app.exec()

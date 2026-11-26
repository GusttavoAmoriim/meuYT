"""Configuração do log: arquivo com rotação + ponte para o painel da janela."""

from __future__ import annotations

import faulthandler
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PyQt6.QtCore import QObject, QtMsgType, pyqtSignal, qInstallMessageHandler

from .relatorio import ocultar_sensiveis

FORMATO = "%(asctime)s %(levelname)-7s %(message)s"


class _Sinal(QObject):
    registro = pyqtSignal(int, str)  # nível, texto formatado


class FiltroSensivel(logging.Filter):
    """Nunca grava tokens, cookies, senhas nem parâmetros sensíveis de URL no log."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = ocultar_sensiveis(record.getMessage())
        record.args = ()
        return True


class PonteLogQt(logging.Handler):
    """Handler que entrega cada registro à janela por sinal (seguro entre threads)."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.sinal = _Sinal()
        self.setFormatter(logging.Formatter(FORMATO, "%H:%M:%S"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.sinal.registro.emit(record.levelno, self.format(record))
        except RuntimeError:  # objeto Qt já destruído no encerramento
            pass


def configurar_log(pasta_logs: Path) -> PonteLogQt:
    logger = logging.getLogger("meuyt")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()

    arquivo = RotatingFileHandler(
        pasta_logs / "meuyt.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    arquivo.setFormatter(logging.Formatter(FORMATO))
    logger.addHandler(arquivo)

    ponte = PonteLogQt()
    logger.addHandler(ponte)
    for h in (arquivo, ponte):
        h.addFilter(FiltroSensivel())
    return ponte


_arquivo_faulthandler = None  # precisa ficar referenciado enquanto o app roda
_NIVEL_QT = {QtMsgType.QtDebugMsg: logging.DEBUG, QtMsgType.QtInfoMsg: logging.INFO,
             QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
             QtMsgType.QtFatalMsg: logging.CRITICAL}


def instalar_diagnosticos(pasta_logs: Path) -> None:
    """Mensagens do Qt vão para o log; travamentos nativos vão para faulthandler.log."""
    global _arquivo_faulthandler
    qt_log = logging.getLogger("meuyt.qt")

    def tratar(tipo, contexto, mensagem) -> None:
        qt_log.log(_NIVEL_QT.get(tipo, logging.INFO), "Qt: %s", mensagem)

    qInstallMessageHandler(tratar)
    if _arquivo_faulthandler is None or _arquivo_faulthandler.closed:
        _arquivo_faulthandler = open(pasta_logs / "faulthandler.log", "a", encoding="utf-8")
    faulthandler.enable(file=_arquivo_faulthandler)

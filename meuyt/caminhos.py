"""Pastas e recursos. Usa Qt só para achar os locais padrão do sistema."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QStandardPaths, QUrl
from PyQt6.QtGui import QDesktopServices

from . import APLICATIVO, ORGANIZACAO


def pasta_dados() -> Path:
    """Windows: %APPDATA%\\MeuApps\\MeuYT (organização + aplicativo definidos no QApplication)."""
    forcada = os.environ.get("MEUYT_DADOS")
    if forcada:
        pasta = Path(forcada)
    else:
        if not QCoreApplication.organizationName():
            QCoreApplication.setOrganizationName(ORGANIZACAO)
        if not QCoreApplication.applicationName():
            QCoreApplication.setApplicationName(APLICATIVO)
        local = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        pasta = Path(local) if local else Path.home() / ".meuyt"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def pasta_logs() -> Path:
    pasta = pasta_dados() / "logs"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def pasta_downloads_padrao() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return Path(base or Path.home()) / "MeuYT"


def recurso(relativo: str) -> Path:
    """Arquivo de dados no código-fonte ou na aplicação congelada (PyInstaller)."""
    if hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS)
    elif getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent.parent
    return base / relativo


def localizar_ffmpeg() -> str | None:
    """Prefere um ffmpeg embutido (pasta 'ffmpeg' ao lado do app); senão usa o do PATH."""
    nome = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    embutido = recurso("ffmpeg") / nome
    if embutido.exists():
        return str(embutido.parent)
    return shutil.which("ffmpeg")


def exe_ffmpeg() -> str | None:
    """Caminho do executável do ffmpeg (embutido ou do PATH)."""
    base = localizar_ffmpeg()
    if base and os.path.isdir(base):
        return str(Path(base) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
    return base


def abrir_pasta(pasta: Path) -> bool:
    pasta.mkdir(parents=True, exist_ok=True)
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(pasta)))

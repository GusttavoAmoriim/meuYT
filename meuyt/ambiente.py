"""Coleta de versões e contexto para o relatório de erro."""

from __future__ import annotations

import os
import platform
import subprocess

from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
from yt_dlp.version import __version__ as VERSAO_YTDLP

from . import VERSAO
from .caminhos import localizar_ffmpeg
from .dominio import Opcoes


def versao_ffmpeg() -> str:
    base = localizar_ffmpeg()
    if not base:
        return "não encontrado"
    exe = base
    if os.path.isdir(base):
        exe = os.path.join(base, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0  # type: ignore[attr-defined]
        saida = subprocess.run(
            [exe, "-version"], capture_output=True, text=True, timeout=5, creationflags=flags
        ).stdout
        return saida.splitlines()[0] if saida else "versão desconhecida"
    except (OSError, subprocess.SubprocessError):
        return "encontrado, mas não respondeu"


def coletar_ambiente(url: str = "", opcoes: Opcoes | None = None,
                     extra: dict[str, str] | None = None) -> dict[str, str]:
    d = {
        "MeuYT": VERSAO,
        "yt-dlp": VERSAO_YTDLP,
        "Python": platform.python_version(),
        "PyQt6": PYQT_VERSION_STR,
        "Qt": QT_VERSION_STR,
        "Sistema": platform.platform(),
        "ffmpeg": versao_ffmpeg(),
    }
    if url:
        d["Link analisado"] = url
    if opcoes:
        d["Formato"] = "MP3" if opcoes.formato == "audio" else f"MP4 ({opcoes.altura or 'melhor'})"
        d["Pasta de destino"] = str(opcoes.pasta)
        d["Conexões / pausa"] = f"{opcoes.conexoes} / {opcoes.pausa}"
        d["Cookies"] = "cookies.txt importado" if opcoes.cookies_arquivo else "não"
    if extra:
        d.update(extra)
    return d

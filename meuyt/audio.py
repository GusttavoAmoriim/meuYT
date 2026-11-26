"""Extração de áudio MP3 de vídeos com o ffmpeg (domínio puro, sem Qt)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from itertools import count
from pathlib import Path

from .conversao import ErroFfmpeg, classificar_erro_ffmpeg, executar_ffmpeg, limpar_ansi

log = logging.getLogger("meuyt")

BITRATES = (128, 192, 256, 320)  # kbps
BITRATE_PADRAO = 192


def montar_comando_audio(ffmpeg: str, entrada: Path, saida: Path, kbps: int = BITRATE_PADRAO) -> list[str]:
    """Equivale a: ffmpeg -i video -vn -map 0:a:0 -c:a libmp3lame -b:a 192k saida.mp3"""
    return [
        ffmpeg, "-hide_banner", "-nostdin", "-n", "-loglevel", "warning",
        "-i", str(entrada),
        "-vn", "-map", "0:a:0",
        "-c:a", "libmp3lame", "-b:a", f"{kbps}k",
        "-id3v2_version", "3",
        "-progress", "pipe:1", "-nostats",
        str(saida),
    ]


def proxima_saida_audio(entrada: Path) -> Path:
    """Mesma pasta do vídeo, mesmo nome com .mp3 (ou _1.mp3, _2.mp3… se já existir)."""
    candidato = entrada.with_suffix(".mp3")
    if not candidato.exists():
        return candidato
    for n in count(1):
        candidato = entrada.with_name(f"{entrada.stem}_{n}.mp3")
        if not candidato.exists():
            return candidato
    raise AssertionError  # inalcançável


def classificar_erro_audio(mensagem: str) -> str:
    texto = limpar_ansi(mensagem).lower()
    if "matches no streams" in texto or "does not contain any stream" in texto:
        return "O vídeo não tem faixa de áudio"
    if "libmp3lame" in texto and ("unknown encoder" in texto or "encoder not found" in texto):
        return "Este ffmpeg não tem o codificador MP3 (libmp3lame)"
    return classificar_erro_ffmpeg(mensagem)


def extrair(entrada: Path, saida: Path, kbps: int, ffmpeg: str,
            ao_progresso: Callable[[int, str], None], cancelado: Callable[[], bool],
            duracao: float | None = None) -> None:
    """Extrai o áudio de `entrada` para `saida` (.mp3). Levanta ErroFfmpeg ou ConversaoCancelada."""
    cmd = montar_comando_audio(ffmpeg, entrada, saida, kbps)
    log.info("ffmpeg: %s", " ".join(f'"{c}"' if " " in c else c for c in cmd))
    rc, erro = executar_ffmpeg(cmd, duracao, ao_progresso, cancelado, saida)
    if rc != 0:
        saida.unlink(missing_ok=True)
        raise ErroFfmpeg(limpar_ansi(erro) or f"ffmpeg terminou com código {rc}")

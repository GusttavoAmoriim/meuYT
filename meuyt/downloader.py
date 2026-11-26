"""Camada do yt-dlp. Sem PyQt6: recebe callbacks e um 'cancelado()'."""

from __future__ import annotations

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Callable

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadCancelled, DownloadError

from .dominio import (
    Item,
    Opcoes,
    formatar_eta,
    formatar_velocidade,
    itens_de_info,
    limitar_conexoes,
)

log = logging.getLogger("meuyt")

# (evento, porcentagem 0-100, texto "velocidade · tempo restante")
AoEvento = Callable[[str, int, str], None]


def _copiar_cookies(caminho: str) -> str:
    """Copia o cookies.txt para uma pasta temporária: o yt-dlp regrava o arquivo ao terminar, e o
    original do usuário não deve ser alterado."""
    origem = Path(caminho.strip().strip('"'))
    if not caminho.strip() or not origem.is_file():
        raise DownloadError("cookies.txt não encontrado: escolha o arquivo exportado do navegador")
    destino = Path(tempfile.gettempdir()) / "meuyt_cookies.txt"
    shutil.copyfile(origem, destino)
    return str(destino)


_RUIDO_DEBUG = ("File locking is not supported",)


class AdaptadorYdl:
    """Encaminha as mensagens do yt-dlp para o logging do app."""

    def debug(self, msg: str) -> None:
        if msg.startswith(_RUIDO_DEBUG):  # com várias conexões, repete a cada pedaço e afoga o log
            return
        if msg.startswith("[debug] "):
            log.debug("yt-dlp: %s", msg[8:])
        else:
            log.info("yt-dlp: %s", msg)

    def info(self, msg: str) -> None:
        log.info("yt-dlp: %s", msg)

    def warning(self, msg: str) -> None:
        log.warning("yt-dlp: %s", msg)

    def error(self, msg: str) -> None:
        log.error("yt-dlp: %s", msg)


def analisar(url: str, logger=None) -> tuple[str | None, list[Item]]:
    """Lista os itens de um vídeo ou playlist sem baixar nada."""
    opcoes = {
        "extract_flat": "in_playlist",
        "skip_download": True,
        "noprogress": True,
        "logger": logger or AdaptadorYdl(),
    }
    with YoutubeDL(opcoes) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise DownloadError("O yt-dlp não retornou informações para este link.")
    titulo, itens, ignorados = itens_de_info(info, url)
    if ignorados:
        log.warning("%d entrada(s) ignorada(s) (privadas, removidas ou sem link)", ignorados)
    return titulo, itens


def montar_opcoes_ydl(op: Opcoes, hook, pp_hook, logger, ffmpeg: str | None) -> dict:
    destino = op.pasta / op.subpasta if op.subpasta else op.pasta  # janela já resolve o destino final
    ydl_op: dict = {
        "outtmpl": str(destino / "%(title).150B [%(id)s].%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": True,
        "noprogress": True,
        "continuedl": True,
        "concurrent_fragment_downloads": limitar_conexoes(op.conexoes),
        "retries": 5,
        "fragment_retries": 5,
        "verbose": True,  # detalhes vão para o log (nível DEBUG)
        "logger": logger,
        "progress_hooks": [hook],
        "postprocessor_hooks": [pp_hook],
    }
    if op.cookies_arquivo:
        ydl_op["cookiefile"] = _copiar_cookies(op.cookies_arquivo)
    if ffmpeg:
        ydl_op["ffmpeg_location"] = ffmpeg
    if op.formato == "audio":
        ydl_op["format"] = "bestaudio/best"
        ydl_op["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]
    else:
        a = op.altura
        lim = f"[height<={a}]" if a else ""
        if op.estrategia == 2:  # prefere o vídeo em HLS (é o que costuma passar quando o link direto dá 403)
            ydl_op["format"] = f"bv*{lim}[protocol^=m3u8]+ba/bv*{lim}+ba/b{lim}/b"
        else:
            ydl_op["format"] = f"bv*{lim}+ba/b{lim}/b" if a else "bv*+ba/b"
        ydl_op["format_sort"] = ["res", "ext"]  # melhor resolução, preferindo mp4/m4a
        if op.estrategia == 1:  # H.264 no lugar de AV1 (outro endereço de download)
            ydl_op["format_sort"] = ["res", "vcodec:h264", "ext"]
        ydl_op["merge_output_format"] = "mp4"
    if op.estrategia == 3:
        ydl_op["extractor_args"] = {"youtube": {"player_client": ["web_safari", "mweb"]}}
    return ydl_op


def baixar(
    url: str,
    op: Opcoes,
    ao_evento: AoEvento,
    logger,
    cancelado: Callable[[], bool],
    ffmpeg: str | None = None,
) -> str:
    """Baixa um item e devolve o caminho do arquivo final.

    Levanta DownloadCancelled se cancelado, ou a exceção do yt-dlp em caso de erro.
    """
    estado = {"fase": 0, "total": 1, "ultimo": -1}

    def emitir(evento: str, pct: int, texto: str = "") -> None:
        if pct != estado["ultimo"] or evento != "baixando":
            estado["ultimo"] = pct
            ao_evento(evento, pct, texto)

    def hook(d: dict) -> None:
        if cancelado():
            raise DownloadCancelled("Cancelado pelo usuário")
        info = d.get("info_dict") or {}
        estado["total"] = max(1, len(info.get("requested_formats") or [1]))
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            feito = d.get("downloaded_bytes") or 0
            fracao = min(feito / total, 1.0) if total else 0.0
            pct = int((estado["fase"] + fracao) * 100 / estado["total"])
            partes = [formatar_velocidade(d.get("speed")), formatar_eta(d.get("eta"))]
            emitir("baixando", min(pct, 99), " · ".join(p for p in partes if p))
        elif d.get("status") == "finished":
            estado["fase"] += 1

    def pp_hook(d: dict) -> None:
        if d.get("status") == "started":
            emitir("processando", 100, d.get("postprocessor", ""))

    opcoes = montar_opcoes_ydl(op, hook, pp_hook, logger, ffmpeg)
    try:
        with YoutubeDL(opcoes) as ydl:
            info = ydl.extract_info(url, download=True)
    except DownloadError as exc:
        # o yt-dlp às vezes embrulha o cancelamento em DownloadError
        if cancelado():
            raise DownloadCancelled("Cancelado pelo usuário") from exc
        raise
    baixados = (info or {}).get("requested_downloads") or []
    return baixados[0].get("filepath", "") if baixados else ""

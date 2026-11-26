"""Camada do yt-dlp. Sem PyQt6: recebe callbacks e um 'cancelado()'."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import BinaryIO, Callable
from urllib.parse import parse_qs, urlparse

import requests
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadCancelled, DownloadError

from .dominio import (
    Item,
    Opcoes,
    formatar_eta,
    formatar_tamanho,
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
_INFO_ANALISADO: tuple[str, dict] | None = None
_INFO_ANALISADO_LOCK = threading.Lock()
_TAMANHO_PARTE = 8 * 1024 * 1024


class _RangesNaoSuportados(Exception):
    pass


def _guardar_info_analisada(url: str, info: dict | None) -> None:
    global _INFO_ANALISADO
    with _INFO_ANALISADO_LOCK:
        _INFO_ANALISADO = (url, info) if info and _extensao_segura_de_link(url) else None


def _consumir_info_analisada(url: str) -> dict | None:
    global _INFO_ANALISADO
    with _INFO_ANALISADO_LOCK:
        armazenado = _INFO_ANALISADO
        _INFO_ANALISADO = None
    if armazenado and armazenado[0] == url:
        return armazenado[1]
    return None


def _extensao_segura_de_link(url: str) -> str | None:
    """Descobre a extensão real em links diretos que usam PHP no caminho."""
    parsed = urlparse(url)
    extensao_caminho = Path(parsed.path).suffix.lower().lstrip(".")
    if extensao_caminho in ("", "mp4", "m4a", "webm", "mkv", "mp3"):
        return None
    for valor in parse_qs(parsed.query).values():
        for candidato in valor:
            extensao = Path(urlparse(candidato).path).suffix.lower().lstrip(".")
            if extensao in ("mp4", "m4a", "webm", "mkv", "mp3"):
                return extensao
    return None


def _corrigir_extensao_direta(url: str, info: dict) -> dict:
    extensao = _extensao_segura_de_link(url)
    if not extensao:
        return info
    info["ext"] = extensao
    info["id"] = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    for chave in ("formats", "requested_formats"):
        for formato in info.get(chave) or []:
            formato["ext"] = extensao
    return info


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
    _guardar_info_analisada(url, None)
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
    if _extensao_segura_de_link(url):
        info = _corrigir_extensao_direta(url, info)
        if info.get("formats") or info.get("url"):
            _guardar_info_analisada(url, info)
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


def _baixar_http_fragmentado(
    ydl: YoutubeDL,
    info: dict,
    op: Opcoes,
    ao_evento: AoEvento,
    cancelado: Callable[[], bool],
) -> str | None:
    if op.formato != "video" or op.cookies_arquivo or limitar_conexoes(op.conexoes) < 2:
        return None
    if cancelado():
        raise DownloadCancelled("Cancelado pelo usuário")

    formatos = info.get("requested_formats") or [info]
    if len(formatos) != 1:
        return None
    formato = formatos[0]
    url = formato.get("url")
    if not url or urlparse(url).scheme not in ("http", "https"):
        return None

    cabecalhos = dict(info.get("http_headers") or {})
    cabecalhos.update(formato.get("http_headers") or {})
    cabecalhos["Accept-Encoding"] = "identity"
    cabecalhos["Range"] = "bytes=0-0"

    try:
        resposta = requests.get(url, headers=cabecalhos, stream=True, timeout=(15, 30))
    except requests.RequestException:
        return None
    with resposta:
        if resposta.status_code != 206:
            return None
        correspondencia = re.fullmatch(r"bytes 0-0/(\d+)", resposta.headers.get("Content-Range", ""))
        if not correspondencia:
            return None
        tamanho = int(correspondencia.group(1))

    if tamanho <= 1 or cancelado():
        if cancelado():
            raise DownloadCancelled("Cancelado pelo usuário")
        return None

    destino = Path(ydl.prepare_filename(info))
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists() or destino.with_suffix(destino.suffix + ".part").exists():
        return None

    conexoes = min(limitar_conexoes(op.conexoes), (tamanho + _TAMANHO_PARTE - 1) // _TAMANHO_PARTE)
    intervalos = [
        (inicio, min(inicio + _TAMANHO_PARTE, tamanho) - 1)
        for inicio in range(0, tamanho, _TAMANHO_PARTE)
    ]
    fd, caminho_temporario = tempfile.mkstemp(prefix=".meuyt_", suffix=".part", dir=destino.parent)
    os.close(fd)
    temporario = Path(caminho_temporario)
    parar = threading.Event()
    trava_arquivo = threading.Lock()
    trava_progresso = threading.Lock()
    bytes_por_parte = [0] * len(intervalos)
    bytes_baixados = 0
    inicio_download = time.monotonic()
    ultima_emissao = inicio_download

    def baixar_parte(indice: int, inicio: int, fim: int, arquivo: BinaryIO) -> None:
        nonlocal bytes_baixados, ultima_emissao
        tamanho_parte = fim - inicio + 1
        for tentativa in range(3):
            if parar.is_set() or cancelado():
                raise DownloadCancelled("Cancelado pelo usuário")
            if tentativa:
                with trava_progresso:
                    bytes_baixados -= bytes_por_parte[indice]
                    bytes_por_parte[indice] = 0
                time.sleep(0.5 * tentativa)

            headers = dict(cabecalhos)
            headers["Range"] = f"bytes={inicio}-{fim}"
            recebido = 0
            try:
                with requests.get(url, headers=headers, stream=True, timeout=(15, 60)) as parte:
                    if parte.status_code != 206:
                        if parte.status_code == 429 or parte.status_code >= 500:
                            if tentativa < 2:
                                continue
                        raise _RangesNaoSuportados
                    faixa = parte.headers.get("Content-Range", "")
                    if faixa != f"bytes {inicio}-{fim}/{tamanho}":
                        raise _RangesNaoSuportados
                    for bloco in parte.iter_content(chunk_size=256 * 1024):
                        if parar.is_set() or cancelado():
                            raise DownloadCancelled("Cancelado pelo usuário")
                        if not bloco:
                            continue
                        with trava_arquivo:
                            arquivo.seek(inicio + recebido)
                            arquivo.write(bloco)
                        recebido += len(bloco)
                        with trava_progresso:
                            bytes_por_parte[indice] = recebido
                            bytes_baixados += len(bloco)
                            agora = time.monotonic()
                            if agora - ultima_emissao >= 0.5 or bytes_baixados == tamanho:
                                decorrido = max(agora - inicio_download, 0.001)
                                velocidade = bytes_baixados / decorrido
                                eta = (tamanho - bytes_baixados) / velocidade if velocidade else None
                                pct = min(99, int(bytes_baixados * 100 / tamanho))
                                texto = " · ".join((
                                    formatar_velocidade(velocidade),
                                    formatar_eta(eta),
                                    f"{formatar_tamanho(bytes_baixados)} / {formatar_tamanho(tamanho)}",
                                ))
                                ao_evento("baixando", pct, texto)
                                ultima_emissao = agora
                if recebido == tamanho_parte:
                    return
            except requests.RequestException:
                if tentativa == 2:
                    raise _RangesNaoSuportados from None
            if tentativa == 2:
                raise _RangesNaoSuportados
        raise DownloadError("Não foi possível baixar uma parte do arquivo.")

    erro: Exception | None = None
    try:
        with temporario.open("w+b") as arquivo:
            arquivo.truncate(tamanho)
            with ThreadPoolExecutor(max_workers=conexoes) as pool:
                futuros = [
                    pool.submit(baixar_parte, indice, inicio, fim, arquivo)
                    for indice, (inicio, fim) in enumerate(intervalos)
                ]
                for futuro in as_completed(futuros):
                    try:
                        futuro.result()
                    except Exception as exc:
                        parar.set()
                        if erro is None:
                            erro = exc
            if erro:
                raise erro
            arquivo.flush()
            os.fsync(arquivo.fileno())
        if cancelado():
            raise DownloadCancelled("Cancelado pelo usuário")
        if destino.exists():
            raise DownloadError("O arquivo de destino já existe; não foi sobrescrito.")
        os.replace(temporario, destino)
        log.info("Download direto concluído com %d conexões (%s)", conexoes, destino.name)
        ao_evento("baixando", 100, f"{formatar_tamanho(tamanho)} baixados")
        return str(destino)
    except _RangesNaoSuportados:
        log.info("Servidor não manteve suporte a intervalos; usando download normal")
        return None
    finally:
        temporario.unlink(missing_ok=True)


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
    estado = {"fase": 0, "total": 1, "ultimo": -1, "ultima_emissao": 0.0}

    def emitir(evento: str, pct: int, texto: str = "") -> None:
        agora = time.monotonic()
        if evento != "baixando" or pct != estado["ultimo"] or agora - estado["ultima_emissao"] >= 0.5:
            estado["ultimo"] = pct
            estado["ultima_emissao"] = agora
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
            tamanho = formatar_tamanho(feito)
            if total:
                tamanho += f" / {formatar_tamanho(total)}"
            else:
                tamanho += " baixados · tamanho total desconhecido"
            partes = [formatar_velocidade(d.get("speed")), formatar_eta(d.get("eta")), tamanho]
            emitir("baixando", min(pct, 99), " · ".join(p for p in partes if p))
        elif d.get("status") == "finished":
            estado["fase"] += 1

    def pp_hook(d: dict) -> None:
        if d.get("status") == "started":
            emitir("processando", 100, d.get("postprocessor", ""))

    opcoes = montar_opcoes_ydl(op, hook, pp_hook, logger, ffmpeg)
    try:
        with YoutubeDL(opcoes) as ydl:
            extensao_segura = _extensao_segura_de_link(url)
            if extensao_segura:
                info = _consumir_info_analisada(url)
                if info is None:
                    info = ydl.extract_info(url, download=False)
                info = _corrigir_extensao_direta(url, info or {})
                caminho = _baixar_http_fragmentado(ydl, info, op, ao_evento, cancelado)
                if caminho:
                    return caminho
                info = ydl.process_ie_result(info, download=True)
            else:
                info = ydl.extract_info(url, download=True)
    except DownloadError as exc:
        # o yt-dlp às vezes embrulha o cancelamento em DownloadError
        if cancelado():
            raise DownloadCancelled("Cancelado pelo usuário") from exc
        raise
    baixados = (info or {}).get("requested_downloads") or []
    return baixados[0].get("filepath", "") if baixados else ""

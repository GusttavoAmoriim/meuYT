"""Conversão de vídeo com ffmpeg: Python puro (sem PyQt6). Progresso por `-progress pipe:1`."""

from __future__ import annotations

import logging
import os
import queue
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Callable

import psutil

from .dominio import formatar_eta, limpar_ansi, pausa_para_limite

log = logging.getLogger("meuyt")

SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # evita piscar console no Windows
EXTENSOES_VIDEO = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".ts", ".mts", ".3gp")


class ConversaoCancelada(Exception):
    pass


class ErroFfmpeg(Exception):
    pass


@dataclass(frozen=True)
class Encoder:
    id: str
    nome: str
    codec: str
    gpu: int | None = None  # índice da placa (NVENC com várias NVIDIA)


CPU = Encoder("cpu", "CPU (libx264)", "libx264")

# ------------------------------------------------------------------ comando
def args_video(enc: Encoder, qualidade: int) -> list[str]:
    """Argumentos de vídeo. Cada codificador tem o seu 'botão de qualidade'."""
    q = str(qualidade)
    if enc.codec == "libx264":
        return ["-c:v", "libx264", "-crf", q, "-preset", "veryfast"]
    if enc.codec == "h264_nvenc":
        a = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", q, "-b:v", "0"]
        return a + (["-gpu", str(enc.gpu)] if enc.gpu is not None else [])
    if enc.codec == "h264_qsv":
        return ["-c:v", "h264_qsv", "-global_quality", q, "-preset", "veryfast"]
    if enc.codec == "h264_amf":
        return ["-c:v", "h264_amf", "-rc", "cqp", "-qp_i", q, "-qp_p", q, "-quality", "speed"]
    raise ValueError(f"Codificador desconhecido: {enc.codec}")


def formato_pixel(enc: Encoder) -> str:
    return "nv12" if enc.codec == "h264_qsv" else "yuv420p"


def montar_comando(ffmpeg: str, entrada: Path, saida: Path, enc: Encoder,
                   qualidade: int = 22, audio: str = "copy") -> list[str]:
    """Equivale a: ffmpeg -i in -c:v libx264 -crf 22 -preset veryfast -pix_fmt yuv420p
    -c:a copy -movflags +faststart out  (com progresso legível por máquina)."""
    audio_args = ["-c:a", "copy"] if audio == "copy" else ["-c:a", "aac", "-b:a", "192k"]
    return [
        ffmpeg, "-hide_banner", "-nostdin", "-n", "-loglevel", "warning",
        "-i", str(entrada),
        *args_video(enc, qualidade),
        "-pix_fmt", formato_pixel(enc),
        *audio_args,
        "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats",
        str(saida),
    ]


def proxima_saida(entrada: Path) -> Path:
    """Mesma pasta do original, nome + _1 (ou _2, _3… se já existir), sempre .mp4."""
    for n in count(1):
        candidato = entrada.with_name(f"{entrada.stem}_{n}.mp4")
        if not candidato.exists():
            return candidato
    raise AssertionError  # inalcançável


# ----------------------------------------------------------------- progresso
def parse_tempo(linha: str) -> float | None:
    """Lê 'out_time_us=…' / 'out_time_ms=…' (ambos em microssegundos) e devolve segundos."""
    m = re.match(r"out_time_(?:us|ms)=(-?\d+)", linha.strip())
    return max(int(m.group(1)), 0) / 1_000_000 if m else None


def parse_velocidade(linha: str) -> str:
    m = re.match(r"speed=\s*([\d.]+)x", linha.strip())
    return f"{m.group(1)}x" if m else ""


_DURACAO = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def parse_duracao(texto: str) -> float | None:
    m = _DURACAO.search(texto)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def _rodar(cmd: list[str], timeout: float = 30) -> tuple[int, str, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=SEM_JANELA)
        return r.returncode, r.stdout or "", r.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, "", str(exc)


@dataclass(frozen=True)
class InfoMidia:
    video: str = ""  # codec do vídeo (nome do ffmpeg, ex.: h264)
    largura: int = 0
    altura: int = 0
    fps: float = 0.0
    audio: str = ""  # codec do áudio (ex.: aac)
    duracao: float | None = None
    tamanho: int = 0  # bytes


_NOMES_CODEC = {
    "h264": "H.264", "hevc": "H.265 (HEVC)", "vp9": "VP9", "vp8": "VP8", "av1": "AV1",
    "mpeg4": "MPEG-4", "mpeg2video": "MPEG-2", "mpeg1video": "MPEG-1", "wmv3": "WMV", "vc1": "VC-1",
    "mjpeg": "MJPEG", "prores": "ProRes", "theora": "Theora", "h263": "H.263", "msmpeg4v3": "MS-MPEG4",
    "aac": "AAC", "mp3": "MP3", "opus": "Opus", "vorbis": "Vorbis", "flac": "FLAC", "ac3": "AC-3",
    "eac3": "E-AC-3", "dts": "DTS", "alac": "ALAC", "wmav2": "WMA", "mp2": "MP2", "truehd": "TrueHD",
}
# áudio que o MP4 aceita sem recodificar
_AUDIO_MP4_OK = {"aac", "mp3", "ac3", "eac3", "opus", "alac", "mp2"}


def nome_codec(codec: str) -> str:
    if not codec:
        return "—"
    if codec.startswith("pcm_"):
        return "PCM"
    return _NOMES_CODEC.get(codec, codec.upper())


def parse_info(texto: str, tamanho: int = 0) -> InfoMidia:
    """Lê a saída de `ffmpeg -i arquivo` (stderr) e extrai codecs, resolução e duração."""
    video, largura, altura, fps, audio = "", 0, 0, 0.0, ""
    for ln in texto.splitlines():
        if "Stream #" not in ln:
            continue
        if ": Video:" in ln and not video and "attached pic" not in ln:
            video = re.search(r"Video:\s*([\w-]+)", ln).group(1)  # type: ignore[union-attr]
            m = re.search(r"\b(\d{2,5})x(\d{2,5})\b", ln)
            if m:
                largura, altura = int(m.group(1)), int(m.group(2))
            m = re.search(r"([\d.]+) fps", ln)
            if m:
                fps = float(m.group(1))
        elif ": Audio:" in ln and not audio:
            audio = re.search(r"Audio:\s*([\w-]+)", ln).group(1)  # type: ignore[union-attr]
    return InfoMidia(video, largura, altura, fps, audio, parse_duracao(texto), tamanho)


def info_midia(ffmpeg: str, arquivo: Path) -> InfoMidia:
    _, out, err = _rodar([ffmpeg, "-hide_banner", "-i", str(arquivo)])  # sai com erro, mas descreve o arquivo
    try:
        tamanho = arquivo.stat().st_size
    except OSError:
        tamanho = 0
    return parse_info(out + err, tamanho)


def resumo_origem(i: InfoMidia) -> str:
    if not (i.video or i.audio):
        return "não foi possível ler"
    partes = []
    if i.video:
        v = nome_codec(i.video)
        if i.largura:
            v += f" {i.largura}x{i.altura}"
        if i.fps:
            v += f" {i.fps:g} fps"
        partes.append(v)
    partes.append(nome_codec(i.audio) if i.audio else "sem áudio")
    return " · ".join(partes)


def resumo_saida(i: InfoMidia | None) -> str:
    """O que vai sair: MP4 com vídeo H.264 (qualquer codificador) e o áudio copiado quando possível."""
    if i is None:
        return "MP4 · H.264"
    if not i.audio:
        return "MP4 · H.264 · sem áudio"
    if i.audio in _AUDIO_MP4_OK:
        return f"MP4 · H.264 · {nome_codec(i.audio)} (copiado)"
    return f"MP4 · H.264 · {nome_codec(i.audio)} copiado, ou AAC se o MP4 recusar"


def duracao_do_arquivo(ffmpeg: str, arquivo: Path) -> float | None:
    _, out, err = _rodar([ffmpeg, "-hide_banner", "-i", str(arquivo)])  # sai com erro, mas imprime Duration
    return parse_duracao(out + err)


# ---------------------------------------------------------------- execução
_FIM = object()


def _pausar(proc: subprocess.Popen, segundos: float, cancelado: Callable[[], bool]) -> None:
    """Congela o ffmpeg por `segundos` (passos de ~0,1 s, atento ao cancelamento) e o retoma."""
    try:
        p = psutil.Process(proc.pid)
        p.suspend()
    except psutil.Error:
        return
    try:
        restante = segundos
        while restante > 0 and not cancelado():
            passo = min(0.1, restante)
            time.sleep(passo)
            restante -= passo
    finally:
        try:
            p.resume()
        except psutil.Error:
            pass


def _executar(cmd: list[str], total: float | None, ao_progresso: Callable[[int, str], None],
              cancelado: Callable[[], bool], saida: Path, limite_uso: int = 100) -> tuple[int, str]:
    # prioridade abaixo do normal: o computador continua responsivo durante a conversão
    extra: dict = {}
    if os.name == "nt":
        extra["creationflags"] = SEM_JANELA | 0x00004000  # BELOW_NORMAL_PRIORITY_CLASS
    else:
        extra["preexec_fn"] = lambda: os.nice(5)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", **extra)
    fila: queue.Queue = queue.Queue()
    erros: list[str] = []

    def ler_saida() -> None:
        for ln in proc.stdout:  # type: ignore[union-attr]
            fila.put(ln)
        fila.put(_FIM)

    def ler_erros() -> None:
        for ln in proc.stderr:  # type: ignore[union-attr]
            erros.append(ln.rstrip())

    t1 = threading.Thread(target=ler_saida, daemon=True)
    t2 = threading.Thread(target=ler_erros, daemon=True)
    t1.start(); t2.start()

    ultimo, velocidade = -1, ""
    inicio_etapa = time.monotonic()
    while True:
        try:
            ln = fila.get(timeout=0.2)
        except queue.Empty:
            ln = ""
        if cancelado():
            proc.kill()
            proc.wait()
            saida.unlink(missing_ok=True)
            raise ConversaoCancelada()
        if ln is _FIM:
            break
        if not ln:
            continue
        if ln.startswith("progress=continue") and limite_uso < 100:
            # fim de uma etapa (~0,5 s de trabalho): pausa proporcional ao limite escolhido
            pausa = pausa_para_limite(time.monotonic() - inicio_etapa, limite_uso)
            if pausa > 0.05:
                _pausar(proc, pausa, cancelado)
            inicio_etapa = time.monotonic()
        velocidade = parse_velocidade(ln) or velocidade
        t = parse_tempo(ln)
        if t is not None and total:
            pct = min(int(t * 100 / total), 99)
            if pct != ultimo:
                ultimo = pct
                restante = (total - t) / float(velocidade[:-1]) if velocidade and float(velocidade[:-1]) > 0 else None
                partes = [velocidade, formatar_eta(restante) if restante is not None else ""]
                ao_progresso(pct, " · ".join(p for p in partes if p))
    rc = proc.wait()
    t2.join(timeout=2)
    return rc, "\n".join(erros[-40:])


executar_ffmpeg = _executar  # nome público, usado também por audio.py

_PROBLEMA_AUDIO = ("not currently supported in container", "could not write header",
                   "codec not currently supported", "incorrect codec parameters")


def converter(entrada: Path, saida: Path, enc: Encoder, qualidade: int, ffmpeg: str,
              ao_progresso: Callable[[int, str], None], cancelado: Callable[[], bool],
              duracao: float | None = None, limite_uso: int = 100) -> str:
    """Converte e devolve 'copy' ou 'aac' (áudio realmente usado).

    Tenta copiar o áudio (-c:a copy). Se o MP4 não aceitar o codec, repete com AAC.
    """
    audio = "copy"
    while True:
        cmd = montar_comando(ffmpeg, entrada, saida, enc, qualidade, audio)
        log.info("ffmpeg: %s", " ".join(f'"{c}"' if " " in c else c for c in cmd))
        rc, erro = _executar(cmd, duracao, ao_progresso, cancelado, saida, limite_uso)
        if rc == 0:
            return audio
        saida.unlink(missing_ok=True)
        if audio == "copy" and any(p in erro.lower() for p in _PROBLEMA_AUDIO):
            log.warning("O MP4 não aceita copiar este áudio; repetindo com AAC.")
            audio = "aac"
            continue
        raise ErroFfmpeg(limpar_ansi(erro) or f"ffmpeg terminou com código {rc}")


_REGRAS_ERRO = [
    (("invalid data found", "moov atom not found", "could not find codec parameters"),
     "Arquivo inválido ou corrompido"),
    (("no such file", "does not exist"), "Arquivo não encontrado"),
    (("openencodesessionex failed", "no capable devices found", "cannot load nvcuda",
      "error initializing an internal frame pool", "unable to open", "device creation failed",
      "failed to create", "mfx"), "A GPU/driver não conseguiu iniciar este codificador"),
    (("unknown encoder", "encoder not found"), "Este ffmpeg não tem o codificador escolhido"),
    (("not currently supported in container", "could not write header"), "Áudio incompatível com MP4"),
    (("no space left",), "Disco cheio"),
    (("permission denied",), "Sem permissão para gravar na pasta"),
]


def classificar_erro_ffmpeg(mensagem: str) -> str:
    texto = limpar_ansi(mensagem).lower()
    for trechos, explicacao in _REGRAS_ERRO:
        if any(t in texto for t in trechos):
            return explicacao
    return "Erro não identificado (veja o detalhe)"


# ------------------------------------------------------------ detectar GPU
def parse_nvidia_smi(texto: str) -> list[tuple[int, str]]:
    """Linhas 'índice, nome' (nvidia-smi --query-gpu=index,name --format=csv,noheader)."""
    gpus = []
    for ln in texto.splitlines():
        m = re.match(r"\s*(\d+)\s*,\s*(.+?)\s*$", ln)
        if m:
            gpus.append((int(m.group(1)), m.group(2)))
    return gpus


def encoders_do_ffmpeg(ffmpeg: str) -> set[str]:
    _, out, _ = _rodar([ffmpeg, "-hide_banner", "-encoders"])
    return {c for c in ("h264_nvenc", "h264_qsv", "h264_amf") if re.search(rf"\b{c}\b", out)}


def nomes_de_video_windows() -> list[str]:
    if os.name != "nt":
        return []
    _, out, _ = _rodar(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }"], 20)
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def testar_encoder_com_erro(ffmpeg: str, enc: Encoder) -> tuple[bool, str]:
    """Só vale se o ffmpeg realmente consegue codificar com ele (driver, placa, etc.)."""
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
           "color=c=black:size=640x360:rate=10:duration=0.5",
           *args_video(enc, 23), "-pix_fmt", formato_pixel(enc), "-f", "null", "-"]
    rc, _, err = _rodar(cmd, 25)
    log.debug("Teste do codificador %s: código %s %s", enc.id, rc, err.strip()[:300])
    return rc == 0, err.strip()


def testar_encoder(ffmpeg: str, enc: Encoder) -> bool:
    return testar_encoder_com_erro(ffmpeg, enc)[0]


def explicar_falha_encoder(erro: str) -> str:
    """Traduz a mensagem do ffmpeg para algo que dá para agir em cima."""
    t = erro.lower()
    m = re.search(r"minimum required nvidia driver for nvenc is ([\d.]+)", t)
    if m or "nvenc api version" in t:
        return (f"o driver da NVIDIA é antigo demais para este ffmpeg (precisa do {m.group(1)} ou mais novo). "
                "Atualize o driver da placa, ou use um ffmpeg mais antigo")
    if "nvcuda" in t or "cannot load" in t:
        return "o driver da NVIDIA não foi encontrado (nvcuda.dll). Instale/atualize o driver"
    if "no capable devices" in t or "unsupported device" in t or "openencodesessionex failed" in t:
        return "o driver não liberou o NVENC nesta placa (placa sem NVENC, em uso por outro programa ou limite de sessões)"
    if "mfx" in t or "qsv" in t:
        return "o driver gráfico da Intel não liberou o Quick Sync. Atualize o driver da Intel"
    if "amf" in t:
        return "o driver da AMD não liberou o AMF. Atualize o driver"
    linhas = [ln for ln in erro.splitlines() if ln.strip()]
    return (linhas[-1][:160] if linhas else "o teste de codificação falhou sem mensagem")


_PALAVRAS_NVIDIA = ("nvidia", "geforce", "quadro", "rtx", "gtx", "tesla")


def detectar_com_motivos(ffmpeg: str) -> tuple[list[Encoder], list[str]]:
    """Devolve (codificadores que funcionam, explicações do que foi descartado e por quê)."""
    encontrados = [CPU]
    motivos: list[str] = []
    disponiveis = encoders_do_ffmpeg(ffmpeg)
    nomes = nomes_de_video_windows()
    if nomes:
        motivos.append("Placas de vídeo vistas pelo Windows: " + "; ".join(nomes))

    def nome_com(*chaves: str) -> str | None:
        return next((n for n in nomes if any(c in n.lower() for c in chaves)), None)

    def testar(e: Encoder, marca: str) -> None:
        ok, erro = testar_encoder_com_erro(ffmpeg, e)
        if ok:
            encontrados.append(e)
        else:
            motivos.append(f"{marca} ({e.nome}): {explicar_falha_encoder(erro)}.")

    # --- NVIDIA
    rc, out, _ = _rodar(["nvidia-smi", "--query-gpu=index,name", "--format=csv,noheader"], 10)
    gpus_nv = parse_nvidia_smi(out) if rc == 0 else []
    nome_nv = nome_com(*_PALAVRAS_NVIDIA)
    tem_nvidia = bool(gpus_nv) or nome_nv is not None
    if "h264_nvenc" not in disponiveis:
        if tem_nvidia or not nomes:
            motivos.append("NVIDIA: este ffmpeg foi compilado sem o codificador NVENC. "
                           "Use um build 'full' ou 'essentials' recente do ffmpeg.")
    elif nomes and not tem_nvidia:
        motivos.append("NVIDIA: nenhuma placa NVIDIA foi encontrada pelo Windows "
                       "(desativada no Gerenciador de Dispositivos, sem driver, ou o PC não tem uma).")
    else:
        candidatos = ([Encoder(f"nvenc:{i}", f"{n} (NVENC)", "h264_nvenc", i) for i, n in gpus_nv]
                      or [Encoder("nvenc", f"{nome_nv or 'NVIDIA'} (NVENC)", "h264_nvenc")])
        for e in candidatos:
            testar(e, "NVIDIA")
    # --- Intel
    if "h264_qsv" in disponiveis:
        testar(Encoder("qsv", f"{nome_com('intel') or 'Intel'} (Quick Sync)", "h264_qsv"), "Intel")
    # --- AMD
    if "h264_amf" in disponiveis:
        nome_amd = nome_com("amd", "radeon")
        if nomes and not nome_amd:
            pass  # sem placa AMD: nada a explicar
        else:
            testar(Encoder("amf", f"{nome_amd or 'AMD'} (AMF)", "h264_amf"), "AMD")
    return encontrados, motivos


def detectar(ffmpeg: str) -> list[Encoder]:
    return detectar_com_motivos(ffmpeg)[0]

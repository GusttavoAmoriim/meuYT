"""Domínio do MeuYT: Python puro, sem PyQt6 e sem yt-dlp. Fácil de testar."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Status(str, Enum):
    PENDENTE = "Pendente"
    BAIXANDO = "Baixando"
    CONVERTENDO = "Convertendo"
    PROCESSANDO = "Processando"
    CONCLUIDO = "Concluído"
    ERRO = "Erro"
    CANCELADO = "Cancelado"


@dataclass
class Item:
    titulo: str
    url: str
    duracao: int | None = None
    id: str = ""
    marcado: bool = True
    status: Status = Status.PENDENTE
    progresso: int = 0
    motivo: str = ""   # explicação curta do erro, exibida na tabela
    detalhe: str = ""  # traceback/mensagem completa, exibida ao dar duplo clique
    arquivo: str = ""
    midia: object | None = None  # InfoMidia (aba Converter)
    info_origem: str = ""  # ex.: "H.264 1920x1080 30 fps · AAC"
    info_saida: str = ""  # ex.: "H.264 · AAC (copiado)"


@dataclass(frozen=True)
class Opcoes:
    pasta: Path
    formato: str = "video"  # "video" (MP4) ou "audio" (MP3)
    altura: int | None = None  # None = melhor disponível
    subpasta: str = ""  # usada para playlists
    conexoes: int = 4  # pedaços (fragmentos HLS/DASH) baixados ao mesmo tempo
    pausa: str = "curta"  # "nenhuma", "curta" (3-8 s) ou "longa" (20-40 s) entre vídeos de uma lista
    cookies_arquivo: str = ""  # caminho do cookies.txt importado do navegador ("" = não usar)
    estrategia: int = 0  # 0 = padrão; 1..3 = alternativas usadas só ao repetir um 403


QUALIDADES: list[tuple[str, int | None]] = [
    ("Melhor disponível", None),
    ("1080p", 1080),
    ("720p", 720),
    ("480p", 480),
    ("360p", 360),
]

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def limpar_ansi(texto: str) -> str:
    return _ANSI.sub("", texto)


CONEXOES_MIN, CONEXOES_MAX, CONEXOES_PADRAO = 1, 8, 4
PAUSAS: dict[str, tuple[float, float]] = {"nenhuma": (0.0, 0.0), "curta": (3.0, 8.0), "longa": (20.0, 40.0)}
ROTULOS_PAUSA: list[tuple[str, str]] = [
    ("Sem pausa", "nenhuma"), ("Pausa curta (3–8 s)", "curta"), ("Pausa longa (20–40 s)", "longa")]
LIMITE_ANTIROBO = 3  # erros anti-robô seguidos que interrompem a lista


def limitar_conexoes(valor: int) -> int:
    try:
        return max(CONEXOES_MIN, min(CONEXOES_MAX, int(valor)))
    except (TypeError, ValueError):
        return CONEXOES_PADRAO


def pausa_entre_videos(modo: str = "curta", sorteio=random.random) -> float:
    """Segundos de espera entre dois vídeos, para não parecer um robô disparando pedidos."""
    minimo, maximo = PAUSAS.get(modo, PAUSAS["curta"])
    return minimo + (maximo - minimo) * sorteio()


# Alternativas tentadas, em ordem, quando o mesmo vídeo continua dando 403.
ESTRATEGIAS: dict[int, str] = {
    0: "padrão (melhor vídeo + melhor áudio)",
    1: "H.264 em vez de AV1",
    2: "vídeo em HLS (m3u8)",
    3: "outro cliente do YouTube (web_safari)",
}
ESTRATEGIAS_DE_REPETICAO = (1, 2, 3)
ESPERA_ENTRE_ESTRATEGIAS_S = 10.0


def erro_antirobo(motivo: str) -> bool:
    """O YouTube pediu verificação anti-robô: insistir só piora; é melhor parar e esperar."""
    return "anti-robô" in motivo


def erro_transitorio(motivo: str) -> bool:
    """403 e 429 do YouTube costumam sumir depois de esperar um pouco: vale repetir uma vez."""
    return "403" in motivo or "429" in motivo


LIMITE_USO_MIN, LIMITE_USO_MAX = 10, 100


def pausa_para_limite(trabalhou_s: float, limite_pct: int) -> float:
    """Duty cycle: depois de trabalhar `t` s, dorme t*(100/L - 1) s; a média de uso fica em L %.

    Não é um teto rígido: o uso alterna entre rajadas de 100 % e pausas.
    """
    limite = max(LIMITE_USO_MIN, min(LIMITE_USO_MAX, int(limite_pct)))
    if limite >= LIMITE_USO_MAX or trabalhou_s <= 0:
        return 0.0
    return trabalhou_s * (100 / limite - 1)


def formatar_duracao(segundos: int | None) -> str:
    if segundos is None:
        return "—"
    segundos = int(segundos)
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def formatar_velocidade(bytes_por_s: float | None) -> str:
    if not bytes_por_s:
        return ""
    valor = float(bytes_por_s)
    for unidade in ("B/s", "KB/s", "MB/s", "GB/s"):
        if valor < 1024 or unidade == "GB/s":
            return f"{valor:.1f} {unidade}"
        valor /= 1024
    return ""


def formatar_tamanho(bytes_total: int | None) -> str:
    if bytes_total is None:
        return ""
    valor = float(max(0, bytes_total))
    for unidade in ("B", "KB", "MB", "GB", "TB"):
        if valor < 1024 or unidade == "TB":
            return f"{valor:.1f} {unidade}" if unidade != "B" else f"{int(valor)} B"
        valor /= 1024
    return ""


def formatar_eta(segundos: float | None) -> str:
    if segundos is None:
        return ""
    return formatar_duracao(int(segundos))


def nome_seguro(texto: str, limite: int = 80) -> str:
    """Nome válido para pasta/arquivo no Windows."""
    limpo = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", texto).strip(" .")
    return limpo[:limite].strip(" .") or "playlist"


def _inteiro(valor) -> int | None:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def itens_de_info(info: dict, url_origem: str) -> tuple[str | None, list[Item], int]:
    """Converte o dicionário do yt-dlp em itens.

    Retorna (título da playlist ou None, itens, quantidade ignorada).
    Entradas None (vídeos privados/removidos) são ignoradas.
    """
    entradas = info.get("entries")
    if entradas is None:
        url = info.get("webpage_url") or info.get("original_url") or url_origem
        item = Item(
            titulo=info.get("title") or url,
            url=url,
            duracao=_inteiro(info.get("duration")),
            id=str(info.get("id") or ""),
        )
        return None, [item], 0

    entradas = list(entradas)
    itens: list[Item] = []
    for e in entradas:
        if not e:
            continue
        url = e.get("url") or e.get("webpage_url") or e.get("original_url")
        if not url:
            continue
        itens.append(
            Item(
                titulo=e.get("title") or url,
                url=url,
                duracao=_inteiro(e.get("duration")),
                id=str(e.get("id") or ""),
            )
        )
    return info.get("title"), itens, len(entradas) - len(itens)


# (trecho da mensagem em minúsculas, explicação curta)
_REGRAS_ERRO: list[tuple[tuple[str, ...], str]] = [
    (("private video",), "Vídeo privado"),
    (("cookies.txt não encontrado",), "Arquivo cookies.txt não encontrado ou inválido (escolha-o de novo)"),
    (("not a bot", "confirm you’re not a bot", "confirm you're not a bot"),
     "O site pediu verificação anti-robô (talvez precise de cookies)"),
    (("confirm your age", "age-restricted", "age restricted"),
     "Restrição de idade (exige login)"),
    (("http error 503", "service temporarily unavailable"),
     "Servidor do link indisponível temporariamente (HTTP 503): tente novamente mais tarde"),
    (("http error 429", "too many requests"), "Muitas requisições (429): aguarde um pouco"),
    (("http error 403",), "Acesso negado (403): tente atualizar o yt-dlp"),
    (("http error 404", "video unavailable", "this video is unavailable",
      "has been removed", "no longer available"), "Vídeo indisponível ou removido"),
    (("not available in your country", "geo restricted", "geo-restricted",
      "blocked it in your country"), "Bloqueado na sua região"),
    (("ffmpeg is not installed", "ffmpeg not found", "ffprobe and ffmpeg not found",
      "ffmpeg could not be found"), "ffmpeg não encontrado"),
    (("unsupported url",), "Link não suportado"),
    (("requested format is not available",), "Formato/qualidade pedido não existe para este vídeo"),
    (("no space left",), "Disco cheio"),
    (("permission denied",), "Sem permissão para gravar na pasta"),
    (("unable to download webpage", "urlerror", "getaddrinfo", "temporary failure",
      "timed out", "connection reset", "connection refused", "network is unreachable"),
     "Falha de rede"),
    (("extracted extension", "unsafe file extension"),
     "Link direto com extensão incompatível; use o endereço direto do arquivo MP4"),
    (("invalid argument", "unable to open for writing"),
     "Nome de arquivo inválido ou caminho muito longo; verifique o destino"),
]


def classificar_erro(mensagem: str) -> str:
    texto = limpar_ansi(mensagem).lower()
    for trechos, explicacao in _REGRAS_ERRO:
        if any(t in texto for t in trechos):
            return explicacao
    return "Erro não identificado (veja o detalhe)"

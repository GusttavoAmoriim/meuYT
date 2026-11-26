"""Relatório de erro copiável. Python puro."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .dominio import Item, Status, limpar_ansi

_PARAMS_SENSIVEIS = re.compile(
    r"([?&](?:[a-z_]*token|key|sig|signature|password|pass|auth|session)[a-z_]*=)[^&\s'\"]+",
    re.IGNORECASE,
)
# links de download do googlevideo carregam o seu IP e identificadores da sessão
_PARAMS_REDE = re.compile(r"([?&](?:ip|lsig|bui|spc|vprv|ei)=)[^&\s'\"]+", re.IGNORECASE)
_CABECALHOS = re.compile(
    r"(?im)\b(authorization|cookie|set-cookie|x-[a-z-]*token)\s*[:=]\s*.*$"
)
_ARQ_COOKIES = re.compile(r"""(?i)([^\s'"\[\],]*cookies?[^\s'"\[\],]*\.(?:txt|sqlite|json))""")


def ocultar_sensiveis(texto: str) -> str:
    """Remove tokens, cookies e o nome de usuário do caminho pessoal."""
    texto = limpar_ansi(texto)
    texto = _PARAMS_SENSIVEIS.sub(r"\1<oculto>", texto)
    texto = _PARAMS_REDE.sub(r"\1<oculto>", texto)
    texto = _CABECALHOS.sub(lambda m: f"{m.group(1)}: <oculto>", texto)
    texto = _ARQ_COOKIES.sub("<arquivo de cookies>", texto)
    for casa in {str(Path.home()), str(Path.home()).replace("\\", "/")}:
        if casa and casa not in ("/", "."):
            texto = texto.replace(casa, "~")
    return texto


def gerar(
    ambiente: dict[str, str],
    itens: list[Item],
    log_linhas: list[str],
    erro_geral: str = "",
) -> str:
    partes = [
        "=== Relatório de erro do MeuYT ===",
        f"Gerado em: {datetime.now():%Y-%m-%d %H:%M:%S}",
        "",
        "[Ambiente]",
        *[f"{chave}: {valor}" for chave, valor in ambiente.items()],
    ]
    if erro_geral:
        partes += ["", "[Erro geral]", erro_geral]
    com_erro = [i for i in itens if i.status == Status.ERRO]
    partes += ["", f"[Itens com erro: {len(com_erro)} de {len(itens)}]"]
    for i in com_erro:
        partes += [f"- {i.titulo}", f"  URL: {i.url}", f"  Motivo: {i.motivo}"]
        if i.detalhe:
            partes += ["  Detalhe:", *[f"    {ln}" for ln in i.detalhe.splitlines()]]
    partes += ["", "[Últimas linhas do log]", *log_linhas[-200:]]
    return ocultar_sensiveis("\n".join(partes))

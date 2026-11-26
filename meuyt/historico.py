"""Histórico de downloads: Python puro (sem PyQt6 e sem yt-dlp).

Cada playlist vira um arquivo JSON com o estado de cada vídeo. O arquivo é gravado a cada mudança
de estado, então sobrevive a um desligamento no susto. O que vale como "Concluído" é sempre
conferido no disco: se o arquivo sumiu, o vídeo volta a ser Pendente.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .dominio import Item, Status, nome_seguro

log = logging.getLogger("meuyt")

VERSAO_FORMATO = 1
_EM_ANDAMENTO = {Status.BAIXANDO.value, Status.PROCESSANDO.value}


# ------------------------------------------------------------------ pastas
def _normalizar_nome(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip().casefold()


def resolver_destino(pasta: Path, subpasta: str) -> Path:
    """Decide onde salvar uma playlist, sem repetir o nome da pasta.

    - sem subpasta (vídeo único): a própria pasta;
    - se `pasta/subpasta` já existe: continua nela (não perde o que já foi baixado);
    - se a pasta escolhida já tem o nome da playlist: usa a própria pasta;
    - senão: `pasta/subpasta`.
    """
    if not subpasta:
        return pasta
    filha = pasta / subpasta
    if filha.is_dir():
        return filha
    if _normalizar_nome(pasta.name) == _normalizar_nome(subpasta):
        return pasta
    return filha


def pastas_candidatas(pasta: Path, subpasta: str, destino: Path) -> list[Path]:
    """Pastas onde procurar arquivos já baixados (destino atual e locais de versões antigas)."""
    vistos: list[Path] = []
    for p in (destino, pasta / subpasta if subpasta else pasta, pasta):
        if p not in vistos:
            vistos.append(p)
    return vistos


_ARQ_FINAL = re.compile(r"\[([^\[\]]+)\]\.(mp4|mp3)$", re.IGNORECASE)


def varrer_pastas(pastas: list[Path], formato: str) -> dict[str, str]:
    """Mapeia id do vídeo -> caminho do arquivo final já baixado.

    Ignora temporários (`.part`, `.ytdl`) e as partes antes da junção (`[id].f616.mp4`).
    """
    ext = "mp3" if formato == "audio" else "mp4"
    achados: dict[str, str] = {}
    for pasta in pastas:
        try:
            entradas = list(os.scandir(pasta))
        except OSError:
            continue
        for e in entradas:
            m = _ARQ_FINAL.search(e.name)
            if m and m.group(2).lower() == ext and e.is_file():
                achados.setdefault(m.group(1), e.path)
    return achados


# ---------------------------------------------------------------- registro
@dataclass
class ItemRegistro:
    id: str
    url: str
    titulo: str
    duracao: int | None = None
    status: str = Status.PENDENTE.value
    arquivo: str = ""
    motivo: str = ""


@dataclass
class Registro:
    chave: str
    url: str
    titulo: str
    pasta_base: str
    destino: str
    formato: str = "video"
    altura: int | None = None
    criado: str = ""
    atualizado: str = ""
    itens: list[ItemRegistro] = field(default_factory=list)

    def contagem(self) -> dict[str, int]:
        c = {"total": len(self.itens), "concluidos": 0, "erros": 0, "pendentes": 0}
        for i in self.itens:
            if i.status == Status.CONCLUIDO.value:
                c["concluidos"] += 1
            elif i.status == Status.ERRO.value:
                c["erros"] += 1
            else:
                c["pendentes"] += 1
        return c

    def resumo(self) -> str:
        c = self.contagem()
        texto = f"{c['concluidos']} de {c['total']} concluídos"
        if c["erros"]:
            texto += f" · {c['erros']} com erro"
        return texto

    def completo(self) -> bool:
        return bool(self.itens) and self.contagem()["concluidos"] == len(self.itens)


def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def chave_de(url: str) -> str:
    """Mesma playlist = mesma chave, mesmo que o link traga parâmetros diferentes (&si=...)."""
    url = url.strip()
    try:
        lista = parse_qs(urlparse(url).query).get("list", [""])[0]
    except ValueError:
        lista = ""
    base = f"list:{lista}" if lista else url
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def item_registro(item: Item) -> ItemRegistro:
    return ItemRegistro(
        id=item.id, url=item.url, titulo=item.titulo, duracao=item.duracao,
        status=item.status.value, arquivo=item.arquivo, motivo=item.motivo,
    )


def novo_registro(url: str, titulo: str, itens: list[Item], pasta_base: Path, destino: Path,
                  formato: str, altura: int | None) -> Registro:
    return Registro(
        chave=chave_de(url), url=url.strip(), titulo=titulo, pasta_base=str(pasta_base),
        destino=str(destino), formato=formato, altura=altura, criado=agora(), atualizado=agora(),
        itens=[item_registro(i) for i in itens],
    )


def _chave_item(id_: str, url: str) -> str:
    return id_ or url


def aplicar_ao_registro(registro: Registro | None, itens: list[Item],
                        existentes: dict[str, str]) -> int:
    """Marca nos itens o que já foi baixado. Devolve quantos já estavam concluídos.

    Vale o disco: concluído só se o arquivo existe (achado pela varredura da pasta, pelo
    id no nome, ou pelo caminho gravado no registro). Erros do registro continuam visíveis.
    Vídeos já concluídos são desmarcados; os que faltam ficam marcados.
    """
    antigos = {_chave_item(i.id, i.url): i for i in (registro.itens if registro else [])}
    concluidos = 0
    for it in itens:
        chave = _chave_item(it.id, it.url)
        arquivo = existentes.get(it.id, "") if it.id else ""
        anterior = antigos.get(chave)
        if not arquivo and anterior and anterior.status == Status.CONCLUIDO.value \
                and anterior.arquivo and Path(anterior.arquivo).is_file():
            arquivo = anterior.arquivo
        if arquivo:
            it.status, it.progresso, it.arquivo, it.marcado = Status.CONCLUIDO, 100, arquivo, False
            it.motivo = it.detalhe = ""
            concluidos += 1
            continue
        it.marcado = True
        it.status, it.progresso, it.arquivo = Status.PENDENTE, 0, ""
        if anterior and anterior.status == Status.ERRO.value:
            it.status, it.motivo = Status.ERRO, anterior.motivo
    return concluidos


def sincronizar(registro: Registro, itens: list[Item]) -> None:
    """Copia o estado atual dos itens da tela para o registro."""
    registro.itens = [item_registro(i) for i in itens]
    registro.atualizado = agora()


def itens_do_registro(registro: Registro) -> list[Item]:
    return [Item(titulo=i.titulo, url=i.url, duracao=i.duracao, id=i.id) for i in registro.itens]


# -------------------------------------------------------------- repositório
class RepositorioHistorico:
    """Um arquivo JSON por playlist em `pasta`, mais `downloads.txt` com o diário de eventos."""

    def __init__(self, pasta: Path) -> None:
        self.pasta = pasta

    def _arquivo(self, chave: str) -> Path:
        return self.pasta / f"{chave}.json"

    @property
    def diario(self) -> Path:
        return self.pasta / "downloads.txt"

    def salvar(self, registro: Registro) -> None:
        self.pasta.mkdir(parents=True, exist_ok=True)
        dados = {"versao_formato": VERSAO_FORMATO, **asdict(registro)}
        destino = self._arquivo(registro.chave)
        temp = destino.with_suffix(".json.tmp")
        temp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, destino)  # troca atômica: nunca fica um arquivo pela metade

    def carregar(self, chave: str) -> Registro | None:
        arq = self._arquivo(chave)
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
            itens = [ItemRegistro(**i) for i in dados.pop("itens", [])]
            dados.pop("versao_formato", None)
            registro = Registro(**dados, itens=itens)
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Histórico ilegível (%s): %s", arq.name, exc)
            return None
        for i in registro.itens:  # o app pode ter sido fechado no meio: não existe "baixando" ao abrir
            if i.status in _EM_ANDAMENTO:
                i.status = Status.PENDENTE.value
        return registro

    def listar(self) -> list[Registro]:
        if not self.pasta.is_dir():
            return []
        registros = [r for r in (self.carregar(a.stem) for a in self.pasta.glob("*.json")) if r]
        return sorted(registros, key=lambda r: r.atualizado, reverse=True)

    def excluir(self, chave: str) -> None:
        try:
            self._arquivo(chave).unlink()
        except OSError:
            pass

    def anotar(self, evento: str, titulo: str, detalhe: str = "") -> None:
        """Acrescenta uma linha ao diário: data, evento (INICIADO/CONCLUIDO/ERRO/CANCELADO) e título."""
        linha = f"{agora()}  {evento:<10} {titulo}" + (f"  | {detalhe}" if detalhe else "")
        try:
            self.pasta.mkdir(parents=True, exist_ok=True)
            with open(self.diario, "a", encoding="utf-8") as f:
                f.write(linha + "\n")
        except OSError as exc:
            log.warning("Não foi possível gravar o diário de downloads: %s", exc)


def subpasta_da_colecao(titulo: str, total_itens: int) -> str:
    return nome_seguro(titulo) if titulo and total_itens > 1 else ""

"""Aba 'Áudio': extrai o áudio de vídeos para MP3."""

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .audio import BITRATE_PADRAO, BITRATES
from .conversao import EXTENSOES_VIDEO, InfoMidia, resumo_origem
from .dominio import Item, Status
from .modelos import BarraProgressoDelegate, ModeloItens

log = logging.getLogger("meuyt")

_FINAIS = (Status.CONCLUIDO, Status.ERRO, Status.CANCELADO)
_VAZIO = "Adicione vídeos (ou arraste para cá). O MP3 fica na pasta do vídeo, com o mesmo nome."


class AbaAudio(QWidget):
    def __init__(self, servico, config: QSettings, inspecao=None, parent=None) -> None:
        super().__init__(parent)
        self.servico, self._config = servico, config
        from .servicos import ServicoInspecao
        self.inspecao = inspecao or ServicoInspecao()
        self.modelo = ModeloItens("Vídeo", com_codecs=True)
        self._total = self._finalizados = self._pct_atual = 0
        self.setAcceptDrops(True)

        self.bt_adicionar = QPushButton("Adicionar vídeos…")
        self.bt_remover = QPushButton("Remover selecionados")
        self.bt_limpar = QPushButton("Limpar lista")
        self.combo_qualidade = QComboBox()
        for kbps in BITRATES:
            self.combo_qualidade.addItem(f"{kbps} kbps", kbps)
        salvo = int(config.value("audio_kbps", BITRATE_PADRAO))
        self.combo_qualidade.setCurrentIndex(max(self.combo_qualidade.findData(salvo), 0))
        self.combo_qualidade.setToolTip("Maior = mais qualidade e arquivo maior. 192 kbps é um bom ponto para voz e música.")
        self.label_saida = QLabel()
        self.label_saida.setWordWrap(True)

        self.tabela = QTableView()
        self.tabela.setModel(self.modelo)
        self.tabela.setItemDelegateForColumn(self.modelo.coluna("progresso"), BarraProgressoDelegate(self.tabela))
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.verticalHeader().hide()
        cab = self.tabela.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cab.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabela.setColumnWidth(self.modelo.coluna("progresso"), 150)

        self.barra_total = QProgressBar()
        self.barra_total.setFormat("Total: %p%")
        self.bt_extrair = QPushButton("Extrair áudio")
        self.bt_extrair.setObjectName("primary")
        self.bt_extrair.setEnabled(False)
        self.bt_cancelar = QPushButton("Cancelar")
        self.bt_cancelar.setObjectName("stop")
        self.bt_cancelar.setEnabled(False)
        self.label_resumo = QLabel(_VAZIO)
        self.label_resumo.setWordWrap(True)

        topo = QHBoxLayout()
        for w in (self.bt_adicionar, self.bt_remover, self.bt_limpar):
            topo.addWidget(w)
        topo.addStretch(1)
        op = QHBoxLayout()
        op.addWidget(QLabel("Qualidade do MP3:"))
        op.addWidget(self.combo_qualidade)
        op.addStretch(1)
        base = QHBoxLayout()
        base.addWidget(self.barra_total, 1)
        base.addWidget(self.bt_extrair)
        base.addWidget(self.bt_cancelar)
        lay = QVBoxLayout(self)
        lay.addLayout(topo)
        lay.addLayout(op)
        lay.addWidget(self.label_saida)
        lay.addWidget(self.tabela, 1)
        lay.addLayout(base)
        lay.addWidget(self.label_resumo)

        self.bt_adicionar.clicked.connect(self.escolher_arquivos)
        self.bt_remover.clicked.connect(self.remover_selecionados)
        self.bt_limpar.clicked.connect(lambda: self._definir_itens([]))
        self.bt_extrair.clicked.connect(self.extrair)
        self.bt_cancelar.clicked.connect(self.cancelar)
        self.combo_qualidade.currentIndexChanged.connect(self._atualizar_textos)
        self.inspecao.info.connect(self._info_pronta)
        self.servico.progresso.connect(self._progresso)
        self.servico.status.connect(self._status)
        self.servico.duracao.connect(self.modelo.atualizar_duracao)
        self.servico.terminado.connect(self._terminado)
        self._atualizar_textos()

    # ----------------------------------------------------------- arquivos
    def kbps(self) -> int:
        return int(self.combo_qualidade.currentData() or BITRATE_PADRAO)

    def adicionar_arquivos(self, caminhos: list[str]) -> int:
        existentes = {i.url for i in self.modelo.itens}
        novos = []
        for c in caminhos:
            p = Path(c)
            if p.suffix.lower() in EXTENSOES_VIDEO and p.is_file() and str(p) not in existentes:
                novos.append(Item(titulo=p.name, url=str(p)))
                existentes.add(str(p))
        if novos:
            self._definir_itens(self.modelo.itens + novos)
            self.inspecao.inspecionar([i.url for i in novos])
        return len(novos)

    def escolher_arquivos(self) -> None:
        filtro = "Vídeos (" + " ".join(f"*{e}" for e in EXTENSOES_VIDEO) + ");;Todos os arquivos (*)"
        arquivos, _ = QFileDialog.getOpenFileNames(
            self, "Escolher vídeos", self._config.value("audio_pasta", ""), filtro)
        if arquivos:
            self._config.setValue("audio_pasta", str(Path(arquivos[0]).parent))
            self.adicionar_arquivos(arquivos)

    def remover_selecionados(self) -> None:
        linhas = {i.row() for i in self.tabela.selectionModel().selectedRows()}
        self._definir_itens([i for n, i in enumerate(self.modelo.itens) if n not in linhas])

    def _definir_itens(self, itens: list[Item]) -> None:
        if self.servico.ocupado:
            return
        self.modelo.set_itens(itens)
        self.bt_extrair.setEnabled(bool(itens))
        self.barra_total.setValue(0)
        self.label_resumo.setText(f"{len(itens)} vídeo(s) na lista." if itens else _VAZIO)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        self.adicionar_arquivos([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    # ---------------------------------------------------------- textos
    def _info_pronta(self, caminho: str, info: InfoMidia) -> None:
        for n, item in enumerate(self.modelo.itens):
            if item.url == caminho:
                item.midia = info
                item.info_origem = resumo_origem(info)
                item.info_saida = f"MP3 {self.kbps()} kbps" if info.audio else "Sem áudio"
                if info.duracao:
                    item.duracao = int(info.duracao)
                self.modelo.avisar_linha(n)

    def _atualizar_textos(self, *_args) -> None:
        kbps = self.kbps()
        self.label_saida.setText(
            f"Saída: MP3 de {kbps} kbps, ao lado do vídeo, com o mesmo nome (.mp3). "
            "Se já existir, ganha final _1, _2…")
        for n, item in enumerate(self.modelo.itens):
            if item.midia is not None and item.midia.audio:
                item.info_saida = f"MP3 {kbps} kbps"
                self.modelo.avisar_linha(n)

    # ----------------------------------------------------------- extração
    def extrair(self) -> None:
        marcados = self.modelo.marcados()
        if not marcados:
            self.label_resumo.setText("Marque pelo menos um vídeo.")
            return
        kbps = self.kbps()
        self._config.setValue("audio_kbps", kbps)
        self.modelo.reiniciar([n for n, _ in marcados])
        self._total, self._finalizados, self._pct_atual = len(marcados), 0, 0
        self.barra_total.setValue(0)
        self._ocupado(True)
        self.label_resumo.setText(f"Extraindo áudio de {len(marcados)} vídeo(s)…")
        self.servico.iniciar([(n, i.url) for n, i in marcados], kbps)

    def cancelar(self) -> None:
        self.servico.cancelar()
        self.bt_cancelar.setEnabled(False)
        self.label_resumo.setText("Cancelando…")

    def _progresso(self, linha: int, pct: int, texto: str) -> None:
        self.modelo.atualizar_progresso(linha, pct)
        self._pct_atual = pct
        self._atualizar_total()

    def _status(self, linha: int, status: str, motivo: str, detalhe: str, arquivo: str) -> None:
        self.modelo.atualizar_status(linha, status, motivo, detalhe, arquivo)
        if Status(status) in _FINAIS:
            self._finalizados += 1
            self._pct_atual = 0
            self._atualizar_total()

    def _atualizar_total(self) -> None:
        if self._total:
            self.barra_total.setValue(int((self._finalizados * 100 + self._pct_atual) / self._total))

    def _terminado(self, ok: int, erros: int, cancelados: int) -> None:
        self._ocupado(False)
        if ok and not erros and not cancelados:
            self.barra_total.setValue(100)
        dica = " Veja a coluna Status ou use “Copiar relatório de erro”." if erros else ""
        self.label_resumo.setText(f"Concluídos: {ok} · Erros: {erros} · Cancelados: {cancelados}.{dica}")

    def _ocupado(self, ocupado: bool) -> None:
        for w in (self.bt_adicionar, self.bt_remover, self.bt_limpar, self.combo_qualidade):
            w.setEnabled(not ocupado)
        self.bt_extrair.setEnabled(not ocupado and bool(self.modelo.itens))
        self.bt_cancelar.setEnabled(ocupado)
        self.modelo.bloquear(ocupado)
        self.setAcceptDrops(not ocupado)

    def info_para_relatorio(self) -> dict[str, str]:
        return {"Áudio (extração)": f"MP3 {self.kbps()} kbps"}

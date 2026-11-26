"""Aba 'Converter': converte vídeos para MP4 H.264, com escolha de CPU/GPU e barra de progresso."""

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
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .conversao import CPU, EXTENSOES_VIDEO, Encoder, InfoMidia, resumo_origem, resumo_saida
from .dominio import LIMITE_USO_MAX, LIMITE_USO_MIN, Item, Status
from .modelos import BarraProgressoDelegate, ModeloItens

log = logging.getLogger("meuyt")

_FINAIS = (Status.CONCLUIDO, Status.ERRO, Status.CANCELADO)


class AbaConversao(QWidget):
    def __init__(self, conversao, deteccao, config: QSettings, inspecao=None, parent=None) -> None:
        super().__init__(parent)
        self.conversao, self.deteccao, self._config = conversao, deteccao, config
        from .servicos import ServicoInspecao
        self.inspecao = inspecao or ServicoInspecao()
        self.modelo = ModeloItens("Arquivo", com_codecs=True)
        self._total = self._finalizados = 0
        self._pct_atual = 0
        self.setAcceptDrops(True)

        self.bt_adicionar = QPushButton("Adicionar vídeos…")
        self.bt_remover = QPushButton("Remover selecionados")
        self.bt_limpar = QPushButton("Limpar lista")
        self.combo_encoder = QComboBox()
        self.combo_encoder.addItem(CPU.nome, CPU)
        self.bt_detectar = QPushButton("Detectar GPU")
        self.spin_qualidade = QSpinBox()
        self.spin_qualidade.setRange(16, 35)
        self.spin_qualidade.setValue(int(config.value("conv_qualidade", 22)))
        self.spin_qualidade.setToolTip("CRF (CPU) / CQ (GPU). Menor = melhor qualidade e arquivo maior. 22 é um bom ponto.")
        self.spin_limite = QSpinBox()
        self.spin_limite.setRange(LIMITE_USO_MIN, LIMITE_USO_MAX)
        self.spin_limite.setSingleStep(5)
        self.spin_limite.setSuffix(" %")
        self.spin_limite.setValue(int(self._config.value("conv_limite_uso", 50)))  # padrão: 50 %
        self.spin_limite.setToolTip(
            "Média de uso da GPU/CPU. O app pausa o ffmpeg entre etapas, então o uso alterna entre "
            "rajadas de 100 % e pausas (a média fica no valor escolhido). 100 % = sem limite. "
            "Para um teto rígido da placa, use o limite de potência (nvidia-smi -pl ou MSI Afterburner).")
        self.label_limite = QLabel("Média, com rajadas de 100 %. Teto rígido: limite de potência da placa.")
        self.label_limite.setStyleSheet("color: gray;")
        self.label_saida = QLabel()
        self.label_saida.setWordWrap(True)
        self.label_motivos = QLabel()
        self.label_motivos.setWordWrap(True)
        self.label_motivos.setStyleSheet("color: #b26a00;")
        self.label_motivos.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label_motivos.hide()
        self.label_gpu = QLabel("Clique em “Detectar GPU” para procurar placas de vídeo. Por padrão usa a CPU.")
        self.label_gpu.setWordWrap(True)

        self.tabela = QTableView()
        self.tabela.setModel(self.modelo)
        col_prog = self.modelo.coluna("progresso")
        self.tabela.setItemDelegateForColumn(col_prog, BarraProgressoDelegate(self.tabela))
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.verticalHeader().hide()
        cab = self.tabela.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cab.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabela.setColumnWidth(col_prog, 150)

        self.barra_total = QProgressBar()
        self.barra_total.setFormat("Total: %p%")
        self.bt_converter = QPushButton("Converter")
        self.bt_converter.setObjectName("primary")
        self.bt_converter.setEnabled(False)
        self.bt_cancelar = QPushButton("Cancelar")
        self.bt_cancelar.setObjectName("stop")
        self.bt_cancelar.setEnabled(False)
        self.label_resumo = QLabel(
            "Adicione vídeos (ou arraste para cá). O resultado fica na pasta do original, com final _1.")
        self.label_resumo.setWordWrap(True)

        topo = QHBoxLayout()
        for w in (self.bt_adicionar, self.bt_remover, self.bt_limpar):
            topo.addWidget(w)
        topo.addStretch(1)
        op = QHBoxLayout()
        op.addWidget(QLabel("Codificador:"))
        op.addWidget(self.combo_encoder, 1)
        op.addWidget(self.bt_detectar)
        op.addWidget(QLabel("Qualidade:"))
        op.addWidget(self.spin_qualidade)
        op2 = QHBoxLayout()
        op2.addWidget(QLabel("Limite de uso:"))
        op2.addWidget(self.spin_limite)
        op2.addWidget(self.label_limite, 1)
        base = QHBoxLayout()
        base.addWidget(self.barra_total, 1)
        base.addWidget(self.bt_converter)
        base.addWidget(self.bt_cancelar)
        lay = QVBoxLayout(self)
        lay.addLayout(topo)
        lay.addLayout(op)
        lay.addLayout(op2)
        lay.addWidget(self.label_gpu)
        lay.addWidget(self.label_motivos)
        lay.addWidget(self.label_saida)
        lay.addWidget(self.tabela, 1)
        lay.addLayout(base)
        lay.addWidget(self.label_resumo)

        self.bt_adicionar.clicked.connect(self.escolher_arquivos)
        self.bt_remover.clicked.connect(self.remover_selecionados)
        self.bt_limpar.clicked.connect(lambda: self._definir_itens([]))
        self.bt_detectar.clicked.connect(self.detectar_gpu)
        self.bt_converter.clicked.connect(self.converter)
        self.bt_cancelar.clicked.connect(self.cancelar)
        self.combo_encoder.currentIndexChanged.connect(self._guardar_encoder)
        self.combo_encoder.currentIndexChanged.connect(self._atualizar_textos)
        self.spin_qualidade.valueChanged.connect(self._atualizar_textos)
        self.spin_limite.valueChanged.connect(self._atualizar_textos)
        self.inspecao.info.connect(self._info_pronta)
        self._atualizar_textos()
        self.deteccao.concluido.connect(self._deteccao_ok)
        self.deteccao.falhou.connect(self._deteccao_falhou)
        self.conversao.progresso.connect(self._progresso)
        self.conversao.status.connect(self._status)
        self.conversao.duracao.connect(self.modelo.atualizar_duracao)
        self.conversao.terminado.connect(self._terminado)

    # ----------------------------------------------------------- arquivos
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
            self, "Escolher vídeos", self._config.value("conv_pasta", ""), filtro)
        if arquivos:
            self._config.setValue("conv_pasta", str(Path(arquivos[0]).parent))
            self.adicionar_arquivos(arquivos)

    def remover_selecionados(self) -> None:
        linhas = {i.row() for i in self.tabela.selectionModel().selectedRows()}
        self._definir_itens([i for n, i in enumerate(self.modelo.itens) if n not in linhas])

    def _definir_itens(self, itens: list[Item]) -> None:
        if self.conversao.ocupado:
            return
        self.modelo.set_itens(itens)
        self.bt_converter.setEnabled(bool(itens))
        self.barra_total.setValue(0)
        self.label_resumo.setText(f"{len(itens)} vídeo(s) na lista." if itens else
                                  "Adicione vídeos (ou arraste para cá). O resultado fica na pasta do original, com final _1.")

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        self.adicionar_arquivos([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    # ---------------------------------------------------------- codecs
    def _info_pronta(self, caminho: str, info: InfoMidia) -> None:
        """Chegou a leitura do vídeo: mostra codec/resolução atuais e o que será gerado."""
        for n, item in enumerate(self.modelo.itens):
            if item.url == caminho:
                item.midia = info
                item.info_origem = resumo_origem(info)
                item.info_saida = resumo_saida(info)
                if info.duracao:
                    item.duracao = int(info.duracao)
                self.modelo.avisar_linha(n)
        self.tabela.resizeColumnsToContents()
        self.tabela.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)

    def _atualizar_textos(self, *_args) -> None:
        enc, q = self.encoder_atual(), self.spin_qualidade.value()
        limite = self.spin_limite.value()
        ritmo = f"uso médio limitado a {limite} %" if limite < 100 else "sem limite de uso"
        self.label_saida.setText(
            f"Saída: MP4 com vídeo H.264 gerado por {enc.nome}, qualidade {q} ({ritmo}); "
            "áudio copiado sem perda. Fica ao lado do original, com final _1.")

    # ---------------------------------------------------------------- GPU
    def encoder_atual(self) -> Encoder:
        return self.combo_encoder.currentData() or CPU

    def detectar_gpu(self) -> None:
        self.bt_detectar.setEnabled(False)
        self.label_gpu.setText("Procurando placas de vídeo e testando cada uma (alguns segundos)…")
        self.deteccao.detectar()

    def _deteccao_ok(self, encoders: list, motivos: list | None = None) -> None:
        self.bt_detectar.setEnabled(True)
        self.label_motivos.setText("\n".join(motivos or []))
        self.label_motivos.setVisible(bool(motivos))
        salvo = self._config.value("conv_encoder", "")
        self.combo_encoder.blockSignals(True)
        self.combo_encoder.clear()
        for e in encoders:
            self.combo_encoder.addItem(e.nome, e)
        ids = [e.id for e in encoders]
        if salvo in ids:
            self.combo_encoder.setCurrentIndex(ids.index(salvo))
        elif len(encoders) > 1:
            self.combo_encoder.setCurrentIndex(1)  # primeira GPU que funcionou
        self.combo_encoder.blockSignals(False)
        self._atualizar_textos()  # o texto "Saída: ..." deve mostrar o codificador escolhido
        gpus = len(encoders) - 1
        self.label_gpu.setText(
            f"{gpus} GPU(s) utilizável(is) encontrada(s). Escolha o codificador na lista."
            if gpus else
            "Nenhuma GPU utilizável encontrada. Usando a CPU (veja abaixo por quê).")

    def _deteccao_falhou(self, motivo: str) -> None:
        self.bt_detectar.setEnabled(True)
        self.label_gpu.setText(motivo)

    def _guardar_encoder(self) -> None:
        self._config.setValue("conv_encoder", self.encoder_atual().id)

    # ----------------------------------------------------------- conversão
    def converter(self) -> None:
        marcados = self.modelo.marcados()
        if not marcados:
            self.label_resumo.setText("Marque pelo menos um vídeo.")
            return
        enc, qual = self.encoder_atual(), self.spin_qualidade.value()
        limite = self.spin_limite.value()
        self._config.setValue("conv_qualidade", qual)
        self._config.setValue("conv_limite_uso", limite)
        self.modelo.reiniciar([n for n, _ in marcados])
        self._total, self._finalizados, self._pct_atual = len(marcados), 0, 0
        self.barra_total.setValue(0)
        self._ocupado(True)
        self.label_resumo.setText(f"Convertendo {len(marcados)} vídeo(s) com {enc.nome}…")
        self.conversao.iniciar([(n, i.url) for n, i in marcados], enc, qual, limite)

    def cancelar(self) -> None:
        self.conversao.cancelar()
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
        for w in (self.bt_adicionar, self.bt_remover, self.bt_limpar, self.bt_detectar,
                  self.combo_encoder, self.spin_qualidade, self.spin_limite):
            w.setEnabled(not ocupado)
        self.bt_converter.setEnabled(not ocupado and bool(self.modelo.itens))
        self.bt_cancelar.setEnabled(ocupado)
        self.modelo.bloquear(ocupado)
        self.setAcceptDrops(not ocupado)

    def info_para_relatorio(self) -> dict[str, str]:
        return {"Codificador de vídeo": self.encoder_atual().nome,
                "Qualidade (conversão)": str(self.spin_qualidade.value()),
                "Limite de uso": f"{self.spin_limite.value()} %",
                "Saída": "MP4 · vídeo H.264 · áudio copiado"}

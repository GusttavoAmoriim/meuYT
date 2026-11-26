"""Modelo da tabela de itens (Model/View) e delegado da barra de progresso."""

from __future__ import annotations

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionProgressBar,
)

from .dominio import Item, Status, formatar_duracao

_ROTULOS = {"marca": "", "titulo": "Título", "origem": "Original", "saida": "Saída (será gerado)",
            "duracao": "Duração", "status": "Status", "progresso": "Progresso"}
# compatibilidade: posições do modelo padrão (sem as colunas de codec)
COL_MARCA, COL_TITULO, COL_DURACAO, COL_STATUS, COL_PROGRESSO = range(5)


class ModeloItens(QAbstractTableModel):
    def __init__(self, nome_coluna_titulo: str = "Título", com_codecs: bool = False) -> None:
        super().__init__()
        self._chaves = ["marca", "titulo"] + (["origem", "saida"] if com_codecs else []) \
            + ["duracao", "status", "progresso"]
        self._rotulos = dict(_ROTULOS, titulo=nome_coluna_titulo)
        self.itens: list[Item] = []
        self._bloqueado = False

    def coluna(self, chave: str) -> int:
        return self._chaves.index(chave)

    # --- interface obrigatória
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.itens)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._chaves)

    def headerData(self, secao, orientacao, papel=Qt.ItemDataRole.DisplayRole):
        if orientacao == Qt.Orientation.Horizontal and papel == Qt.ItemDataRole.DisplayRole:
            return self._rotulos[self._chaves[secao]]
        return None

    def data(self, index, papel=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item, chave = self.itens[index.row()], self._chaves[index.column()]
        if papel == Qt.ItemDataRole.CheckStateRole and chave == "marca":
            return Qt.CheckState.Checked if item.marcado else Qt.CheckState.Unchecked
        if papel == Qt.ItemDataRole.DisplayRole:
            if chave == "titulo":
                return item.titulo
            if chave == "origem":
                return item.info_origem or "lendo…"
            if chave == "saida":
                return item.info_saida or "MP4 · H.264"
            if chave == "duracao":
                return formatar_duracao(item.duracao)
            if chave == "status":
                return f"{item.status.value}: {item.motivo}" if item.motivo else item.status.value
        if papel == Qt.ItemDataRole.UserRole and chave == "progresso":
            return item.progresso
        if papel == Qt.ItemDataRole.ToolTipRole:
            if chave == "status" and item.detalhe:
                return "Duplo clique para ver o detalhe do erro"
            if chave == "status" and item.arquivo:
                return item.arquivo
            if chave == "titulo":
                return item.url
            if chave in ("origem", "saida"):
                return item.info_origem if chave == "origem" else item.info_saida
        if papel == Qt.ItemDataRole.ForegroundRole and chave == "status":
            if item.status == Status.ERRO:
                return QColor("#c62828")
            if item.status == Status.CONCLUIDO:
                return QColor("#2e7d32")
        return None

    def flags(self, index):
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self._chaves[index.column()] == "marca" and not self._bloqueado:
            base |= Qt.ItemFlag.ItemIsUserCheckable
        return base

    def setData(self, index, valor, papel=Qt.ItemDataRole.EditRole) -> bool:
        if papel == Qt.ItemDataRole.CheckStateRole and self._chaves[index.column()] == "marca":
            marcado = valor in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
            self.itens[index.row()].marcado = marcado
            self.dataChanged.emit(index, index, [papel])
            return True
        return False

    # --- operações do app
    def set_itens(self, itens: list[Item]) -> None:
        self.beginResetModel()
        self.itens = list(itens)
        self.endResetModel()

    def bloquear(self, bloqueado: bool) -> None:
        self._bloqueado = bloqueado
        if self.itens:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.itens) - 1, 0))

    def marcar_todos(self, marcado: bool) -> None:
        for i in self.itens:
            i.marcado = marcado
        if self.itens:
            c = self.coluna("marca")
            self.dataChanged.emit(self.index(0, c), self.index(len(self.itens) - 1, c),
                                  [Qt.ItemDataRole.CheckStateRole])

    def marcar_pendentes(self) -> None:
        """Marca só o que ainda não foi concluído."""
        for i in self.itens:
            i.marcado = i.status != Status.CONCLUIDO
        if self.itens:
            c = self.coluna("marca")
            self.dataChanged.emit(self.index(0, c), self.index(len(self.itens) - 1, c),
                                  [Qt.ItemDataRole.CheckStateRole])

    def marcados(self) -> list[tuple[int, Item]]:
        return [(n, i) for n, i in enumerate(self.itens) if i.marcado]

    def reiniciar(self, linhas: list[int]) -> None:
        for n in linhas:
            i = self.itens[n]
            i.status, i.progresso, i.motivo, i.detalhe, i.arquivo = Status.PENDENTE, 0, "", "", ""
            self._avisar_linha(n)

    def atualizar_status(self, linha: int, status: str, motivo: str = "",
                         detalhe: str = "", arquivo: str = "") -> None:
        if not 0 <= linha < len(self.itens):
            return
        i = self.itens[linha]
        i.status, i.motivo, i.detalhe = Status(status), motivo, detalhe
        if arquivo:
            i.arquivo = arquivo
        self._avisar_linha(linha)

    def atualizar_progresso(self, linha: int, pct: int) -> None:
        if not 0 <= linha < len(self.itens):
            return
        self.itens[linha].progresso = pct
        idx = self.index(linha, self.coluna("progresso"))
        self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.UserRole])

    def atualizar_duracao(self, linha: int, segundos: int) -> None:
        if 0 <= linha < len(self.itens):
            self.itens[linha].duracao = segundos
            self._avisar_linha(linha)

    def avisar_linha(self, linha: int) -> None:
        if 0 <= linha < len(self.itens):
            self._avisar_linha(linha)

    def _avisar_linha(self, linha: int) -> None:
        self.dataChanged.emit(self.index(linha, 0), self.index(linha, len(self._chaves) - 1))


class BarraProgressoDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index) -> None:
        pct = index.data(Qt.ItemDataRole.UserRole) or 0
        barra = QStyleOptionProgressBar()
        barra.rect = option.rect.adjusted(4, 4, -4, -4)
        barra.minimum, barra.maximum, barra.progress = 0, 100, int(pct)
        barra.text, barra.textVisible = f"{int(pct)}%", True
        QApplication.style().drawControl(QStyle.ControlElement.CE_ProgressBar, barra, painter)

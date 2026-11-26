"""Tema Katomart: claro e quente, vermelho coral como única cor de ação, cantos bem arredondados."""

from __future__ import annotations

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

PRIMARIA = "#D53C3D"
MUDO = "#7E7771"

# Ícones de linha (traçado Lucide, 24x24)
_ICONES = {
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/>'
                '<line x1="12" y1="15" x2="12" y2="3"/>',
    "film": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M3 7.5h4M3 12h18M3 16.5h4M17 3v18M17 7.5h4M17 16.5h4"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "music": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "square": '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1a1.7 1.7 0 0 1-2.4 2.4l-.1-.1a1.7 1.7 0 0 0-2.9 1.2v.2a1.7 1.7 0 0 1-3.4 0v-.2a1.7 1.7 0 0 0-2.9-1.2l-.1.1a1.7 1.7 0 0 1-2.4-2.4l.1-.1a1.7 1.7 0 0 0-1.2-2.9H4a1.7 1.7 0 0 1 0-3.4h.2a1.7 1.7 0 0 0 1.2-2.9l-.1-.1a1.7 1.7 0 0 1 2.4-2.4l.1.1a1.7 1.7 0 0 0 2.9-1.2V2a1.7 1.7 0 0 1 3.4 0v.2a1.7 1.7 0 0 0 2.9 1.2l.1-.1a1.7 1.7 0 0 1 2.4 2.4l-.1.1a1.7 1.7 0 0 0 1.2 2.9h.2a1.7 1.7 0 0 1 0 3.4h-.2a1.7 1.7 0 0 0-1.2 2.9Z"/>',
}


def _pixmap(nome: str, cor: str, tam: int) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{cor}" '
           f'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">{_ICONES[nome]}</svg>')
    pm = QPixmap(tam * 2, tam * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    return pm


def icone(nome: str, cor: str = MUDO, cor_marcado: str = PRIMARIA, tam: int = 22) -> QIcon:
    """Ícone de linha; no estado 'marcado' (botão checkable) usa a cor de destaque."""
    ic = QIcon()
    ic.addPixmap(_pixmap(nome, cor, tam), QIcon.Mode.Normal, QIcon.State.Off)
    ic.addPixmap(_pixmap(nome, cor_marcado, tam), QIcon.Mode.Normal, QIcon.State.On)
    ic.addPixmap(_pixmap(nome, "#B5AEA9", tam), QIcon.Mode.Disabled, QIcon.State.Off)
    return ic


_QSS = """
QMainWindow, QWidget { background:#FBF7F5; color:#4A3F3C; font-family:'Inter','Plus Jakarta Sans','Segoe UI'; font-size:14px; }
QStatusBar { background:#FEFDFC; color:#7E7771; border-top:1px solid #EFD9D7; }
QStatusBar::item { border:none; }
QLabel { background:transparent; }
QFrame#card { background:#FEFDFC; border:1px solid #EFD9D7; border-radius:24px; }
QFrame#hero { border:1px solid #F1B9B9; border-radius:24px;
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #F5D6D5, stop:1 #F9F0EE); }
QFrame#hero QLabel { background:transparent; border:none; }
QFrame#card QLabel { border:none; }
QFrame#sidebar { background:#FEFDFC; border:none; border-right:1px solid #EFD9D7; }
QFrame#sidebar QLabel { background:transparent; }
QLabel#marca { color:#2A1A1A; font-size:26px; font-weight:700; }
QLabel#versao { color:#7E7771; font-size:12px; }
QLabel#eyebrow { color:#D53C3D; font-size:12px; font-weight:700; letter-spacing:1px; }
QLabel#pageTitle { color:#2A1A1A; font-size:34px; font-weight:700; }
QLabel#subtitulo { color:#7E7771; font-size:16px; }
QLabel#heroTitulo { color:#2A1A1A; font-size:26px; font-weight:700; }
QLabel#heroTexto { color:#4A3F3C; font-size:15px; }
QLabel#vazio { color:#7E7771; font-style:italic; }
QPushButton#nav { background:transparent; border:1px solid transparent; border-radius:16px; color:#2A1A1A;
    font-size:17px; font-weight:500; text-align:left; padding:12px 16px; min-height:28px; }
QPushButton#nav:hover { background:#F0ECEB; }
QPushButton#nav:checked { background:#FCECEA; border:1px solid #EFBEBD; color:#D53C3D; }
QPushButton { background:#F0ECEB; color:#2A1A1A; font-weight:600; border:1px solid #E8DEDC; border-radius:12px; padding:10px 18px; }
QPushButton:hover { background:#E6E1E0; }
QPushButton:disabled { background:#F0ECEB; color:#B5AEA9; border-color:#EFE9E7; }
QPushButton#primary { background:#D53C3D; color:#FFFFFF; border:none; padding:14px 28px; font-size:15px; }
QPushButton#primary:hover { background:#C23233; }
QPushButton#primary:disabled { background:#E9B7B6; color:#FFFFFF; }
QPushButton#stop, QPushButton#perigo { background:#FCECEA; color:#D53C3D; border:1px solid #EFBEBD; }
QPushButton#stop { padding:14px 28px; font-size:15px; }
QPushButton#stop:hover, QPushButton#perigo:hover { background:#F8DAD7; }
QPushButton#stop:disabled { background:#F0ECEB; color:#B5AEA9; border-color:#EFE9E7; }
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox {
    background:#F0ECEB; border:1px solid #E8DEDC; border-radius:12px; padding:9px 14px; color:#2A1A1A;
    selection-background-color:#EFBEBD; selection-color:#2A1A1A; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border:1px solid #D53C3D; }
QLineEdit:read-only { color:#4A3F3C; }
QComboBox QAbstractItemView { background:#FEFDFC; border:1px solid #EFD9D7; selection-background-color:#FCECEA;
    selection-color:#D53C3D; outline:none; }
QPlainTextEdit#console, QTextEdit#console { background:#F0ECEB; border:1px solid #E8DEDC; border-radius:16px;
    font-family:Consolas,'JetBrains Mono',monospace; font-size:12px; color:#4A3F3C; }
QProgressBar { background:#E6E1E0; border:none; border-radius:7px; height:14px; text-align:center; color:#2A1A1A; font-size:11px; }
QProgressBar::chunk { background:#EF5B53; border-radius:7px; }
QTableView { background:#FEFDFC; alternate-background-color:#FBF7F5; border:1px solid #EFD9D7; border-radius:16px;
    gridline-color:transparent; selection-background-color:#FCECEA; selection-color:#2A1A1A; }
QHeaderView::section { background:#F0ECEB; color:#7E7771; border:none; padding:8px; font-weight:700; }
QTableCornerButton::section { background:#F0ECEB; border:none; }
QDockWidget { color:#2A1A1A; font-weight:700; }
QDockWidget::title { background:#FEFDFC; padding:8px; border-top:1px solid #EFD9D7; }
QFrame#footer { background:#FEFDFC; border:none; border-top:1px solid #EFD9D7; }
QScrollArea { border:none; background:transparent; }
QScrollBar:vertical { background:transparent; width:8px; margin:0; }
QScrollBar::handle:vertical { background:#EFBEBD; border-radius:4px; min-height:24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QScrollBar:horizontal { background:transparent; height:8px; margin:0; }
QScrollBar::handle:horizontal { background:#EFBEBD; border-radius:4px; min-width:24px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width:0; }
QToolTip { background:#FEFDFC; color:#2A1A1A; border:1px solid #EFD9D7; padding:4px; }
QMessageBox, QDialog { background:#FBF7F5; }
"""


def folha_de_estilo() -> str:
    return _QSS


def rotulo(texto: str, nome: str) -> QLabel:
    r = QLabel(texto)
    r.setObjectName(nome)
    return r


def cartao(titulo: str) -> tuple[QFrame, QVBoxLayout]:
    """Cartão arredondado com eyebrow em caixa alta vermelha; devolve (quadro, layout do conteúdo)."""
    quadro = QFrame()
    quadro.setObjectName("card")
    lay = QVBoxLayout(quadro)
    lay.setContentsMargins(24, 20, 24, 22)
    lay.setSpacing(12)
    lay.addWidget(rotulo(titulo.upper(), "eyebrow"))
    return quadro, lay


def cabecalho(nome_icone: str, titulo: str, subtitulo: str) -> QWidget:
    """Ícone do módulo + título grande + subtítulo cinza-marrom."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(14)
    ic = QLabel()
    ic.setPixmap(_pixmap(nome_icone, PRIMARIA, 36).scaled(
        36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    ic.setAlignment(Qt.AlignmentFlag.AlignTop)
    textos = QVBoxLayout()
    textos.setSpacing(2)
    textos.addWidget(rotulo(titulo, "pageTitle"))
    textos.addWidget(rotulo(subtitulo, "subtitulo"))
    lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
    lay.addLayout(textos, 1)
    return w


def destaque(eyebrow: str, titulo: str, texto: str) -> QFrame:
    """Cartão 'Comece aqui': gradiente rosa, eyebrow, título e texto de apoio."""
    q = QFrame()
    q.setObjectName("hero")
    lay = QVBoxLayout(q)
    lay.setContentsMargins(28, 22, 28, 24)
    lay.setSpacing(6)
    lay.addWidget(rotulo(eyebrow.upper(), "eyebrow"))
    lay.addWidget(rotulo(titulo, "heroTitulo"))
    t = rotulo(texto, "heroTexto")
    t.setWordWrap(True)
    lay.addWidget(t)
    return q


def pagina(nome_icone: str, titulo: str, subtitulo: str, conteudo: QWidget) -> QWidget:
    """Página de módulo: cabeçalho + cartão arredondado com o conteúdo."""
    pag = QWidget()
    lay = QVBoxLayout(pag)
    lay.setContentsMargins(40, 32, 40, 24)
    lay.setSpacing(20)
    lay.addWidget(cabecalho(nome_icone, titulo, subtitulo))
    card = QFrame()
    card.setObjectName("card")
    interno = QVBoxLayout(card)
    interno.setContentsMargins(20, 16, 20, 16)
    interno.addWidget(conteudo)
    lay.addWidget(card, 1)
    return pag

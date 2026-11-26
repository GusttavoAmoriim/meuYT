"""Janela principal. Só exibe e captura: a lógica fica em dominio/downloader/servicos."""

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import QSettings, QSize, Qt
from PyQt6.QtGui import QGuiApplication, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from . import APLICATIVO, ORGANIZACAO, VERSAO, historico, relatorio, tema
from .aba_audio import AbaAudio
from .aba_conversao import AbaConversao
from .ambiente import coletar_ambiente
from .caminhos import (abrir_pasta, recurso, localizar_ffmpeg, pasta_dados, pasta_downloads_padrao,
                       pasta_logs)
from .dominio import (CONEXOES_MAX, CONEXOES_MIN, CONEXOES_PADRAO, QUALIDADES,
                      ROTULOS_PAUSA, Opcoes, Status, limitar_conexoes)
from .modelos import BarraProgressoDelegate, ModeloItens

log = logging.getLogger("meuyt")

NIVEIS = [("Tudo (depuração)", logging.DEBUG), ("Info", logging.INFO),
          ("Avisos", logging.WARNING), ("Erros", logging.ERROR)]


_EVENTOS_DIARIO = {Status.BAIXANDO.value: "INICIADO", Status.CONCLUIDO.value: "CONCLUIDO",
                   Status.ERRO.value: "ERRO", Status.CANCELADO.value: "CANCELADO"}
_FINAIS_DOWNLOAD = (Status.CONCLUIDO, Status.ERRO, Status.CANCELADO)


class DialogoDetalhe(QDialog):
    def __init__(self, titulo: str, texto: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.resize(720, 420)
        caixa = QPlainTextEdit(texto, readOnly=True)
        caixa.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        botao = QPushButton("Copiar")
        botao.clicked.connect(lambda: QGuiApplication.clipboard().setText(texto))
        lay = QVBoxLayout(self)
        lay.addWidget(caixa)
        lay.addWidget(botao, alignment=Qt.AlignmentFlag.AlignRight)


class DialogoHistorico(QDialog):
    """Lista as playlists já iniciadas. `escolhido` guarda o registro a retomar."""

    def __init__(self, repo: historico.RepositorioHistorico, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Histórico de downloads")
        self.resize(640, 380)
        self.repo = repo
        self.escolhido: historico.Registro | None = None
        self._registros: dict[str, historico.Registro] = {}
        self.lista = QListWidget()
        self.bt_retomar = QPushButton("Retomar")
        self.bt_excluir = QPushButton("Excluir do histórico")
        self.bt_pasta = QPushButton("Abrir pasta")
        self.bt_diario = QPushButton("Abrir diário")
        bt_fechar = QPushButton("Fechar")
        self.rotulo = QLabel("Nenhum download registrado ainda.")
        barra = QHBoxLayout()
        for b in (self.bt_retomar, self.bt_pasta, self.bt_diario, self.bt_excluir):
            barra.addWidget(b)
        barra.addStretch(1)
        barra.addWidget(bt_fechar)
        lay = QVBoxLayout(self)
        lay.addWidget(self.rotulo)
        lay.addWidget(self.lista, 1)
        lay.addLayout(barra)
        self.lista.currentItemChanged.connect(self._atualizar_botoes)
        self.lista.itemDoubleClicked.connect(lambda *_: self._retomar())
        self.bt_retomar.clicked.connect(self._retomar)
        self.bt_excluir.clicked.connect(self._excluir)
        self.bt_pasta.clicked.connect(self._abrir_pasta)
        self.bt_diario.clicked.connect(lambda: abrir_pasta(self.repo.pasta))
        bt_fechar.clicked.connect(self.reject)
        self._carregar()

    def _carregar(self) -> None:
        self.lista.clear()
        self._registros = {}
        for r in self.repo.listar():
            self._registros[r.chave] = r
            quando = r.atualizado.replace("T", " ")
            item = QListWidgetItem(f"{r.titulo or r.url}\n{r.resumo()} · {quando}")
            item.setData(Qt.ItemDataRole.UserRole, r.chave)
            self.lista.addItem(item)
        self.rotulo.setText("Selecione uma playlist e clique em Retomar." if self._registros
                            else "Nenhum download registrado ainda.")
        if self.lista.count():
            self.lista.setCurrentRow(0)
        self._atualizar_botoes()

    def _atual(self) -> historico.Registro | None:
        item = self.lista.currentItem()
        return self._registros.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _atualizar_botoes(self, *_args) -> None:
        tem = self._atual() is not None
        for b in (self.bt_retomar, self.bt_excluir, self.bt_pasta):
            b.setEnabled(tem)

    def _retomar(self) -> None:
        self.escolhido = self._atual()
        if self.escolhido:
            self.accept()

    def _excluir(self) -> None:
        r = self._atual()
        if r:
            self.repo.excluir(r.chave)  # só o registro: os vídeos baixados não são tocados
            self._carregar()

    def _abrir_pasta(self) -> None:
        r = self._atual()
        if r:
            abrir_pasta(Path(r.destino))


class JanelaPrincipal(QMainWindow):
    def __init__(self, analise, download, atualizacao, ponte_log, conversao, deteccao,
                 inspecao=None, repo_historico=None, audio=None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"MeuYT {VERSAO}")
        self.resize(1200, 900)
        self.analise, self.download, self.atualizacao = analise, download, atualizacao
        self.conversao, self.deteccao = conversao, deteccao
        self.modelo = ModeloItens()
        self._registros: list[tuple[int, str]] = []
        self._url = ""
        self._titulo_colecao = ""
        self._erro_geral = ""
        self._opcoes_atuais: Opcoes | None = None
        self.historico = repo_historico or historico.RepositorioHistorico(pasta_dados() / "historico")
        self._registro: historico.Registro | None = None
        self._destino_fixo: Path | None = None  # definido ao retomar do histórico
        self._aviso_final = ""
        self._total_download = 0
        self._download_finalizados = 0
        self._download_pct_atual = 0
        self._linhas_download_finalizadas: set[int] = set()
        self._config = QSettings(ORGANIZACAO, APLICATIVO)

        from .servicos import ServicoAudio
        self.audio = audio or ServicoAudio()
        self.aba_conversao = AbaConversao(conversao, deteccao, self._config, inspecao)
        self.aba_audio = AbaAudio(self.audio, self._config)
        self._montar_interface()
        self._conectar(ponte_log)
        self._restaurar_config()
        self._atualizar_qualidade()
        self.statusBar().showMessage(self._texto_versoes())

    # ------------------------------------------------------------ interface
    def _montar_interface(self) -> None:
        self.edit_url = QLineEdit(placeholderText="Cole aqui o link de um vídeo ou de uma playlist")
        self.bt_analisar = QPushButton("Analisar")
        self.combo_formato = QComboBox()
        self.combo_formato.addItem("Vídeo (MP4)", "video")
        self.combo_formato.addItem("Só áudio (MP3)", "audio")
        self.combo_qualidade = QComboBox()
        for rotulo, altura in QUALIDADES:
            self.combo_qualidade.addItem(rotulo, altura)
        self.spin_conexoes = QSpinBox()
        self.spin_conexoes.setRange(CONEXOES_MIN, CONEXOES_MAX)
        self.spin_conexoes.setValue(CONEXOES_PADRAO)
        self.spin_conexoes.setMinimumWidth(72)
        self.spin_conexoes.setToolTip(
            "Partes baixadas ao mesmo tempo; funciona em HLS e arquivos diretos cujo servidor aceite intervalos.")
        self.combo_pausa = QComboBox()
        for rotulo, valor in ROTULOS_PAUSA:
            self.combo_pausa.addItem(rotulo, valor)
        self.combo_pausa.setCurrentIndex(self.combo_pausa.findData("curta"))
        self.combo_pausa.setToolTip("Espera entre os vídeos de uma lista, para evitar 403 e a verificação anti-robô")
        self.edit_cookies = QLineEdit(readOnly=True, placeholderText="Nenhum cookies.txt importado.")
        self.edit_cookies.setToolTip(
            "Usa o login do YouTube para passar da verificação anti-robô. Atenção: downloads automáticos com a "
            "sua conta Google podem gerar restrições nela. Prefira uma conta secundária.")
        self.bt_cookies_importar = QPushButton("Importar cookies.txt…")
        self.bt_cookies_remover = QPushButton("Remover")
        self.bt_cookies_remover.setObjectName("perigo")
        self.edit_pasta = QLineEdit(readOnly=True)
        self.bt_pasta = QPushButton("Escolher…")
        self.bt_abrir_downloads = QPushButton("Abrir pasta de downloads")
        self.edit_pasta_config = QLineEdit(readOnly=True)
        self.bt_pasta_config = QPushButton("Escolher pasta…")
        self.bt_pasta_config.setObjectName("primary")
        self.bt_abrir_pasta_config = QPushButton("Abrir pasta")

        self.tabela = QTableView()
        self.tabela.setModel(self.modelo)
        col_prog = self.modelo.coluna("progresso")
        self.tabela.setItemDelegateForColumn(col_prog, BarraProgressoDelegate(self.tabela))
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.verticalHeader().hide()
        cab = self.tabela.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cab.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabela.setColumnWidth(col_prog, 150)

        self.bt_todos = QPushButton("Marcar todos")
        self.bt_nenhum = QPushButton("Desmarcar todos")
        self.bt_faltam = QPushButton("Marcar só os que faltam")
        self.bt_historico = QPushButton("Histórico…")
        self.bt_baixar = QPushButton("Baixar selecionados")
        self.bt_baixar.setEnabled(False)
        self.bt_cancelar = QPushButton("Cancelar")
        self.bt_cancelar.setEnabled(False)
        self.barra_total = QProgressBar()
        self.barra_total.setFormat("Total: %p%")
        self.barra_total.setValue(0)
        self.label_resumo = QLabel("Cole um link e clique em Analisar.")
        self.label_resumo.setWordWrap(True)

        for nome, bt in (("primary", self.bt_baixar), ("stop", self.bt_cancelar)):
            bt.setObjectName(nome)
        self.bt_baixar.setText("Baixar selecionados")
        self.bt_baixar.setIcon(tema.icone("download", "#FFFFFF", "#FFFFFF", 20))
        self.bt_cancelar.setText("Parar")
        self.bt_cancelar.setIcon(tema.icone("square", tema.PRIMARIA, tema.PRIMARIA, 18))
        self.bt_historico.setIcon(tema.icone("clock", "#4A3F3C", "#4A3F3C", 18))
        self.bt_pasta.setIcon(tema.icone("folder", "#4A3F3C", "#4A3F3C", 18))
        self.bt_pasta.setObjectName("primary")
        self.bt_pasta_config.setIcon(tema.icone("folder", "#FFFFFF", "#FFFFFF", 18))
        self.bt_abrir_pasta_config.setIcon(tema.icone("folder", "#4A3F3C", "#4A3F3C", 18))
        self.bt_analisar.setIcon(tema.icone("search", "#4A3F3C", "#4A3F3C", 18))

        def linha(*itens) -> QHBoxLayout:
            h = QHBoxLayout()
            for w in itens:
                if w is None:
                    h.addStretch(1)
                else:
                    h.addWidget(QLabel(w) if isinstance(w, str) else w)
            return h

        card_link, l_link = tema.cartao("Link do vídeo ou da playlist")
        l_link.addLayout(linha(self.edit_url, self.bt_analisar))
        l_link.itemAt(1).layout().setStretch(0, 1)
        card_op, l_op = tema.cartao("Opções de download")
        l_op.addLayout(linha("Formato:", self.combo_formato, "Qualidade:", self.combo_qualidade,
                             "Conexões:", self.spin_conexoes, self.combo_pausa, None))
        card_ck, l_ck = tema.cartao("Cookies do YouTube")
        l_ck.addLayout(linha(self.edit_cookies, self.bt_cookies_importar, self.bt_cookies_remover))
        l_ck.itemAt(1).layout().setStretch(0, 1)
        card_pasta, l_pasta = tema.cartao("Destino do download")
        l_pasta.addLayout(linha(self.edit_pasta, self.bt_pasta, self.bt_abrir_downloads))
        l_pasta.itemAt(1).layout().setStretch(0, 1)
        card_lista, l_lista = tema.cartao("Vídeos encontrados")
        self.tabela.setMinimumHeight(220)
        l_lista.addWidget(self.tabela, 1)
        l_lista.addLayout(linha(self.bt_todos, self.bt_nenhum, self.bt_faltam, None, self.bt_historico))
        l_lista.addWidget(self.barra_total)
        l_lista.addWidget(self.label_resumo)

        card_config, l_config = tema.cartao("Pasta padrão de download")
        l_config.addWidget(QLabel(
            "Os próximos downloads serão salvos nesta pasta. Playlists podem criar uma subpasta própria."))
        linha_config = linha(self.edit_pasta_config, self.bt_pasta_config, self.bt_abrir_pasta_config)
        l_config.addLayout(linha_config)
        linha_config.setStretch(0, 1)
        pagina_config = tema.pagina(
            "settings", "Configurações", "Defina onde o MeuYT salva os downloads por padrão.", card_config)

        corpo = QWidget()
        lay_corpo = QVBoxLayout(corpo)
        lay_corpo.setContentsMargins(40, 32, 40, 24)
        lay_corpo.setSpacing(20)
        lay_corpo.addWidget(tema.cabecalho(
            "download", "Baixar", "Vídeos e playlists do YouTube, com histórico para retomar depois."))
        lay_corpo.addWidget(tema.destaque(
            "Comece aqui", "Cole o link e clique em Analisar",
            "Marque os vídeos que quiser e baixe. O que já foi baixado fica no histórico, "
            "então dá para desligar o computador e continuar depois."))
        for c in (card_link, card_op, card_ck, card_pasta):
            lay_corpo.addWidget(c)
        lay_corpo.addWidget(card_lista, 1)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setWidget(corpo)

        rodape = QFrame()
        rodape.setObjectName("footer")
        lay_rodape = QHBoxLayout(rodape)
        lay_rodape.setContentsMargins(40, 14, 40, 14)
        lay_rodape.setSpacing(16)
        lay_rodape.addStretch(1)
        lay_rodape.addWidget(self.bt_cancelar)
        lay_rodape.addWidget(self.bt_baixar)

        central = QWidget()
        raiz = QVBoxLayout(central)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        raiz.addWidget(rolagem, 1)
        raiz.addWidget(rodape)
        self.abas = QStackedWidget()
        self.abas.addWidget(central)
        self.abas.addWidget(tema.pagina(
            "film", "Converter", "Converte vídeos para MP4 (H.264), com CPU ou placa de vídeo.",
            self.aba_conversao))
        self.abas.addWidget(tema.pagina(
            "music", "Áudio", "Extrai o áudio de vídeos e salva em MP3.", self.aba_audio))
        self.abas.addWidget(pagina_config)

        # barra lateral
        barra_lat = QFrame()
        barra_lat.setObjectName("sidebar")
        barra_lat.setFixedWidth(250)
        lay_lat = QVBoxLayout(barra_lat)
        lay_lat.setContentsMargins(16, 22, 16, 16)
        lay_lat.setSpacing(6)
        marca = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(recurso("meuyt/recursos/icone.png"))).scaled(
            44, 44, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        textos_marca = QVBoxLayout()
        textos_marca.setSpacing(0)
        textos_marca.addWidget(tema.rotulo("MeuYT", "marca"))
        textos_marca.addWidget(tema.rotulo(f"v{VERSAO}", "versao"))
        marca.addWidget(logo)
        marca.addLayout(textos_marca, 1)
        lay_lat.addLayout(marca)
        lay_lat.addSpacing(18)
        self.grupo_nav = QButtonGroup(self)
        self.grupo_nav.setExclusive(True)
        self.botoes_nav = []
        for i, (rotulo_nav, ic) in enumerate((
                ("Baixar", "download"), ("Converter", "film"), ("Áudio", "music"),
                ("Configurações", "settings"))):
            b = QPushButton(rotulo_nav)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setIcon(tema.icone(ic))
            b.setIconSize(QSize(22, 22))
            b.clicked.connect(lambda _=False, n=i: self.abas.setCurrentIndex(n))
            self.grupo_nav.addButton(b)
            self.botoes_nav.append(b)
            lay_lat.addWidget(b)
        self.botoes_nav[0].setChecked(True)
        lay_lat.addStretch(1)

        raiz_janela = QWidget()
        lay_raiz = QHBoxLayout(raiz_janela)
        lay_raiz.setContentsMargins(0, 0, 0, 0)
        lay_raiz.setSpacing(0)
        lay_raiz.addWidget(barra_lat)
        lay_raiz.addWidget(self.abas, 1)
        self.setCentralWidget(raiz_janela)

        # painel de log
        self.combo_nivel = QComboBox()
        for rotulo, nivel in NIVEIS:
            self.combo_nivel.addItem(rotulo, nivel)
        self.combo_nivel.setCurrentIndex(1)
        self.bt_copiar_relatorio = QPushButton("Copiar relatório de erro")
        self.bt_abrir_logs = QPushButton("Abrir pasta de logs")
        self.bt_atualizar = QPushButton("Atualizar yt-dlp")
        self.texto_log = QPlainTextEdit(readOnly=True)
        self.texto_log.setObjectName("console")
        self.texto_log.setMaximumBlockCount(5000)
        fonte = self.texto_log.font()
        fonte.setFamily("Consolas")
        fonte.setStyleHint(fonte.StyleHint.Monospace)
        self.texto_log.setFont(fonte)
        barra = QHBoxLayout()
        barra.addWidget(QLabel("Nível:"))
        barra.addWidget(self.combo_nivel)
        barra.addStretch(1)
        for b in (self.bt_atualizar, self.bt_abrir_logs, self.bt_copiar_relatorio):
            barra.addWidget(b)
        conteudo = QWidget()
        lay = QVBoxLayout(conteudo)
        lay.addLayout(barra)
        lay.addWidget(self.texto_log)
        self.dock_log = QDockWidget("Painel de atividades", self)
        self.dock_log.setWidget(conteudo)
        self.dock_log.setObjectName("dock_log")
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock_log)
        self.resizeDocks([self.dock_log], [170], Qt.Orientation.Vertical)

    def _conectar(self, ponte_log) -> None:
        self.bt_analisar.clicked.connect(self.analisar)
        self.edit_url.returnPressed.connect(self.analisar)
        self.combo_formato.currentIndexChanged.connect(self._atualizar_qualidade)
        self.bt_pasta.clicked.connect(self.escolher_pasta)
        self.bt_pasta_config.clicked.connect(self.escolher_pasta_configuracao)
        self.bt_abrir_downloads.clicked.connect(lambda: abrir_pasta(Path(self.edit_pasta.text())))
        self.bt_abrir_pasta_config.clicked.connect(
            lambda: abrir_pasta(Path(self.edit_pasta_config.text())))
        self.bt_todos.clicked.connect(lambda: self.modelo.marcar_todos(True))
        self.bt_nenhum.clicked.connect(lambda: self.modelo.marcar_todos(False))
        self.bt_faltam.clicked.connect(self.modelo.marcar_pendentes)
        self.bt_historico.clicked.connect(self.abrir_historico)
        self.bt_baixar.clicked.connect(self.baixar)
        self.bt_cancelar.clicked.connect(self.cancelar)
        self.tabela.doubleClicked.connect(self._mostrar_detalhe)
        self.combo_nivel.currentIndexChanged.connect(self._refazer_log)
        self.bt_copiar_relatorio.clicked.connect(self.copiar_relatorio)
        self.bt_abrir_logs.clicked.connect(lambda: abrir_pasta(pasta_logs()))
        self.bt_atualizar.clicked.connect(self.atualizar_ytdlp)

        self.analise.concluido.connect(self._analise_ok)
        self.analise.falhou.connect(self._analise_falhou)
        self.download.progresso.connect(self._progresso)
        self.download.status.connect(self._status)
        self.download.terminado.connect(self._terminado)
        self.download.aviso.connect(self._guardar_aviso)
        self.bt_cookies_importar.clicked.connect(self.importar_cookies)
        self.bt_cookies_remover.clicked.connect(self.remover_cookies)
        self.abas.currentChanged.connect(self._marcar_nav)
        self.atualizacao.concluido.connect(self._atualizacao_pronta)
        ponte_log.sinal.registro.connect(self._novo_registro)

    # -------------------------------------------------------------- ações
    def analisar(self) -> None:
        url = self.edit_url.text().strip()
        if not url:
            self.label_resumo.setText("Cole um link antes de analisar.")
            return
        self._url, self._erro_geral = url, ""
        self._destino_fixo = None
        self.edit_pasta.setText(self.edit_pasta_config.text())
        self._ocupado(True)
        self.modelo.set_itens([])
        self.barra_total.setValue(0)
        self._total_download = 0
        self._download_finalizados = 0
        self._download_pct_atual = 0
        self._linhas_download_finalizadas = set()
        self.label_resumo.setText("Analisando o link…")
        self.analise.analisar(url)

    def _analise_ok(self, titulo: str, itens: list) -> None:
        self._titulo_colecao = titulo
        self._destino_fixo = None
        feitos = self._preparar(itens)
        self.modelo.set_itens(itens)
        self._ocupado(False)
        self.bt_baixar.setEnabled(bool(itens))
        nome = f"Playlist “{titulo}”: " if titulo else ""
        texto = f"{nome}{len(itens)} item(ns) encontrado(s)."
        if feitos:
            texto += f" {feitos} já baixado(s) e desmarcado(s); só os que faltam estão marcados."
        self.label_resumo.setText(texto)

    def _analise_falhou(self, motivo: str, detalhe: str) -> None:
        self._erro_geral = f"{motivo}\n{detalhe}"
        self._ocupado(False)
        self.label_resumo.setText(f"Não foi possível analisar o link: {motivo}. Veja o log.")

    def escolher_pasta(self) -> None:
        pasta = QFileDialog.getExistingDirectory(self, "Pasta de destino", self.edit_pasta.text())
        if pasta:
            self._definir_pasta_download(pasta)

    def escolher_pasta_configuracao(self) -> None:
        pasta = QFileDialog.getExistingDirectory(
            self, "Pasta padrão de download", self.edit_pasta_config.text())
        if pasta:
            self._definir_pasta_download(pasta)

    def _definir_pasta_download(self, pasta: str) -> None:
        self._destino_fixo = None
        self.edit_pasta.setText(pasta)
        self.edit_pasta_config.setText(pasta)
        self._config.setValue("pasta", pasta)
        self._config.sync()
        if self._config.status() != QSettings.Status.NoError:
            log.error("Não foi possível salvar a pasta padrão de downloads nas configurações.")
            self.label_resumo.setText(
                "A pasta foi selecionada, mas não foi possível salvar a preferência. "
                "Verifique as permissões do perfil do usuário.")
        else:
            log.info("Pasta padrão de downloads salva: %s", pasta)

    def _subpasta(self, total: int) -> str:
        return historico.subpasta_da_colecao(self._titulo_colecao, total)

    def _destino(self, total: int) -> Path:
        if self._destino_fixo:
            return self._destino_fixo
        return historico.resolver_destino(Path(self.edit_pasta.text()), self._subpasta(total))

    def opcoes_atuais(self, total_itens: int) -> Opcoes:
        return Opcoes(
            pasta=self._destino(total_itens),
            formato=self.combo_formato.currentData(),
            altura=self.combo_qualidade.currentData(),
            conexoes=self.spin_conexoes.value(),
            pausa=self.combo_pausa.currentData(),
            cookies_arquivo=self.edit_cookies.text().strip(),
        )

    def _preparar(self, itens: list) -> int:
        """Confere no disco o que já foi baixado, aplica o histórico e grava o registro.

        Devolve quantos itens já estavam concluídos.
        """
        formato = self.combo_formato.currentData()
        base, total = Path(self.edit_pasta.text()), len(itens)
        destino = self._destino(total)
        pastas = historico.pastas_candidatas(base, self._subpasta(total), destino)
        existentes = historico.varrer_pastas(pastas, formato)
        colecao = total > 1 and bool(self._titulo_colecao)
        anterior = self.historico.carregar(historico.chave_de(self._url)) if colecao else None
        if anterior and anterior.formato != formato:
            anterior = None  # outro formato: o que foi baixado antes não vale para este
        feitos = historico.aplicar_ao_registro(anterior, itens, existentes)
        self._registro = None
        if colecao:
            registro = historico.novo_registro(
                self._url, self._titulo_colecao, itens, base, destino, formato,
                self.combo_qualidade.currentData())
            if anterior:
                registro.criado = anterior.criado
            self._registro = registro
            self._gravar_registro(itens)
        return feitos

    def _gravar_registro(self, itens: list | None = None) -> None:
        if self._registro is None:
            return
        historico.sincronizar(self._registro, self.modelo.itens if itens is None else itens)
        try:
            self.historico.salvar(self._registro)
        except OSError as exc:
            log.warning("Não foi possível gravar o histórico: %s", exc)

    def abrir_historico(self) -> None:
        dialogo = DialogoHistorico(self.historico, self)
        if dialogo.exec() and dialogo.escolhido:
            self.retomar(dialogo.escolhido)

    def retomar(self, registro: historico.Registro) -> None:
        """Recarrega uma playlist do histórico e baixa só o que falta."""
        if self.download.ocupado:
            return
        self._url, self._erro_geral = registro.url, ""
        self.edit_url.setText(registro.url)
        self.edit_pasta.setText(registro.pasta_base)
        self.combo_formato.setCurrentIndex(max(self.combo_formato.findData(registro.formato), 0))
        self.combo_qualidade.setCurrentIndex(max(self.combo_qualidade.findData(registro.altura), 0))
        self._titulo_colecao = registro.titulo
        self._destino_fixo = Path(registro.destino)
        itens = historico.itens_do_registro(registro)
        feitos = self._preparar(itens)
        self.modelo.set_itens(itens)
        self._ocupado(False)
        log.info("Retomando '%s': %d de %d já baixados", registro.titulo, feitos, len(itens))
        if feitos == len(itens):
            self.label_resumo.setText("Tudo desta playlist já foi baixado.")
            return
        self.baixar()

    def baixar(self) -> None:
        marcados = self.modelo.marcados()
        if not marcados:
            self.label_resumo.setText("Marque pelo menos um item.")
            return
        opcoes = self.opcoes_atuais(len(self.modelo.itens))
        try:
            opcoes.pasta.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.label_resumo.setText(f"Não foi possível criar a pasta de destino: {exc}")
            return
        self._opcoes_atuais = opcoes
        self._aviso_final = ""
        self.modelo.reiniciar([n for n, _ in marcados])
        self._total_download, self._download_finalizados, self._download_pct_atual = len(marcados), 0, 0
        self._linhas_download_finalizadas = set()
        self.barra_total.setValue(0)
        self._ocupado(True, baixando=True)
        self.label_resumo.setText(f"Baixando {len(marcados)} item(ns)…")
        log.info("Iniciando %d download(s) em %s (formato=%s, altura=%s)",
                 len(marcados), opcoes.pasta, opcoes.formato, opcoes.altura)
        self.download.iniciar([(n, i.url, i.titulo) for n, i in marcados], opcoes)

    def cancelar(self) -> None:
        self.download.cancelar()
        self.bt_cancelar.setEnabled(False)
        self.label_resumo.setText("Cancelando…")

    def _progresso(self, linha: int, pct: int, texto: str) -> None:
        self.modelo.atualizar_progresso(linha, pct)
        self._download_pct_atual = pct
        self._atualizar_download_total()
        if texto:
            self.statusBar().showMessage(texto)
            if 0 <= linha < len(self.modelo.itens):
                self.label_resumo.setText(f"Baixando {self.modelo.itens[linha].titulo} — {texto}")

    def _status(self, linha: int, status: str, motivo: str, detalhe: str, arquivo: str) -> None:
        self.modelo.atualizar_status(linha, status, motivo, detalhe, arquivo)
        estado = Status(status)
        if estado in _FINAIS_DOWNLOAD and linha not in self._linhas_download_finalizadas:
            self._linhas_download_finalizadas.add(linha)
            self._download_finalizados += 1
            self._download_pct_atual = 0
            self._atualizar_download_total()
        self._gravar_registro()
        evento = _EVENTOS_DIARIO.get(status)
        if evento and 0 <= linha < len(self.modelo.itens):
            self.historico.anotar(evento, self.modelo.itens[linha].titulo, arquivo or motivo)

    def _atualizar_download_total(self) -> None:
        if getattr(self, "_total_download", 0):
            valor = int((self._download_finalizados * 100 + self._download_pct_atual)
                        / self._total_download)
            self.barra_total.setValue(valor)

    def _guardar_aviso(self, mensagem: str) -> None:
        self._aviso_final = mensagem

    def importar_cookies(self) -> None:
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Importar cookies.txt", self.edit_cookies.text(), "Cookies (*.txt);;Todos (*)")
        if caminho:
            self.edit_cookies.setText(caminho)
            msg = ("cookies.txt importado. Atenção: downloads automáticos com a sua conta Google podem "
                   "gerar restrições nela; prefira uma conta secundária.")
            log.warning(msg)
            self.label_resumo.setText(msg)

    def remover_cookies(self) -> None:
        self.edit_cookies.clear()

    def _aplicar_tema(self) -> None:
        self.setStyleSheet(tema.folha_de_estilo())

    def _marcar_nav(self, indice: int) -> None:
        self.botoes_nav[indice].setChecked(True)

    def _terminado(self, ok: int, erros: int, cancelados: int) -> None:
        self._ocupado(False)
        self.bt_baixar.setEnabled(bool(self.modelo.itens))
        if ok and not erros and not cancelados:
            self.barra_total.setValue(100)
        dica = " Veja a coluna Status ou copie o relatório de erro." if erros else ""
        self.label_resumo.setText(
            f"Concluídos: {ok} · Erros: {erros} · Cancelados: {cancelados}.{dica}"
            + (f"\n{self._aviso_final}" if self._aviso_final else ""))
        self._aviso_final = ""
        self.statusBar().showMessage(self._texto_versoes())

    def _mostrar_detalhe(self, indice) -> None:
        item = self.modelo.itens[indice.row()]
        if item.detalhe:
            DialogoDetalhe(item.titulo, item.detalhe, self).exec()

    def atualizar_ytdlp(self) -> None:
        self.bt_atualizar.setEnabled(False)
        self.label_resumo.setText("Atualizando o yt-dlp…")
        self.atualizacao.atualizar()

    def _atualizacao_pronta(self, ok: bool, mensagem: str) -> None:
        self.bt_atualizar.setEnabled(True)
        self.label_resumo.setText(mensagem)

    def copiar_relatorio(self) -> None:
        texto = relatorio.gerar(
            coletar_ambiente(self._url, self._opcoes_atuais, {**self.aba_conversao.info_para_relatorio(), **self.aba_audio.info_para_relatorio()}),
            self.modelo.itens + self.aba_conversao.modelo.itens + self.aba_audio.modelo.itens,
            [t for _, t in self._registros],
            self._erro_geral,
        )
        QGuiApplication.clipboard().setText(texto)
        self.label_resumo.setText("Relatório de erro copiado. É só colar na conversa.")

    # ---------------------------------------------------------------- log
    def _novo_registro(self, nivel: int, texto: str) -> None:
        self._registros.append((nivel, texto))
        if len(self._registros) > 5000:
            del self._registros[:1000]
        if nivel >= self.combo_nivel.currentData():
            self.texto_log.appendPlainText(texto)

    def _refazer_log(self) -> None:
        minimo = self.combo_nivel.currentData()
        self.texto_log.setPlainText("\n".join(t for n, t in self._registros if n >= minimo))

    # ------------------------------------------------------------- estado
    def _atualizar_qualidade(self) -> None:
        self.combo_qualidade.setEnabled(self.combo_formato.currentData() == "video")

    def _ocupado(self, ocupado: bool, baixando: bool = False) -> None:
        for w in (self.bt_analisar, self.edit_url, self.combo_formato, self.bt_pasta,
                  self.bt_todos, self.bt_nenhum, self.bt_faltam, self.bt_historico,
                  self.spin_conexoes, self.combo_pausa, self.bt_cookies_importar, self.bt_cookies_remover,
                  self.bt_pasta_config):
            w.setEnabled(not ocupado)
        self.combo_qualidade.setEnabled(not ocupado and self.combo_formato.currentData() == "video")
        self.bt_baixar.setEnabled(False if ocupado else bool(self.modelo.itens))
        self.bt_cancelar.setEnabled(baixando)
        self.modelo.bloquear(ocupado)

    def _texto_versoes(self) -> str:
        from yt_dlp.version import __version__ as v
        ff = "ffmpeg ok" if localizar_ffmpeg() else "ffmpeg NÃO encontrado (necessário para MP3 e para juntar vídeo+áudio)"
        return f"yt-dlp {v} · {ff}"

    def _restaurar_config(self) -> None:
        pasta = self._config.value("pasta", str(pasta_downloads_padrao()))
        self.edit_pasta.setText(pasta)
        self.edit_pasta_config.setText(pasta)
        i = self.combo_formato.findData(self._config.value("formato", "video"))
        self.combo_formato.setCurrentIndex(max(i, 0))
        i = self.combo_qualidade.findData(self._config.value("altura", None, type=int))
        self.combo_qualidade.setCurrentIndex(max(i, 0))
        self.spin_conexoes.setValue(limitar_conexoes(
            self._config.value("conexoes", CONEXOES_PADRAO, type=int)))
        pausa = self._config.value("pausa", "curta")
        if self._config.value("pausar", None) is not None and self._config.value("pausa", None) is None:
            pausa = "curta" if self._config.value("pausar", True, type=bool) else "nenhuma"  # migra da 2.4.2
        self.combo_pausa.setCurrentIndex(max(self.combo_pausa.findData(pausa), 0))
        self.edit_cookies.setText(self._config.value("cookies_arquivo", ""))
        self._aplicar_tema()
        geo = self._config.value("geometria")
        if geo:
            self.restoreGeometry(geo)

    def closeEvent(self, evento) -> None:
        self.download.cancelar()
        self.conversao.cancelar()
        self.audio.cancelar()
        self.download.aguardar(8000)
        self.conversao.aguardar(8000)
        self.audio.aguardar(8000)
        self.aba_conversao.inspecao.aguardar(3000)
        self._config.setValue("pasta", self.edit_pasta_config.text())
        self._config.setValue("formato", self.combo_formato.currentData())
        self._config.setValue("altura", self.combo_qualidade.currentData() or 0)
        self._config.setValue("conexoes", self.spin_conexoes.value())
        self._config.setValue("pausa", self.combo_pausa.currentData())
        self._config.setValue("cookies_arquivo", self.edit_cookies.text().strip())
        self._config.setValue("geometria", self.saveGeometry())
        super().closeEvent(evento)

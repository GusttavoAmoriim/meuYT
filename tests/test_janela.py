from pathlib import Path

import pytest
from PyQt6.QtCore import Qt

from meuyt.caminhos import pasta_logs
from meuyt.dominio import Status
from meuyt.janela import JanelaPrincipal
from meuyt.logsetup import configurar_log
from meuyt.modelos import ModeloItens
from meuyt.servicos import (ServicoAnalise, ServicoAtualizacao, ServicoConversao, ServicoDeteccao,
                            ServicoAudio, ServicoDownload)


@pytest.fixture
def janela(qtbot, tmp_path):
    from PyQt6.QtCore import QSettings
    from meuyt import APLICATIVO, ORGANIZACAO
    QSettings(ORGANIZACAO, APLICATIVO).clear()  # cada teste começa com as preferências padrão
    ponte = configurar_log(pasta_logs())
    j = JanelaPrincipal(ServicoAnalise(), ServicoDownload(), ServicoAtualizacao(), ponte,
                        ServicoConversao(), ServicoDeteccao())
    j._config.clear()
    j.edit_pasta.setText(str(tmp_path / "downloads"))
    j.edit_pasta_config.setText(str(tmp_path / "downloads"))
    qtbot.addWidget(j)
    j.show()
    yield j
    j.download.aguardar()
    j.analise.aguardar()
    j.conversao.aguardar()
    j.audio.aguardar()
    j.deteccao.aguardar()
    j.aba_conversao.inspecao.aguardar()


def test_modelo_contrato(qtbot):
    from PyQt6.QtTest import QAbstractItemModelTester
    from meuyt.dominio import Item
    m = ModeloItens()
    QAbstractItemModelTester(m)
    m.set_itens([Item("A", "u1"), Item("B", "u2")])
    m.marcar_todos(False)
    assert m.marcados() == []


def test_fluxo_completo(janela, qtbot, servidor_local, tmp_path):
    janela.edit_url.setText(f"{servidor_local}/teste.mp4")
    with qtbot.waitSignal(janela.analise.concluido, timeout=20000):
        janela.bt_analisar.click()
    assert len(janela.modelo.itens) == 1 and janela.bt_baixar.isEnabled()

    with qtbot.waitSignal(janela.download.terminado, timeout=60000):
        janela.bt_baixar.click()
    item = janela.modelo.itens[0]
    assert item.status == Status.CONCLUIDO and item.progresso == 100
    assert Path(item.arquivo).exists()
    assert janela.barra_total.value() == 100
    assert janela.bt_analisar.isEnabled() and not janela.bt_cancelar.isEnabled()
    assert "Concluídos: 1" in janela.label_resumo.text()
    # o log do app registrou o download e o arquivo de log existe
    assert (pasta_logs() / "meuyt.log").stat().st_size > 0
    assert any("Concluído" in t for _, t in janela._registros)


def test_erro_aparece_na_tabela_e_no_relatorio(janela, qtbot, servidor_local):
    janela.edit_url.setText(f"{servidor_local}/teste.mp4")
    with qtbot.waitSignal(janela.analise.concluido, timeout=20000):
        janela.bt_analisar.click()
    janela.modelo.itens[0].url = f"{servidor_local}/nao_existe.mp4"  # força falha no download
    with qtbot.waitSignal(janela.download.terminado, timeout=60000):
        janela.bt_baixar.click()
    item = janela.modelo.itens[0]
    assert item.status == Status.ERRO and item.motivo and item.detalhe
    assert "Erro" in janela.modelo.data(janela.modelo.index(0, 3))

    janela.copiar_relatorio()
    from PyQt6.QtGui import QGuiApplication
    rel = QGuiApplication.clipboard().text()
    assert "Relatório de erro do MeuYT" in rel and "nao_existe.mp4" in rel and "yt-dlp:" in rel


def test_analise_invalida_mostra_motivo(janela, qtbot):
    janela.edit_url.setText("isto nao e um link")
    with qtbot.waitSignal(janela.analise.falhou, timeout=20000):
        janela.bt_analisar.click()
    assert "analisar" in janela.label_resumo.text().lower()
    assert janela.bt_analisar.isEnabled()


def test_qualidade_desabilita_em_audio(janela):
    janela.combo_formato.setCurrentIndex(1)
    assert not janela.combo_qualidade.isEnabled()
    janela.combo_formato.setCurrentIndex(0)
    assert janela.combo_qualidade.isEnabled()


def test_aba_configuracoes_define_pasta_padrao(janela, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QFileDialog
    pasta = str(tmp_path / "novo_destino")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_args: pasta)

    janela.botoes_nav[3].click()
    assert janela.abas.currentIndex() == 3
    janela.bt_pasta_config.click()
    assert janela.edit_pasta_config.text() == pasta
    assert janela.edit_pasta.text() == pasta
    from PyQt6.QtCore import QSettings
    from meuyt import APLICATIVO, ORGANIZACAO
    assert QSettings(ORGANIZACAO, APLICATIVO).value("pasta") == pasta

    janela.edit_pasta.setText(str(tmp_path / "pasta_historica"))
    janela.edit_url.setText("https://example.test/video.mp4")
    monkeypatch.setattr(janela.analise, "analisar", lambda *_args: None)
    janela.analisar()
    assert janela.edit_pasta.text() == pasta

    janela.close()
    assert janela._config.value("pasta") == pasta


def test_filtro_do_log(janela):
    import logging
    log = logging.getLogger("meuyt")
    log.debug("linha-debug")
    log.error("linha-erro")
    janela.combo_nivel.setCurrentIndex(3)  # só erros
    texto = janela.texto_log.toPlainText()
    assert "linha-erro" in texto and "linha-debug" not in texto


# ------------------------------------------------------------ aba Converter
@pytest.fixture
def video_local(tmp_path):
    import shutil, subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    pasta = tmp_path / "originais"
    pasta.mkdir()
    arq = pasta / "Gem Jewels .mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=15",
                    "-f", "lavfi", "-i", "sine=duration=3", "-c:v", "mpeg4", "-c:a", "aac", str(arq)], check=True)
    return arq


def test_converter_aba_fluxo(janela, qtbot, video_local):
    aba = janela.aba_conversao
    assert aba.adicionar_arquivos([str(video_local), str(video_local), "/x/nao_e_video.txt"]) == 1
    assert aba.bt_converter.isEnabled()
    with qtbot.waitSignal(janela.conversao.terminado, timeout=60000):
        aba.bt_converter.click()
    item = aba.modelo.itens[0]
    assert item.status == Status.CONCLUIDO and item.progresso == 100 and item.duracao == 3
    saida = Path(item.arquivo)
    assert saida.name == "Gem Jewels _1.mp4" and saida.parent == video_local.parent and saida.exists()
    assert aba.barra_total.value() == 100 and aba.bt_adicionar.isEnabled()
    assert "Concluídos: 1" in aba.label_resumo.text()

    # converter de novo gera _2, sem sobrescrever o _1
    with qtbot.waitSignal(janela.conversao.terminado, timeout=60000):
        aba.bt_converter.click()
    assert Path(aba.modelo.itens[0].arquivo).name == "Gem Jewels _2.mp4" and saida.exists()


def test_converter_aba_erro_entra_no_relatorio(janela, qtbot, tmp_path):
    ruim = tmp_path / "quebrado.mp4"
    ruim.write_bytes(b"nao sou um video")
    aba = janela.aba_conversao
    aba.adicionar_arquivos([str(ruim)])
    with qtbot.waitSignal(janela.conversao.terminado, timeout=60000):
        aba.bt_converter.click()
    item = aba.modelo.itens[0]
    assert item.status == Status.ERRO and "corrompido" in item.motivo and item.detalhe
    janela.copiar_relatorio()
    from PyQt6.QtGui import QGuiApplication
    rel = QGuiApplication.clipboard().text()
    assert "quebrado.mp4" in rel and "Codificador de vídeo: CPU (libx264)" in rel


def test_detectar_gpu_botao_sem_gpu_no_sandbox(janela, qtbot):
    aba = janela.aba_conversao
    with qtbot.waitSignal(janela.deteccao.concluido, timeout=60000):
        aba.bt_detectar.click()
    assert aba.combo_encoder.count() == 1 and "Nenhuma GPU" in aba.label_gpu.text()
    assert aba.bt_detectar.isEnabled()


def test_escolher_entre_varias_gpus(janela):
    from meuyt.conversao import CPU, Encoder
    aba = janela.aba_conversao
    lista = [CPU, Encoder("nvenc:0", "RTX 3060 (NVENC)", "h264_nvenc", 0),
             Encoder("nvenc:1", "GTX 1050 (NVENC)", "h264_nvenc", 1), Encoder("qsv", "Intel UHD (Quick Sync)", "h264_qsv")]
    aba._deteccao_ok(lista)
    assert aba.combo_encoder.count() == 4 and aba.encoder_atual().id == "nvenc:0"
    aba.combo_encoder.setCurrentIndex(2)
    assert aba.encoder_atual().gpu == 1
    assert "3 GPU" in aba.label_gpu.text()




def test_aba_mostra_codec_original_e_de_saida(janela, qtbot, video_local):
    aba = janela.aba_conversao
    with qtbot.waitSignal(aba.inspecao.info, timeout=20000):
        aba.adicionar_arquivos([str(video_local)])
    m = aba.modelo
    texto_origem = m.data(m.index(0, m.coluna("origem")))
    texto_saida = m.data(m.index(0, m.coluna("saida")))
    assert "MPEG-4" in texto_origem and "320x240" in texto_origem and "AAC" in texto_origem
    assert texto_saida == "MP4 · H.264 · AAC (copiado)"
    assert m.data(m.index(0, m.coluna("duracao"))) == "0:03"
    assert [m.headerData(n, Qt.Orientation.Horizontal) for n in range(m.columnCount())][2:4] == \
        ["Original", "Saída (será gerado)"]
    # o resumo geral acompanha o codificador/qualidade escolhidos
    assert "H.264" in aba.label_saida.text() and "CPU (libx264)" in aba.label_saida.text()
    aba.spin_qualidade.setValue(25)
    assert "qualidade 25" in aba.label_saida.text()


def test_arquivo_ilegivel_mostra_aviso(janela, qtbot, tmp_path):
    ruim = tmp_path / "quebrado.mp4"
    ruim.write_bytes(b"nao sou video")
    aba = janela.aba_conversao
    with qtbot.waitSignal(aba.inspecao.info, timeout=20000):
        aba.adicionar_arquivos([str(ruim)])
    assert "não foi possível ler" in aba.modelo.itens[0].info_origem


def test_limite_de_uso_padrao_vai_para_o_servico_e_e_lembrado(janela, qtbot, video_local):
    aba = janela.aba_conversao
    assert aba.spin_limite.value() == 50 and (aba.spin_limite.minimum(), aba.spin_limite.maximum()) == (10, 100)
    usado = {}
    original = janela.conversao.iniciar
    janela.conversao.iniciar = lambda t, e, q, l=100: (usado.update(limite=l), original(t, e, q, l))
    aba.spin_limite.setValue(100)
    aba.adicionar_arquivos([str(video_local)])
    with qtbot.waitSignal(janela.conversao.terminado, timeout=60000):
        aba.bt_converter.click()
    assert usado["limite"] == 100
    assert aba.info_para_relatorio()["Limite de uso"] == "100 %"
    assert "sem limite de uso" in aba.label_saida.text()
    assert int(janela._config.value("conv_limite_uso")) == 100
    from meuyt.aba_conversao import AbaConversao
    assert AbaConversao(janela.conversao, janela.deteccao, janela._config).spin_limite.value() == 100
    aba.spin_limite.setValue(30)
    assert "limitado a 30 %" in aba.label_saida.text()


def test_converter_com_limite_de_uso_termina(janela, qtbot, video_local):
    aba = janela.aba_conversao
    aba.spin_limite.setValue(50)
    aba.adicionar_arquivos([str(video_local)])
    with qtbot.waitSignal(janela.conversao.terminado, timeout=60000):
        aba.bt_converter.click()
    assert aba.modelo.itens[0].status == Status.CONCLUIDO


def test_aba_mostra_motivos_da_gpu_descartada(janela):
    from meuyt.conversao import CPU
    aba = janela.aba_conversao
    aba._deteccao_ok([CPU], ["NVIDIA (X): o driver da NVIDIA é antigo demais (precisa do 570.00)."])
    assert aba.label_motivos.isVisibleTo(aba) and "570.00" in aba.label_motivos.text()
    assert "Nenhuma GPU" in aba.label_gpu.text()
    aba._deteccao_ok([CPU], [])
    assert not aba.label_motivos.isVisibleTo(aba)


# ------------------------------------------------------- histórico / retomada
def _playlist(janela, servidor_local, destino: Path):
    """Playlist de 2 itens: 'a' já está no disco; 'b' baixa do servidor local."""
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "Video A [a].mp4").write_bytes(b"x")
    from meuyt.dominio import Item
    itens = [Item("Video A", "http://127.0.0.1:1/a.mp4", 5, "a"),
             Item("Video B", f"{servidor_local}/teste.mp4", 2, "b")]
    janela._url = "https://www.youtube.com/playlist?list=PLteste&si=1"
    janela._analise_ok("Minha Lista", itens)
    return itens


def test_analise_marca_o_que_ja_foi_baixado(janela, servidor_local, tmp_path):
    destino = tmp_path / "downloads" / "Minha Lista"
    itens = _playlist(janela, servidor_local, destino)
    assert itens[0].status == Status.CONCLUIDO and not itens[0].marcado
    assert itens[1].marcado
    assert [i.id for _, i in janela.modelo.marcados()] == ["b"]
    assert "1 já baixado" in janela.label_resumo.text()
    assert len(janela.historico.listar()) == 1  # registro gravado já na análise
    janela.modelo.marcar_todos(True)
    janela.bt_faltam.click()
    assert [i.id for _, i in janela.modelo.marcados()] == ["b"]


def test_historico_registra_e_retoma(janela, qtbot, servidor_local, tmp_path):
    destino = tmp_path / "downloads" / "Minha Lista"
    _playlist(janela, servidor_local, destino)
    with qtbot.waitSignal(janela.download.terminado, timeout=60000):
        janela.bt_baixar.click()
    assert [i.status for i in janela.modelo.itens] == [Status.CONCLUIDO, Status.CONCLUIDO]

    reg = janela.historico.listar()[0]
    assert reg.resumo() == "2 de 2 concluídos" and reg.completo()
    diario = janela.historico.diario.read_text(encoding="utf-8")
    assert "INICIADO" in diario and "CONCLUIDO" in diario and "Video B" in diario

    # tudo baixado: retomar não baixa nada
    janela.modelo.set_itens([])
    janela.retomar(reg)
    assert "já foi baixado" in janela.label_resumo.text()
    assert not janela.download.ocupado

    # apaga um arquivo: retomar baixa só o que falta (o 'a' aponta para uma porta fechada e dá erro)
    (destino / "Video A [a].mp4").unlink()
    reg = janela.historico.listar()[0]
    with qtbot.waitSignal(janela.download.terminado, timeout=60000):
        janela.retomar(reg)
    status = {i.id: i.status for i in janela.modelo.itens}
    assert status == {"a": Status.ERRO, "b": Status.CONCLUIDO}
    assert janela.historico.listar()[0].resumo() == "1 de 2 concluídos · 1 com erro"


def test_retomar_depois_de_fechar_o_app(janela, qtbot, servidor_local, tmp_path):
    """Simula desligar no meio: registro com 'Baixando' vira Pendente ao abrir de novo."""
    destino = tmp_path / "downloads" / "Minha Lista"
    _playlist(janela, servidor_local, destino)
    janela.modelo.itens[1].status = Status.BAIXANDO
    janela._gravar_registro()
    reg = janela.historico.listar()[0]
    assert reg.itens[1].status == "Pendente"
    with qtbot.waitSignal(janela.download.terminado, timeout=60000):
        janela.retomar(reg)
    assert janela.modelo.itens[1].status == Status.CONCLUIDO


def test_nao_repete_pasta_da_playlist(janela, servidor_local, tmp_path):
    base = tmp_path / "downloads" / "Minha Lista"
    base.mkdir(parents=True)
    janela.edit_pasta.setText(str(base))
    from meuyt.dominio import Item
    janela._url = "https://www.youtube.com/playlist?list=PLx"
    janela._analise_ok("Minha Lista", [Item("A", "u1", 1, "a"), Item("B", "u2", 1, "b")])
    janela.modelo.set_itens([Item("A", "u1", 1, "a"), Item("B", "u2", 1, "b")])
    assert janela.opcoes_atuais(2).pasta == base


def test_dialogo_historico_lista_e_exclui(janela, servidor_local, tmp_path, qtbot):
    from meuyt.janela import DialogoHistorico
    _playlist(janela, servidor_local, tmp_path / "downloads" / "Minha Lista")
    d = DialogoHistorico(janela.historico)
    qtbot.addWidget(d)
    assert d.lista.count() == 1 and "Minha Lista" in d.lista.item(0).text()
    d.bt_retomar.click()
    assert d.escolhido and d.escolhido.titulo == "Minha Lista"
    d2 = DialogoHistorico(janela.historico)
    qtbot.addWidget(d2)
    d2.bt_excluir.click()
    assert d2.lista.count() == 0 and not d2.bt_retomar.isEnabled()
    assert janela.historico.listar() == []


# ------------------------------------------------ conexões, pausa e repetição de 403
def test_opcoes_levam_conexoes_e_pausa_e_o_ydl_recebe(janela):
    from meuyt.downloader import montar_opcoes_ydl
    janela.spin_conexoes.setValue(6)
    janela.combo_pausa.setCurrentIndex(janela.combo_pausa.findData("nenhuma"))
    op = janela.opcoes_atuais(1)
    assert op.conexoes == 6 and op.pausa == "nenhuma" and op.cookies_arquivo == ""
    ydl = montar_opcoes_ydl(op, None, None, None, None)
    assert ydl["concurrent_fragment_downloads"] == 6 and "cookiefile" not in ydl


def test_repete_uma_vez_o_que_deu_403(janela, qtbot, monkeypatch):
    from meuyt import downloader
    from meuyt.dominio import Item
    chamadas: dict[str, int] = {}

    def falso(url, op, ao_evento, logger, cancelado, ffmpeg=None):
        chamadas[url] = chamadas.get(url, 0) + 1
        if url == "u403" and chamadas[url] == 1:
            raise RuntimeError("HTTP Error 403: Forbidden")
        if url == "uerro":
            raise RuntimeError("Private video")
        return f"{url}.mp4"

    monkeypatch.setattr(downloader, "baixar", falso)
    janela.modelo.set_itens([Item("A", "uok"), Item("B", "u403"), Item("C", "uerro")])
    janela._ocupado(False)
    with qtbot.waitSignal(janela.download.terminado, timeout=20000) as sinal:
        janela.bt_baixar.click()
    assert sinal.args == [2, 1, 0]  # ok, erros (só o privado), cancelados
    assert chamadas == {"uok": 1, "u403": 2, "uerro": 1}  # 403 repetido; erro definitivo não
    assert [i.status for i in janela.modelo.itens] == [Status.CONCLUIDO, Status.CONCLUIDO, Status.ERRO]


def test_pausa_entre_videos_chama_a_espera(janela, qtbot, monkeypatch):
    from meuyt import downloader, servicos
    from meuyt.dominio import Item
    esperas = []
    monkeypatch.setattr(downloader, "baixar", lambda *a, **k: "x.mp4")
    original = servicos._TarefaDownload._esperar
    monkeypatch.setattr(servicos._TarefaDownload, "_esperar",
                        lambda self, s, *r: (esperas.append(s), original(self, s, *r))[1])
    janela.combo_pausa.setCurrentIndex(janela.combo_pausa.findData("curta"))  # pode ter vindo de outro teste
    janela.modelo.set_itens([Item("A", "u1"), Item("B", "u2"), Item("C", "u3")])
    janela._ocupado(False)
    with qtbot.waitSignal(janela.download.terminado, timeout=20000):
        janela.bt_baixar.click()
    assert len(esperas) == 2 and all(3.0 <= s <= 8.0 for s in esperas)  # entre 3 vídeos: 2 pausas
    janela.combo_pausa.setCurrentIndex(janela.combo_pausa.findData("nenhuma"))
    esperas.clear()
    janela.modelo.reiniciar([0, 1, 2])
    with qtbot.waitSignal(janela.download.terminado, timeout=20000):
        janela.bt_baixar.click()
    assert esperas == []


# ------------------------------------------------ estratégias alternativas para 403
def test_estrategias_montam_opcoes_do_ydl(tmp_path):
    from dataclasses import replace
    from meuyt.downloader import montar_opcoes_ydl
    from meuyt.dominio import Opcoes
    base = Opcoes(pasta=tmp_path, altura=720)
    e0 = montar_opcoes_ydl(base, None, None, None, None)
    e1 = montar_opcoes_ydl(replace(base, estrategia=1), None, None, None, None)
    e2 = montar_opcoes_ydl(replace(base, estrategia=2), None, None, None, None)
    e3 = montar_opcoes_ydl(replace(base, estrategia=3), None, None, None, None)
    assert e0["format"] == "bv*[height<=720]+ba/b[height<=720]/b" and "extractor_args" not in e0
    assert "vcodec:h264" in e1["format_sort"]
    assert "protocol^=m3u8" in e2["format"] and "height<=720" in e2["format"]
    assert e3["extractor_args"]["youtube"]["player_client"][0] == "web_safari"
    sem_limite = montar_opcoes_ydl(replace(Opcoes(pasta=tmp_path), estrategia=2), None, None, None, None)
    assert "height" not in sem_limite["format"]


def test_403_troca_de_estrategia_ate_funcionar(janela, qtbot, monkeypatch):
    from meuyt import downloader
    from meuyt.dominio import Item
    estrategias: list[int] = []

    def falso(url, op, ao_evento, logger, cancelado, ffmpeg=None):
        estrategias.append(op.estrategia)
        if op.estrategia < 2:  # padrão e H.264 dão 403; HLS funciona
            raise RuntimeError("HTTP Error 403: Forbidden")
        return "ok.mp4"

    monkeypatch.setattr(downloader, "baixar", falso)
    janela.modelo.set_itens([Item("A", "u")])
    janela._ocupado(False)
    with qtbot.waitSignal(janela.download.terminado, timeout=20000) as sinal:
        janela.bt_baixar.click()
    assert estrategias == [0, 1, 2]
    assert sinal.args == [1, 0, 0] and janela.modelo.itens[0].status == Status.CONCLUIDO
    assert any("Funcionou com a estratégia 2" in t for _, t in janela._registros)


def test_403_que_nunca_passa_termina_em_erro(janela, qtbot, monkeypatch):
    from meuyt import downloader
    from meuyt.dominio import Item
    estrategias: list[int] = []

    def falso(url, op, ao_evento, logger, cancelado, ffmpeg=None):
        estrategias.append(op.estrategia)
        raise RuntimeError("HTTP Error 403: Forbidden")

    monkeypatch.setattr(downloader, "baixar", falso)
    janela.modelo.set_itens([Item("A", "u")])
    janela._ocupado(False)
    with qtbot.waitSignal(janela.download.terminado, timeout=20000) as sinal:
        janela.bt_baixar.click()
    assert estrategias == [0, 1, 2, 3] and sinal.args == [0, 1, 0]
    assert janela.modelo.itens[0].status == Status.ERRO


# ------------------------------------------------ anti-robô: parar, avisar e retomar depois
def test_antirobo_interrompe_a_lista_e_avisa(janela, qtbot, monkeypatch):
    from meuyt import downloader
    from meuyt.dominio import Item
    tentativas: list[str] = []

    def falso(url, op, ao_evento, logger, cancelado, ffmpeg=None):
        tentativas.append(url)
        if url == "u1":
            return "ok.mp4"
        raise RuntimeError("Sign in to confirm you’re not a bot. Use --cookies-from-browser")

    monkeypatch.setattr(downloader, "baixar", falso)
    janela.combo_pausa.setCurrentIndex(janela.combo_pausa.findData("nenhuma"))
    janela.modelo.set_itens([Item(str(i), f"u{i}", id=str(i)) for i in range(1, 8)])
    janela._ocupado(False)
    with qtbot.waitSignal(janela.download.terminado, timeout=20000) as sinal:
        janela.bt_baixar.click()
    assert tentativas == ["u1", "u2", "u3", "u4"]  # u1 ok + 3 anti-robô seguidos, então para
    assert sinal.args == [1, 3, 0]
    estados = [i.status for i in janela.modelo.itens]
    assert estados[:4] == [Status.CONCLUIDO, Status.ERRO, Status.ERRO, Status.ERRO]
    assert all(e == Status.PENDENTE for e in estados[4:])  # não tentados: continuam para retomar
    texto = janela.label_resumo.text()
    assert "anti-robô 3 vezes" in texto and "Retomar" in texto and "Cookies do YouTube" in texto


def test_antirobo_nao_para_se_houver_sucesso_no_meio(janela, qtbot, monkeypatch):
    from meuyt import downloader
    from meuyt.dominio import Item

    def falso(url, op, ao_evento, logger, cancelado, ffmpeg=None):
        if url in ("u2", "u4"):
            raise RuntimeError("Sign in to confirm you’re not a bot")
        return "ok.mp4"

    monkeypatch.setattr(downloader, "baixar", falso)
    janela.combo_pausa.setCurrentIndex(janela.combo_pausa.findData("nenhuma"))
    janela.modelo.set_itens([Item(str(i), f"u{i}") for i in range(1, 6)])
    janela._ocupado(False)
    with qtbot.waitSignal(janela.download.terminado, timeout=20000) as sinal:
        janela.bt_baixar.click()
    assert sinal.args == [3, 2, 0] and "anti-robô" not in janela.label_resumo.text()


def test_antirobo_e_classificacao():
    from meuyt.dominio import classificar_erro, erro_antirobo
    assert erro_antirobo(classificar_erro("Sign in to confirm you’re not a bot"))


def test_importar_cookies_vai_para_as_opcoes_e_para_o_ydl(janela, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog
    from meuyt.downloader import montar_opcoes_ydl
    arq = tmp_path / "youtube.txt"
    arq.write_text("# Netscape HTTP Cookie File\n")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(arq), ""))
    janela.bt_cookies_importar.click()
    assert janela.edit_cookies.text() == str(arq)
    assert "conta secundária" in janela.label_resumo.text()
    ydl = montar_opcoes_ydl(janela.opcoes_atuais(1), None, None, None, None)
    assert ydl["cookiefile"] != str(arq) and "cookiesfrombrowser" not in ydl
    janela.bt_cookies_remover.click()
    assert janela.opcoes_atuais(1).cookies_arquivo == ""


def test_tema_katomart_e_navegacao_lateral(janela):
    assert "#D53C3D" in janela.styleSheet()
    assert janela.botoes_nav[0].isChecked()
    janela.botoes_nav[1].click()
    assert janela.abas.currentIndex() == 1
    janela.abas.setCurrentIndex(0)
    assert janela.botoes_nav[0].isChecked()


def test_icone_do_aplicativo_existe():
    from meuyt.caminhos import recurso
    assert recurso("meuyt/recursos/icone.png").is_file() and recurso("meuyt/recursos/icone.ico").is_file()


def test_aba_audio_extrai_mp3_de_um_video(janela, qtbot, tmp_path):
    import shutil
    import subprocess
    ff = shutil.which("ffmpeg")
    if not ff or "libmp3lame" not in subprocess.run([ff, "-hide_banner", "-encoders"],
                                                    capture_output=True, text=True).stdout:
        pytest.skip("ffmpeg com libmp3lame não encontrado")
    video = tmp_path / "aula.mp4"
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=64x64:r=10",
                    "-f", "lavfi", "-i", "sine=d=1", "-shortest", "-pix_fmt", "yuv420p", str(video)],
                   check=True)
    janela.botoes_nav[2].click()
    assert janela.abas.currentIndex() == 2
    aba = janela.aba_audio
    assert aba.adicionar_arquivos([str(video), str(tmp_path / "nao_existe.mp4"), str(tmp_path / "x.txt")]) == 1
    qtbot.waitUntil(lambda: aba.modelo.itens[0].midia is not None, timeout=10000)
    assert aba.modelo.itens[0].info_saida == "MP3 192 kbps"
    aba.combo_qualidade.setCurrentIndex(aba.combo_qualidade.findData(128))
    with qtbot.waitSignal(aba.servico.terminado, timeout=30000):
        aba.bt_extrair.click()
    assert (tmp_path / "aula.mp3").is_file()
    assert aba.modelo.itens[0].status == Status.CONCLUIDO
    assert "Concluídos: 1" in aba.label_resumo.text()
    janela.audio.aguardar()
    assert "MP3 128 kbps" in janela.aba_audio.info_para_relatorio()["Áudio (extração)"]

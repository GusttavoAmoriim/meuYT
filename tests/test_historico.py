import json
from pathlib import Path

from meuyt import historico as h
from meuyt.dominio import Item, Status


def _itens():
    return [Item("A", "http://x/a", 10, "a"), Item("B", "http://x/b", 20, "b"), Item("C", "http://x/c", 30, "c")]


def test_destino_nao_repete_o_nome_da_playlist(tmp_path):
    base = tmp_path / "Previsão Enem 26  NATUREZA"
    base.mkdir()
    # a pasta escolhida já tem o nome da playlist (espaços diferentes não importam)
    assert h.resolver_destino(base, "Previsão Enem 26 NATUREZA") == base
    # pasta comum: cria a subpasta
    assert h.resolver_destino(tmp_path, "Lista") == tmp_path / "Lista"
    # vídeo único: a própria pasta
    assert h.resolver_destino(tmp_path, "") == tmp_path


def test_destino_continua_em_subpasta_existente(tmp_path):
    base = tmp_path / "Lista"
    (base / "Lista").mkdir(parents=True)  # download antigo (versão 2.3.1) com pasta repetida
    assert h.resolver_destino(base, "Lista") == base / "Lista"


def test_varredura_ignora_temporarios_e_partes(tmp_path):
    for nome in ("Um [a].mp4", "Dois [b].f616.mp4", "Tres [c].mp4.part", "Quatro [d].mp4.ytdl",
                 "Cinco [e].mp3", "x [f] y.mp4"):
        (tmp_path / nome).write_bytes(b"x")
    assert set(h.varrer_pastas([tmp_path], "video")) == {"a"}
    assert set(h.varrer_pastas([tmp_path], "audio")) == {"e"}
    assert h.varrer_pastas([tmp_path / "nao_existe"], "video") == {}


def test_chave_ignora_parametros_extras_da_playlist():
    a = h.chave_de("https://www.youtube.com/playlist?list=PL123&si=abc")
    b = h.chave_de("https://www.youtube.com/playlist?si=zzz&list=PL123")
    assert a == b != h.chave_de("https://www.youtube.com/playlist?list=PL999")


def test_aplicar_marca_concluidos_pelo_disco(tmp_path):
    (tmp_path / "Um [a].mp4").write_bytes(b"x")
    itens = _itens()
    feitos = h.aplicar_ao_registro(None, itens, h.varrer_pastas([tmp_path], "video"))
    assert feitos == 1
    assert itens[0].status == Status.CONCLUIDO and not itens[0].marcado
    assert itens[1].marcado and itens[2].status == Status.PENDENTE


def test_registro_concluido_sem_arquivo_volta_a_pendente(tmp_path):
    reg = h.novo_registro("http://x/lista?list=1", "L", _itens(), tmp_path, tmp_path, "video", None)
    reg.itens[1].status, reg.itens[1].arquivo = "Concluído", str(tmp_path / "sumiu.mp4")
    reg.itens[2].status, reg.itens[2].motivo = "Erro", "Falha de rede"
    itens = _itens()
    assert h.aplicar_ao_registro(reg, itens, {}) == 0
    assert itens[1].status == Status.PENDENTE
    assert itens[2].status == Status.ERRO and itens[2].motivo == "Falha de rede" and itens[2].marcado


def test_repositorio_salva_carrega_e_trata_interrompido(tmp_path):
    repo = h.RepositorioHistorico(tmp_path / "hist")
    reg = h.novo_registro("http://x/lista?list=1", "Lista", _itens(), tmp_path, tmp_path, "video", 720)
    reg.itens[0].status = "Baixando"  # app fechado no meio do download
    reg.itens[1].status = "Concluído"
    repo.salvar(reg)
    assert not list((tmp_path / "hist").glob("*.tmp"))
    lido = repo.carregar(reg.chave)
    assert lido.itens[0].status == "Pendente" and lido.altura == 720
    assert lido.resumo() == "1 de 3 concluídos"
    assert [r.chave for r in repo.listar()] == [reg.chave]
    repo.excluir(reg.chave)
    assert repo.listar() == []


def test_arquivo_corrompido_nao_derruba(tmp_path):
    repo = h.RepositorioHistorico(tmp_path)
    (tmp_path / "abc.json").write_text("{ isso nao é json", encoding="utf-8")
    assert repo.carregar("abc") is None and repo.listar() == []


def test_diario_registra_eventos(tmp_path):
    repo = h.RepositorioHistorico(tmp_path)
    repo.anotar("INICIADO", "Video 1")
    repo.anotar("CONCLUIDO", "Video 1", "C:/x.mp4")
    linhas = repo.diario.read_text(encoding="utf-8").splitlines()
    assert "INICIADO" in linhas[0] and "Video 1" in linhas[0]
    assert "CONCLUIDO" in linhas[1] and "C:/x.mp4" in linhas[1]
    json.dumps(h.item_registro(_itens()[0]).__dict__)  # serializável

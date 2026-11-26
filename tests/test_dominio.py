from meuyt.dominio import (Status, classificar_erro, formatar_duracao, formatar_velocidade,
                           itens_de_info, nome_seguro)
from meuyt.relatorio import ocultar_sensiveis


def test_formatar_duracao():
    assert formatar_duracao(None) == "—"
    assert formatar_duracao(65) == "1:05"
    assert formatar_duracao(3725) == "1:02:05"


def test_formatar_velocidade():
    assert formatar_velocidade(None) == ""
    assert formatar_velocidade(1536) == "1.5 KB/s"


def test_nome_seguro():
    assert nome_seguro('Meu: "vídeo"/1?') == "Meu vídeo1"
    assert nome_seguro("...") == "playlist"
    assert len(nome_seguro("a" * 500)) <= 80


def test_itens_video_unico():
    titulo, itens, ign = itens_de_info(
        {"id": "x", "title": "Oi", "duration": 12.0, "webpage_url": "http://a/x"}, "http://orig")
    assert titulo is None and ign == 0
    assert itens[0].titulo == "Oi" and itens[0].duracao == 12 and itens[0].url == "http://a/x"
    assert itens[0].status == Status.PENDENTE


def test_itens_playlist_ignora_privados():
    info = {"title": "Lista", "entries": [
        {"id": "1", "title": "A", "url": "http://v/1", "duration": 5},
        None,                       # vídeo privado/removido
        {"id": "3", "title": "C"},  # sem link
        {"id": "4", "url": "http://v/4"},
    ]}
    titulo, itens, ign = itens_de_info(info, "http://lista")
    assert titulo == "Lista" and ign == 2
    assert [i.titulo for i in itens] == ["A", "http://v/4"]


def test_classificar_erro():
    assert "privado" in classificar_erro("ERROR: Private video. Sign in")
    assert "429" in classificar_erro("HTTP Error 429: Too Many Requests")
    assert "503" in classificar_erro("HTTP Error 503: Service Temporarily Unavailable")
    assert "ffmpeg" in classificar_erro("ERROR: ffprobe and ffmpeg not found")
    assert "rede" in classificar_erro("Unable to download webpage: getaddrinfo failed")
    assert "\x1b" not in classificar_erro("\x1b[0;31mERROR:\x1b[0m HTTP Error 403")
    assert "não identificado" in classificar_erro("algo estranho")


def test_ocultar_sensiveis():
    txt = ("GET https://x/y?token=ABC123&id=5\nCookie: sessao=zzz\n"
           "--cookies C:\\Users\\eu\\cookies.txt")
    out = ocultar_sensiveis(txt)
    assert "ABC123" not in out and "sessao=zzz" not in out and "cookies.txt" not in out
    assert "id=5" in out


def test_pausa_para_limite():
    from meuyt.dominio import pausa_para_limite as p
    assert p(1.0, 50) == 1.0           # trabalha 1 s, dorme 1 s => média 50 %
    assert p(1.0, 25) == 3.0
    assert p(0.5, 20) == 2.0
    assert p(2.0, 100) == 0.0          # sem limite
    assert p(1.0, 5) == 9.0            # abaixo do mínimo (10 %) é ajustado para 10 %
    assert p(0.0, 50) == 0.0 and p(1.0, 500) == 0.0
    t, L = 0.7, 40                     # a média resultante bate com o limite pedido
    assert abs(t / (t + p(t, L)) - L / 100) < 1e-9


def test_conexoes_e_pausa_e_erro_transitorio():
    from meuyt.dominio import (erro_transitorio, limitar_conexoes, pausa_entre_videos)
    assert limitar_conexoes(0) == 1 and limitar_conexoes(99) == 8 and limitar_conexoes("x") == 4
    assert pausa_entre_videos("curta", lambda: 0.0) == 3.0 and pausa_entre_videos("curta", lambda: 1.0) == 8.0
    assert pausa_entre_videos("longa", lambda: 0.0) == 20.0 and pausa_entre_videos("longa", lambda: 1.0) == 40.0
    assert pausa_entre_videos("nenhuma") == 0.0
    assert erro_transitorio("Acesso negado (403): tente atualizar o yt-dlp")
    assert erro_transitorio("Muitas requisições (429): aguarde um pouco")
    assert not erro_transitorio("Vídeo privado")


def test_cookies_arquivo_inexistente_e_copia(tmp_path):
    import pytest
    from yt_dlp.utils import DownloadError
    from meuyt import downloader
    from meuyt.dominio import Opcoes, classificar_erro
    with pytest.raises(DownloadError) as e:
        downloader._copiar_cookies(str(tmp_path / "nao.txt"))
    assert "cookies.txt" in classificar_erro(str(e.value))
    f = tmp_path / "c.txt"
    f.write_text("# Netscape HTTP Cookie File\n")
    copia = downloader._copiar_cookies(f'"{f}"')
    assert copia != str(f) and open(copia).read() == f.read_text()

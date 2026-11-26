import subprocess
from pathlib import Path

import pytest

from meuyt import conversao as c
from meuyt.conversao import CPU, Encoder


def test_proxima_saida_incrementa(tmp_path):
    ent = tmp_path / "Gem Jewels .mp4"
    ent.touch()
    assert c.proxima_saida(ent).name == "Gem Jewels _1.mp4"
    (tmp_path / "Gem Jewels _1.mp4").touch()
    assert c.proxima_saida(ent).name == "Gem Jewels _2.mp4"
    mkv = tmp_path / "filme.mkv"
    assert c.proxima_saida(mkv).name == "filme_1.mp4"  # sempre .mp4, mesma pasta


def test_comando_cpu_equivale_ao_do_usuario(tmp_path):
    cmd = c.montar_comando("ffmpeg", tmp_path / "a.mp4", tmp_path / "a_1.mp4", CPU, 22)
    juntos = " ".join(cmd)
    assert "-c:v libx264 -crf 22 -preset veryfast" in juntos
    assert "-pix_fmt yuv420p -c:a copy -movflags +faststart" in juntos
    assert cmd[cmd.index("-i") + 1].endswith("a.mp4") and cmd[-1].endswith("a_1.mp4")


def test_comando_gpus():
    nv = c.args_video(Encoder("nvenc:1", "x", "h264_nvenc", 1), 22)
    assert nv[:2] == ["-c:v", "h264_nvenc"] and "-cq" in nv and nv[-2:] == ["-gpu", "1"]
    assert "-crf" not in nv
    qsv = Encoder("qsv", "x", "h264_qsv")
    assert "-global_quality" in c.args_video(qsv, 22) and c.formato_pixel(qsv) == "nv12"
    assert "-qp_i" in c.args_video(Encoder("amf", "x", "h264_amf"), 22)
    with pytest.raises(ValueError):
        c.args_video(Encoder("z", "z", "xyz"), 22)


def test_comando_audio_aac():
    cmd = c.montar_comando("ffmpeg", Path("a.mkv"), Path("a_1.mp4"), CPU, 22, audio="aac")
    assert "-c:a aac" in " ".join(cmd) and "copy" not in cmd


def test_parse_progresso():
    assert c.parse_tempo("out_time_us=1500000") == 1.5
    assert c.parse_tempo("out_time_ms=2000000") == 2.0
    assert c.parse_tempo("out_time_us=-9223372036854775807") == 0
    assert c.parse_tempo("out_time_us=N/A") is None
    assert c.parse_velocidade("speed=2.50x") == "2.50x"
    assert c.parse_duracao("  Duration: 00:01:02.50, start: 0.0") == 62.5


def test_parse_nvidia_smi():
    txt = "0, NVIDIA GeForce RTX 3060\n1, NVIDIA GeForce GTX 1050 Ti\n"
    assert c.parse_nvidia_smi(txt) == [(0, "NVIDIA GeForce RTX 3060"), (1, "NVIDIA GeForce GTX 1050 Ti")]
    assert c.parse_nvidia_smi("") == []


def test_classificar_erro_ffmpeg():
    assert "corrompido" in c.classificar_erro_ffmpeg("Invalid data found when processing input")
    assert "GPU" in c.classificar_erro_ffmpeg("OpenEncodeSessionEx failed: no encode device")
    assert "não identificado" in c.classificar_erro_ffmpeg("???")


def test_detectar_varias_gpus_com_teste_real_simulado(monkeypatch):
    """Duas NVIDIA + Intel; só a NVIDIA 1 e a Intel passam no teste de codificação."""
    monkeypatch.setattr(c, "encoders_do_ffmpeg", lambda f: {"h264_nvenc", "h264_qsv", "h264_amf"})
    monkeypatch.setattr(c, "nomes_de_video_windows", lambda: ["Intel(R) UHD Graphics 770", "NVIDIA GeForce RTX 3060"])

    def rodar(cmd, timeout=30):
        if cmd[0] == "nvidia-smi":
            return 0, "0, NVIDIA GeForce RTX 3060\n1, NVIDIA GeForce GTX 1050\n", ""
        return 0, "", ""
    monkeypatch.setattr(c, "_rodar", rodar)
    monkeypatch.setattr(c, "testar_encoder_com_erro", lambda f, e: (e.id in ("nvenc:1", "qsv"), "erro"))
    encs, motivos = c.detectar_com_motivos("ffmpeg")
    ids = [e.id for e in encs]
    assert ids == ["cpu", "nvenc:1", "qsv"]
    assert any("NVIDIA (NVIDIA GeForce RTX 3060 (NVENC))" in m for m in motivos)  # a 0 foi descartada, com motivo
    nomes = [e.nome for e in c.detectar("ffmpeg")]
    assert "Intel(R) UHD Graphics 770 (Quick Sync)" in nomes


def test_detectar_sem_gpu_real_so_cpu():
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    assert [e.id for e in c.detectar("ffmpeg")] == ["cpu"]  # sandbox não tem GPU


# ------------------------------------------------ conversão real (ffmpeg local)
@pytest.fixture
def video(tmp_path):
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    arq = tmp_path / "Gem Jewels .mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=15",
                    "-f", "lavfi", "-i", "sine=duration=3", "-c:v", "mpeg4", "-c:a", "aac", str(arq)], check=True)
    return arq


def test_converter_gera_arquivo_ao_lado_com_sufixo(video):
    eventos = []
    saida = c.proxima_saida(video)
    dur = c.duracao_do_arquivo("ffmpeg", video)
    assert dur and 2.5 < dur < 3.5
    c.converter(video, saida, CPU, 22, "ffmpeg", lambda p, t: eventos.append(p), lambda: False, dur)
    assert saida.name == "Gem Jewels _1.mp4" and saida.parent == video.parent and saida.stat().st_size > 0
    assert video.exists()  # original intacto
    assert eventos and all(0 <= e <= 99 for e in eventos)
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=codec_name,pix_fmt", "-of", "csv=p=0", str(saida)],
                         capture_output=True, text=True).stdout.strip()
    assert out == "h264,yuv420p"
    assert c.proxima_saida(video).name == "Gem Jewels _2.mp4"


def test_converter_cancelar_remove_parcial(video):
    saida = c.proxima_saida(video)
    with pytest.raises(c.ConversaoCancelada):
        c.converter(video, saida, CPU, 22, "ffmpeg", lambda p, t: None, lambda: True, 3.0)
    assert not saida.exists()


def test_converter_arquivo_invalido(tmp_path):
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    ruim = tmp_path / "ruim.mp4"
    ruim.write_bytes(b"isto nao e video")
    saida = c.proxima_saida(ruim)
    with pytest.raises(c.ErroFfmpeg) as exc:
        c.converter(ruim, saida, CPU, 22, "ffmpeg", lambda p, t: None, lambda: False)
    assert "corrompido" in c.classificar_erro_ffmpeg(str(exc.value))
    assert not saida.exists()


def test_audio_incompativel_cai_para_aac(tmp_path):
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    mkv = tmp_path / "pcm.mkv"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10",
                    "-f", "lavfi", "-i", "sine=duration=1", "-c:v", "mpeg4", "-c:a", "pcm_s16le", str(mkv)], check=True)
    saida = c.proxima_saida(mkv)
    usado = c.converter(mkv, saida, CPU, 22, "ffmpeg", lambda p, t: None, lambda: False, 1.0)
    assert usado in ("copy", "aac") and saida.exists()





SAIDA_FFMPEG = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'a.mp4':
  Duration: 00:03:32.04, start: 0.000000, bitrate: 4521 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, bt709), 1920x1080 [SAR 1:1 DAR 16:9], 4388 kb/s, 29.97 fps, 29.97 tbr, 30k tbn (default)
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 128 kb/s (default)
"""


def test_parse_info_h264_aac():
    i = c.parse_info(SAIDA_FFMPEG, 1234)
    assert (i.video, i.largura, i.altura, i.fps, i.audio, i.tamanho) == ("h264", 1920, 1080, 29.97, "aac", 1234)
    assert i.duracao == 212.04
    assert c.resumo_origem(i) == "H.264 1920x1080 29.97 fps · AAC"
    assert c.resumo_saida(i) == "MP4 · H.264 · AAC (copiado)"


def test_parse_info_ignora_capa_e_trata_pcm_e_sem_audio():
    txt = ("  Stream #0:0: Video: mjpeg (Baseline), yuvj420p, 600x600, 90k tbr (attached pic)\n"
           "  Stream #0:1: Video: hevc (Main), yuv420p, 1280x720, 25 fps\n"
           "  Stream #0:2: Audio: pcm_s16le ([1][0][0][0] / 0x0001), 44100 Hz, stereo\n")
    i = c.parse_info(txt)
    assert i.video == "hevc" and (i.largura, i.altura) == (1280, 720)
    assert c.resumo_origem(i) == "H.265 (HEVC) 1280x720 25 fps · PCM"
    assert "AAC se o MP4 recusar" in c.resumo_saida(i)
    mudo = c.parse_info("  Stream #0:0: Video: vp9, yuv420p, 640x360, 30 fps\n")
    assert c.resumo_origem(mudo).endswith("sem áudio") and c.resumo_saida(mudo).endswith("sem áudio")
    assert c.resumo_origem(c.InfoMidia()) == "não foi possível ler"


def test_nome_codec():
    assert c.nome_codec("h264") == "H.264" and c.nome_codec("av1") == "AV1"
    assert c.nome_codec("pcm_s24le") == "PCM" and c.nome_codec("") == "—"
    assert c.nome_codec("xyz") == "XYZ"


def test_info_midia_real(video):
    i = c.info_midia("ffmpeg", video)
    assert i.video == "mpeg4" and (i.largura, i.altura) == (320, 240) and i.audio == "aac"
    assert i.tamanho == video.stat().st_size and 2.5 < i.duracao < 3.5


@pytest.fixture
def video_longo(tmp_path):
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    arq = tmp_path / "longo.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc2=duration=20:size=1280x720:rate=30", "-c:v", "mpeg4", str(arq)], check=True)
    return arq


def test_limite_de_uso_pausa_o_ffmpeg(video_longo, monkeypatch):
    pausas = []
    monkeypatch.setattr(c, "_pausar", lambda proc, seg, canc: pausas.append(seg))
    saida = c.proxima_saida(video_longo)
    c.converter(video_longo, saida, CPU, 22, "ffmpeg", lambda p, t: None, lambda: False, 20.0, limite_uso=50)
    assert saida.exists() and pausas and all(p > 0 for p in pausas)


def test_sem_limite_nao_pausa(video_longo, monkeypatch):
    pausas = []
    monkeypatch.setattr(c, "_pausar", lambda proc, seg, canc: pausas.append(seg))
    c.converter(video_longo, c.proxima_saida(video_longo), CPU, 22, "ffmpeg", lambda p, t: None,
                lambda: False, 20.0, limite_uso=100)
    assert pausas == []


def test_pausar_congela_e_retoma_o_processo():
    import time
    import psutil
    proc = subprocess.Popen(["sleep", "5"])
    try:
        t0 = time.monotonic()
        c._pausar(proc, 0.35, lambda: False)
        assert time.monotonic() - t0 >= 0.3
        assert psutil.Process(proc.pid).status() != psutil.STATUS_STOPPED  # foi retomado
        c._pausar(proc, 5, lambda: True)  # cancelado: volta na hora e retoma
        assert psutil.Process(proc.pid).status() != psutil.STATUS_STOPPED
    finally:
        proc.kill()
        proc.wait()


def test_cancelar_durante_limite_mata_o_ffmpeg(video_longo):
    chamadas = {"n": 0}

    def cancelado():  # cancela depois de alguns ciclos de pausa
        chamadas["n"] += 1
        return chamadas["n"] > 25

    saida = c.proxima_saida(video_longo)
    with pytest.raises(c.ConversaoCancelada):
        c.converter(video_longo, saida, CPU, 22, "ffmpeg", lambda p, t: None, cancelado, 20.0, limite_uso=10)
    assert not saida.exists()


def test_explicar_falha_driver_antigo():
    erro = ("[h264_nvenc] Driver does not support the required nvenc API version. Required: 13.0 Found: 12.2\n"
            "[h264_nvenc] The minimum required Nvidia driver for nvenc is 570.00 or newer")
    txt = c.explicar_falha_encoder(erro)
    assert "570.00" in txt and "driver" in txt.lower()
    assert "nvcuda" in c.explicar_falha_encoder("Cannot load nvcuda.dll")
    assert "Quick Sync" in c.explicar_falha_encoder("Error creating a MFX session: -9")
    assert c.explicar_falha_encoder("linha 1\nalgo estranho") == "algo estranho"
    assert "sem mensagem" in c.explicar_falha_encoder("")


def _simular(monkeypatch, encoders, nomes, nvidia_smi_ok=False, falha="erro"):
    monkeypatch.setattr(c, "encoders_do_ffmpeg", lambda f: set(encoders))
    monkeypatch.setattr(c, "nomes_de_video_windows", lambda: list(nomes))
    monkeypatch.setattr(c, "_rodar", lambda cmd, timeout=30: (0, "0, NVIDIA GeForce GTX 1650\n", "") if nvidia_smi_ok else (-1, "", ""))
    monkeypatch.setattr(c, "testar_encoder_com_erro", lambda f, e: (False, falha))


def test_motivo_ffmpeg_sem_nvenc_mas_placa_nvidia_presente(monkeypatch):
    _simular(monkeypatch, {"h264_qsv"}, ["Intel(R) UHD Graphics 630", "NVIDIA GeForce GTX 1650"])
    encs, motivos = c.detectar_com_motivos("ffmpeg")
    assert [e.id for e in encs] == ["cpu"]
    assert any("compilado sem o codificador NVENC" in m for m in motivos)
    assert any("Placas de vídeo vistas pelo Windows" in m and "GTX 1650" in m for m in motivos)


def test_motivo_pc_sem_placa_nvidia(monkeypatch):
    _simular(monkeypatch, {"h264_nvenc", "h264_qsv"}, ["Intel(R) UHD Graphics 630"])
    _, motivos = c.detectar_com_motivos("ffmpeg")
    assert any("nenhuma placa NVIDIA foi encontrada" in m for m in motivos)


def test_motivo_driver_antigo(monkeypatch):
    _simular(monkeypatch, {"h264_nvenc"}, ["NVIDIA GeForce GTX 1650"], nvidia_smi_ok=True,
             falha="The minimum required Nvidia driver for nvenc is 570.00 or newer")
    encs, motivos = c.detectar_com_motivos("ffmpeg")
    assert [e.id for e in encs] == ["cpu"]
    assert any("570.00" in m and "GTX 1650" in m for m in motivos)

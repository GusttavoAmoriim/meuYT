import shutil
import subprocess
from pathlib import Path

import pytest

from meuyt import audio
from meuyt.conversao import ConversaoCancelada, ErroFfmpeg, encoders_do_ffmpeg

FFMPEG = shutil.which("ffmpeg")
tem_mp3 = bool(FFMPEG) and "libmp3lame" in subprocess.run(
    [FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout if FFMPEG else False


def test_comando_extrai_so_o_audio_em_mp3(tmp_path):
    cmd = audio.montar_comando_audio("ffmpeg", tmp_path / "v.mp4", tmp_path / "v.mp3", 256)
    juntos = " ".join(cmd)
    assert "-vn -map 0:a:0 -c:a libmp3lame -b:a 256k" in juntos
    assert cmd[cmd.index("-i") + 1].endswith("v.mp4") and cmd[-1].endswith("v.mp3")


def test_proxima_saida_audio_nao_sobrescreve(tmp_path):
    video = tmp_path / "Aula 1.mkv"
    video.touch()
    assert audio.proxima_saida_audio(video).name == "Aula 1.mp3"
    (tmp_path / "Aula 1.mp3").touch()
    assert audio.proxima_saida_audio(video).name == "Aula 1_1.mp3"
    (tmp_path / "Aula 1_1.mp3").touch()
    assert audio.proxima_saida_audio(video).name == "Aula 1_2.mp3"


def test_classificar_erro_audio():
    assert "não tem faixa de áudio" in audio.classificar_erro_audio(
        "Stream map '0:a:0' matches no streams.")
    assert "libmp3lame" in audio.classificar_erro_audio("Unknown encoder 'libmp3lame'")
    assert "corrompido" in audio.classificar_erro_audio("Invalid data found when processing input")


@pytest.mark.skipif(not tem_mp3, reason="ffmpeg com libmp3lame não encontrado")
def test_extrair_de_verdade(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=d=2:s=64x64:r=10",
                    "-f", "lavfi", "-i", "sine=f=440:d=2", "-shortest", "-pix_fmt", "yuv420p", str(video)],
                   check=True)
    saida = audio.proxima_saida_audio(video)
    progressos = []
    audio.extrair(video, saida, 128, FFMPEG, lambda p, t: progressos.append(p), lambda: False, 2.0)
    assert saida.is_file() and saida.stat().st_size > 1000
    info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,bit_rate",
                           "-of", "csv=p=0", str(saida)], capture_output=True, text=True).stdout
    assert "mp3" in info


@pytest.mark.skipif(not tem_mp3, reason="ffmpeg com libmp3lame não encontrado")
def test_video_sem_audio_da_erro_claro(tmp_path):
    video = tmp_path / "mudo.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=64x64:r=10",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    saida = tmp_path / "mudo.mp3"
    with pytest.raises(ErroFfmpeg) as e:
        audio.extrair(video, saida, 128, FFMPEG, lambda p, t: None, lambda: False, 1.0)
    assert "não tem faixa de áudio" in audio.classificar_erro_audio(str(e.value))
    assert not saida.exists()


@pytest.mark.skipif(not tem_mp3, reason="ffmpeg com libmp3lame não encontrado")
def test_cancelar_remove_o_arquivo_parcial(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=64x64:r=10",
                    "-f", "lavfi", "-i", "sine=d=1", "-shortest", "-pix_fmt", "yuv420p", str(video)], check=True)
    saida = tmp_path / "v.mp3"
    with pytest.raises(ConversaoCancelada):
        audio.extrair(video, saida, 128, FFMPEG, lambda p, t: None, lambda: True, 1.0)
    assert not saida.exists()

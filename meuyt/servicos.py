"""Serviços em segundo plano (QThreadPool + QRunnable). Resultado volta por sinais."""

from __future__ import annotations

import logging
import subprocess
import sys
import dataclasses
import threading
import time
import traceback
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal
from yt_dlp.utils import DownloadCancelled

from . import audio, conversao, downloader
from .caminhos import exe_ffmpeg, localizar_ffmpeg
from .dominio import (ESPERA_ENTRE_ESTRATEGIAS_S, ESTRATEGIAS, ESTRATEGIAS_DE_REPETICAO,
                      LIMITE_ANTIROBO, Opcoes, Status, classificar_erro, erro_antirobo,
                      erro_transitorio, limpar_ansi, pausa_entre_videos)

log = logging.getLogger("meuyt")

ESPERA_RETENTATIVA_S = 45.0  # antes de repetir os vídeos que deram 403/429
ESCALA_ESPERA = 1.0  # multiplica as pausas e esperas (os testes usam 0)


# ---------------------------------------------------------------- análise
class _SinaisAnalise(QObject):
    concluido = pyqtSignal(str, object)  # título da playlist ("" se vídeo único), itens
    falhou = pyqtSignal(str, str)  # motivo curto, detalhe


class _TarefaAnalise(QRunnable):
    def __init__(self, url: str, sinais: _SinaisAnalise) -> None:
        super().__init__()
        self.url, self.sinais = url, sinais

    def run(self) -> None:  # thread do pool: nada de widgets aqui
        log.info("Analisando: %s", self.url)
        try:
            titulo, itens = downloader.analisar(self.url, downloader.AdaptadorYdl())
        except Exception as exc:  # erros do worker viram sinal
            detalhe = limpar_ansi(traceback.format_exc())
            motivo = classificar_erro(str(exc))
            log.error("Falha ao analisar (%s): %s", motivo, limpar_ansi(str(exc)))
            log.debug("Traceback:\n%s", detalhe)
            self.sinais.falhou.emit(motivo, detalhe)
            return
        log.info("Análise concluída: %d item(ns)", len(itens))
        self.sinais.concluido.emit(titulo or "", itens)


class ServicoAnalise(QObject):
    concluido = pyqtSignal(str, object)
    falhou = pyqtSignal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self._sinais = _SinaisAnalise()  # vive na thread da GUI: emissões chegam enfileiradas
        self._sinais.concluido.connect(self.concluido)
        self._sinais.falhou.connect(self.falhou)

    def analisar(self, url: str) -> None:
        self.pool.start(_TarefaAnalise(url, self._sinais))

    def aguardar(self, ms: int = 10000) -> bool:
        return self.pool.waitForDone(ms)


# --------------------------------------------------------------- download
class _SinaisDownload(QObject):
    progresso = pyqtSignal(int, int, str)  # linha, %, texto
    status = pyqtSignal(int, str, str, str, str)  # linha, status, motivo, detalhe, arquivo
    terminado = pyqtSignal(int, int, int)  # ok, erros, cancelados
    aviso = pyqtSignal(str)  # mensagem para mostrar junto do resumo final


class _TarefaDownload(QRunnable):
    def __init__(self, tarefas, opcoes: Opcoes, sinais: _SinaisDownload,
                 cancelar: threading.Event, ffmpeg: str | None) -> None:
        super().__init__()
        self.tarefas, self.opcoes, self.sinais = tarefas, opcoes, sinais
        self.cancelar, self.ffmpeg = cancelar, ffmpeg

    def _esperar(self, segundos: float, linha: int, pct: int, texto: str) -> None:
        """Espera em passos curtos para o Cancelar responder logo."""
        segundos *= ESCALA_ESPERA
        if segundos <= 0:
            return
        self.sinais.progresso.emit(linha, pct, texto)
        fim = time.monotonic() + segundos
        while time.monotonic() < fim and not self.cancelar.is_set():
            time.sleep(min(0.1, max(0.0, fim - time.monotonic())))

    def _baixar_um(self, linha: int, url: str, titulo: str,
                   opcoes: Opcoes | None = None) -> tuple[str, str]:
        """Baixa um vídeo. Devolve ("ok"|"erro"|"cancelado", motivo do erro)."""
        self.sinais.status.emit(linha, Status.BAIXANDO.value, "", "", "")
        log.info("Baixando: %s (%s)", titulo, url)

        def ao_evento(evento: str, pct: int, texto: str) -> None:
            if evento == "processando":
                self.sinais.status.emit(linha, Status.PROCESSANDO.value, "", "", "")
            self.sinais.progresso.emit(linha, pct, texto)

        try:
            arquivo = downloader.baixar(
                url, opcoes or self.opcoes, ao_evento, downloader.AdaptadorYdl(),
                self.cancelar.is_set, self.ffmpeg,
            )
        except DownloadCancelled:
            log.warning("Cancelado: %s", titulo)
            self.sinais.status.emit(linha, Status.CANCELADO.value, "", "", "")
            return "cancelado", ""
        except Exception as exc:
            detalhe = limpar_ansi(traceback.format_exc())
            motivo = classificar_erro(str(exc))
            log.error("Falha em '%s' (%s): %s", titulo, motivo, limpar_ansi(str(exc)))
            log.debug("Traceback:\n%s", detalhe)
            self.sinais.status.emit(linha, Status.ERRO.value, motivo, detalhe, "")
            return "erro", motivo
        log.info("Concluído: %s", arquivo)
        self.sinais.progresso.emit(linha, 100, "")
        self.sinais.status.emit(linha, Status.CONCLUIDO.value, "", "", arquivo)
        return "ok", ""

    def _repetir_com_alternativas(self, linha: int, url: str, titulo: str) -> str:
        """Repete um vídeo que deu 403, trocando de estratégia a cada tentativa até um funcionar."""
        resultado = "erro"
        for n, est in enumerate(ESTRATEGIAS_DE_REPETICAO):
            if self.cancelar.is_set():
                break
            if n:
                self._esperar(ESPERA_ENTRE_ESTRATEGIAS_S, linha, 0, "Aguardando para tentar outra estratégia")
                if self.cancelar.is_set():
                    break
            log.warning("Repetindo '%s' com a estratégia %d: %s", titulo, est, ESTRATEGIAS[est])
            resultado, motivo = self._baixar_um(
                linha, url, titulo, dataclasses.replace(self.opcoes, estrategia=est))
            if resultado == "ok":
                log.info("Funcionou com a estratégia %d (%s): %s", est, ESTRATEGIAS[est], titulo)
                break
            if resultado == "erro" and not erro_transitorio(motivo):
                break  # outro tipo de erro: insistir não ajuda
        return resultado

    def run(self) -> None:
        ok = erros = cancelados = 0
        try:
            repetir: list[tuple[int, str, str]] = []
            total = len(self.tarefas)
            antirobo_seguidos = 0
            parou_por_bloqueio = False
            for n, (linha, url, titulo) in enumerate(self.tarefas):
                if self.cancelar.is_set():
                    cancelados += 1
                    self.sinais.status.emit(linha, Status.CANCELADO.value, "", "", "")
                    continue
                resultado, motivo = self._baixar_um(linha, url, titulo)
                if resultado == "ok":
                    ok += 1
                elif resultado == "cancelado":
                    cancelados += 1
                else:
                    erros += 1
                    if erro_transitorio(motivo):
                        repetir.append((linha, url, titulo))
                antirobo_seguidos = antirobo_seguidos + 1 if resultado == "erro" and erro_antirobo(motivo) else 0
                if antirobo_seguidos >= LIMITE_ANTIROBO:
                    parou_por_bloqueio = True
                    break  # os que não foram tentados continuam Pendentes
                espera = pausa_entre_videos(self.opcoes.pausa) if n < total - 1 and resultado != "cancelado" else 0
                if espera > 0:
                    log.info("Pausa de %.0f s antes do próximo vídeo", espera)
                    self._esperar(espera, linha, 100 if resultado == "ok" else 0,
                                  f"Pausa de {espera:.0f} s antes do próximo vídeo")

            if parou_por_bloqueio:
                msg = ("O YouTube pediu verificação anti-robô %d vezes seguidas; a lista foi interrompida. "
                       "Espere algumas horas e use Histórico → Retomar."
                       % LIMITE_ANTIROBO)
                if not self.opcoes.cookies_arquivo:
                    msg += " Se continuar, importe os cookies do YouTube (seção Cookies do YouTube)."
                log.warning(msg)
                self.sinais.aviso.emit(msg)
                repetir = []

            if repetir and not self.cancelar.is_set():
                log.warning("Repetindo %d vídeo(s) que deram 403/429, depois de %.0f s",
                            len(repetir), ESPERA_RETENTATIVA_S)
                self._esperar(ESPERA_RETENTATIVA_S, repetir[0][0], 0,
                              f"Aguardando {ESPERA_RETENTATIVA_S:.0f} s para repetir {len(repetir)} vídeo(s) com 403")
                for linha, url, titulo in repetir:
                    resultado = self._repetir_com_alternativas(linha, url, titulo)
                    if resultado == "ok":
                        erros, ok = erros - 1, ok + 1
                    elif resultado == "cancelado":
                        erros, cancelados = erros - 1, cancelados + 1
        finally:
            self.sinais.terminado.emit(ok, erros, cancelados)


class ServicoDownload(QObject):
    progresso = pyqtSignal(int, int, str)
    status = pyqtSignal(int, str, str, str, str)
    terminado = pyqtSignal(int, int, int)
    aviso = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)  # um download por vez
        self._sinais = _SinaisDownload()
        self._sinais.progresso.connect(self.progresso)
        self._sinais.status.connect(self.status)
        self._sinais.terminado.connect(self.terminado)
        self._sinais.aviso.connect(self.aviso)
        self._cancelar = threading.Event()
        self._ocupado = False
        self._sinais.terminado.connect(self._liberar)

    @property
    def ocupado(self) -> bool:
        return self._ocupado

    def _liberar(self, *_args) -> None:
        self._ocupado = False

    def iniciar(self, tarefas: list[tuple[int, str, str]], opcoes: Opcoes) -> None:
        if self._ocupado:
            return
        self._ocupado = True
        self._cancelar = threading.Event()
        self.pool.start(
            _TarefaDownload(tarefas, opcoes, self._sinais, self._cancelar, localizar_ffmpeg())
        )

    def cancelar(self) -> None:
        self._cancelar.set()

    def aguardar(self, ms: int = 10000) -> bool:
        return self.pool.waitForDone(ms)


# ------------------------------------------------------ atualizar yt-dlp
class _SinaisAtualizacao(QObject):
    concluido = pyqtSignal(bool, str)


class _TarefaAtualizacao(QRunnable):
    def __init__(self, sinais: _SinaisAtualizacao) -> None:
        super().__init__()
        self.sinais = sinais

    def run(self) -> None:
        if getattr(sys, "frozen", False):
            self.sinais.concluido.emit(
                False,
                "Esta versão empacotada (.exe) não atualiza sozinha. "
                "Atualize o yt-dlp no ambiente Python e gere o .exe de novo.",
            )
            return
        comando = [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp[default]"]
        log.info("Atualizando yt-dlp: %s", " ".join(comando))
        try:
            r = subprocess.run(comando, capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as exc:
            log.error("Falha ao atualizar yt-dlp: %s", exc)
            self.sinais.concluido.emit(False, f"Não foi possível rodar o pip: {exc}")
            return
        saida = limpar_ansi((r.stdout or "") + (r.stderr or "")).strip()
        log.info("pip (código %s):\n%s", r.returncode, saida)
        if r.returncode == 0:
            self.sinais.concluido.emit(True, "yt-dlp atualizado. Feche e abra o MeuYT para usar a nova versão.")
        else:
            self.sinais.concluido.emit(False, "A atualização falhou. Veja o log.")


class ServicoAtualizacao(QObject):
    concluido = pyqtSignal(bool, str)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self._sinais = _SinaisAtualizacao()
        self._sinais.concluido.connect(self.concluido)

    def atualizar(self) -> None:
        self.pool.start(_TarefaAtualizacao(self._sinais))

    def aguardar(self, ms: int = 10000) -> bool:
        return self.pool.waitForDone(ms)


# ------------------------------------------------------------- extrair áudio
class _SinaisAudio(QObject):
    progresso = pyqtSignal(int, int, str)  # linha, %, texto
    status = pyqtSignal(int, str, str, str, str)  # linha, status, motivo, detalhe, arquivo
    duracao = pyqtSignal(int, int)  # linha, segundos
    terminado = pyqtSignal(int, int, int)  # ok, erros, cancelados


class _TarefaAudio(QRunnable):
    def __init__(self, tarefas, kbps, sinais, cancelar, ffmpeg) -> None:
        super().__init__()
        self.tarefas, self.kbps = tarefas, kbps
        self.sinais, self.cancelar, self.ffmpeg = sinais, cancelar, ffmpeg

    def run(self) -> None:
        ok = erros = cancelados = 0
        try:
            for linha, caminho in self.tarefas:
                entrada = Path(caminho)
                if self.cancelar.is_set():
                    cancelados += 1
                    self.sinais.status.emit(linha, Status.CANCELADO.value, "", "", "")
                    continue
                if not self.ffmpeg:
                    erros += 1
                    self.sinais.status.emit(linha, Status.ERRO.value, "ffmpeg não encontrado",
                                            "Instale o ffmpeg e coloque no PATH.", "")
                    continue
                self.sinais.status.emit(linha, Status.CONVERTENDO.value, "", "", "")
                saida = audio.proxima_saida_audio(entrada)
                log.info("Extraindo áudio de '%s' -> '%s' (MP3 %s kbps)", entrada.name, saida.name, self.kbps)
                try:
                    dur = conversao.duracao_do_arquivo(self.ffmpeg, entrada)
                    if dur:
                        self.sinais.duracao.emit(linha, int(dur))

                    def ao_prog(pct: int, texto: str, _l=linha) -> None:
                        self.sinais.progresso.emit(_l, pct, texto)

                    audio.extrair(entrada, saida, self.kbps, self.ffmpeg, ao_prog,
                                  self.cancelar.is_set, dur)
                except conversao.ConversaoCancelada:
                    cancelados += 1
                    log.warning("Extração cancelada: %s", entrada.name)
                    self.sinais.status.emit(linha, Status.CANCELADO.value, "", "", "")
                except Exception as exc:
                    erros += 1
                    detalhe = limpar_ansi(traceback.format_exc())
                    motivo = audio.classificar_erro_audio(str(exc))
                    log.error("Falha ao extrair áudio de '%s' (%s): %s", entrada.name, motivo, limpar_ansi(str(exc)))
                    self.sinais.status.emit(linha, Status.ERRO.value, motivo,
                                            limpar_ansi(str(exc)) + "\n\n" + detalhe, "")
                else:
                    ok += 1
                    log.info("Áudio extraído: %s", saida)
                    self.sinais.progresso.emit(linha, 100, "")
                    self.sinais.status.emit(linha, Status.CONCLUIDO.value, "", "", str(saida))
        finally:
            self.sinais.terminado.emit(ok, erros, cancelados)


class ServicoAudio(QObject):
    progresso = pyqtSignal(int, int, str)
    status = pyqtSignal(int, str, str, str, str)
    duracao = pyqtSignal(int, int)
    terminado = pyqtSignal(int, int, int)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self._sinais = _SinaisAudio()
        for nome in ("progresso", "status", "duracao", "terminado"):
            getattr(self._sinais, nome).connect(getattr(self, nome))
        self._cancelar = threading.Event()
        self._ocupado = False
        self._sinais.terminado.connect(lambda *_: setattr(self, "_ocupado", False))

    @property
    def ocupado(self) -> bool:
        return self._ocupado

    def iniciar(self, tarefas: list[tuple[int, str]], kbps: int) -> None:
        if self._ocupado:
            return
        self._ocupado = True
        self._cancelar = threading.Event()
        self.pool.start(_TarefaAudio(tarefas, kbps, self._sinais, self._cancelar, exe_ffmpeg()))

    def cancelar(self) -> None:
        self._cancelar.set()

    def aguardar(self, ms: int = 10000) -> bool:
        return self.pool.waitForDone(ms)


# -------------------------------------------------------------- conversão
class _SinaisConversao(QObject):
    progresso = pyqtSignal(int, int, str)  # linha, %, texto
    status = pyqtSignal(int, str, str, str, str)  # linha, status, motivo, detalhe, arquivo
    duracao = pyqtSignal(int, int)  # linha, segundos
    terminado = pyqtSignal(int, int, int)  # ok, erros, cancelados


class _TarefaConversao(QRunnable):
    def __init__(self, tarefas, encoder, qualidade, limite_uso, sinais, cancelar, ffmpeg) -> None:
        super().__init__()
        self.tarefas, self.encoder, self.qualidade = tarefas, encoder, qualidade
        self.limite_uso = limite_uso
        self.sinais, self.cancelar, self.ffmpeg = sinais, cancelar, ffmpeg

    def run(self) -> None:
        ok = erros = cancelados = 0
        try:
            for linha, caminho in self.tarefas:
                entrada = Path(caminho)
                if self.cancelar.is_set():
                    cancelados += 1
                    self.sinais.status.emit(linha, Status.CANCELADO.value, "", "", "")
                    continue
                if not self.ffmpeg:
                    erros += 1
                    self.sinais.status.emit(linha, Status.ERRO.value, "ffmpeg não encontrado",
                                            "Instale o ffmpeg e coloque no PATH.", "")
                    continue
                self.sinais.status.emit(linha, Status.CONVERTENDO.value, "", "", "")
                saida = conversao.proxima_saida(entrada)
                log.info("Convertendo '%s' -> '%s' com %s (qualidade %s, limite de uso %s%%)",
                         entrada.name, saida.name, self.encoder.nome, self.qualidade, self.limite_uso)
                try:
                    dur = conversao.duracao_do_arquivo(self.ffmpeg, entrada)
                    if dur:
                        self.sinais.duracao.emit(linha, int(dur))

                    def ao_prog(pct: int, texto: str, _l=linha) -> None:
                        self.sinais.progresso.emit(_l, pct, texto)

                    audio = conversao.converter(entrada, saida, self.encoder, self.qualidade,
                                                self.ffmpeg, ao_prog, self.cancelar.is_set, dur,
                                                self.limite_uso)
                except conversao.ConversaoCancelada:
                    cancelados += 1
                    log.warning("Conversão cancelada: %s", entrada.name)
                    self.sinais.status.emit(linha, Status.CANCELADO.value, "", "", "")
                except Exception as exc:
                    erros += 1
                    detalhe = limpar_ansi(traceback.format_exc())
                    motivo = conversao.classificar_erro_ffmpeg(str(exc))
                    log.error("Falha ao converter '%s' (%s): %s", entrada.name, motivo, limpar_ansi(str(exc)))
                    self.sinais.status.emit(linha, Status.ERRO.value, motivo,
                                            limpar_ansi(str(exc)) + "\n\n" + detalhe, "")
                else:
                    ok += 1
                    log.info("Convertido (áudio: %s): %s", audio, saida)
                    self.sinais.progresso.emit(linha, 100, "")
                    self.sinais.status.emit(linha, Status.CONCLUIDO.value, "", "", str(saida))
        finally:
            self.sinais.terminado.emit(ok, erros, cancelados)


class ServicoConversao(QObject):
    progresso = pyqtSignal(int, int, str)
    status = pyqtSignal(int, str, str, str, str)
    duracao = pyqtSignal(int, int)
    terminado = pyqtSignal(int, int, int)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self._sinais = _SinaisConversao()
        for nome in ("progresso", "status", "duracao", "terminado"):
            getattr(self._sinais, nome).connect(getattr(self, nome))
        self._cancelar = threading.Event()
        self._ocupado = False
        self._sinais.terminado.connect(lambda *_: setattr(self, "_ocupado", False))

    @property
    def ocupado(self) -> bool:
        return self._ocupado

    def iniciar(self, tarefas: list[tuple[int, str]], encoder, qualidade: int,
                limite_uso: int = 100) -> None:
        if self._ocupado:
            return
        self._ocupado = True
        self._cancelar = threading.Event()
        self.pool.start(_TarefaConversao(tarefas, encoder, qualidade, limite_uso, self._sinais,
                                         self._cancelar, exe_ffmpeg()))

    def cancelar(self) -> None:
        self._cancelar.set()

    def aguardar(self, ms: int = 10000) -> bool:
        return self.pool.waitForDone(ms)


class _SinaisDeteccao(QObject):
    concluido = pyqtSignal(object, object)  # list[Encoder], list[str] (motivos dos descartes)
    falhou = pyqtSignal(str)


class _TarefaDeteccao(QRunnable):
    def __init__(self, sinais: _SinaisDeteccao) -> None:
        super().__init__()
        self.sinais = sinais

    def run(self) -> None:
        ff = exe_ffmpeg()
        if not ff:
            self.sinais.falhou.emit("ffmpeg não encontrado. Instale-o e coloque no PATH.")
            return
        try:
            encoders, motivos = conversao.detectar_com_motivos(ff)
        except Exception as exc:
            log.error("Falha na detecção de GPU: %s", exc)
            log.debug("Traceback:\n%s", traceback.format_exc())
            self.sinais.falhou.emit(f"Falha ao detectar: {exc}")
            return
        log.info("Codificadores disponíveis: %s", ", ".join(e.nome for e in encoders))
        for m in motivos:
            log.warning("Detecção de GPU: %s", m)
        self.sinais.concluido.emit(encoders, motivos)


class ServicoDeteccao(QObject):
    concluido = pyqtSignal(object, object)
    falhou = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self._sinais = _SinaisDeteccao()
        self._sinais.concluido.connect(self.concluido)
        self._sinais.falhou.connect(self.falhou)

    def detectar(self) -> None:
        self.pool.start(_TarefaDeteccao(self._sinais))

    def aguardar(self, ms: int = 30000) -> bool:
        return self.pool.waitForDone(ms)


# ------------------------------------------------- ler codecs dos vídeos
class _SinaisInspecao(QObject):
    info = pyqtSignal(str, object)  # caminho, InfoMidia


class _TarefaInspecao(QRunnable):
    def __init__(self, caminhos: list[str], sinais: _SinaisInspecao, ffmpeg: str | None) -> None:
        super().__init__()
        self.caminhos, self.sinais, self.ffmpeg = caminhos, sinais, ffmpeg

    def run(self) -> None:
        if not self.ffmpeg:
            return
        for c in self.caminhos:
            try:
                self.sinais.info.emit(c, conversao.info_midia(self.ffmpeg, Path(c)))
            except Exception as exc:  # nunca derruba a lista por causa de um arquivo
                log.warning("Não foi possível ler '%s': %s", c, exc)
                self.sinais.info.emit(c, conversao.InfoMidia())


class ServicoInspecao(QObject):
    info = pyqtSignal(str, object)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self._sinais = _SinaisInspecao()
        self._sinais.info.connect(self.info)

    def inspecionar(self, caminhos: list[str]) -> None:
        self.pool.start(_TarefaInspecao(list(caminhos), self._sinais, exe_ffmpeg()))

    def aguardar(self, ms: int = 10000) -> bool:
        return self.pool.waitForDone(ms)

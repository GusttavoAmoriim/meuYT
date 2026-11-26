# Regras e Arquitetura do Projeto

## Visão Geral
- App desktop **MeuYT**: baixa vídeos/playlists (yt-dlp), converte vídeos para MP4 H.264 (ffmpeg, CPU/GPU) e extrai áudio MP3.
- Linguagem: Python 3.11+ com PyQt6. Sistema: Windows (PowerShell / CMD). Interface e textos em português do Brasil.
- Ambiente virtual: exclusivamente `.venv` na raiz.

## Comandos (Windows)
- Criar ambiente: `python -m venv .venv`
- Ativar (PowerShell): `.\.venv\Scripts\Activate.ps1`
- Ativar (CMD): `.venv\Scripts\activate.bat`
- Executar o app: `.\.venv\Scripts\python.exe executar.py` (ou `iniciar.bat`)
- Instalar pacotes: `.\.venv\Scripts\python.exe -m pip install <pacote>` e registrar em `requirements.txt` (ou `requirements-dev.txt`) com versão mínima
- Instalar para desenvolver: `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`
- Rodar testes: `.\.venv\Scripts\python.exe -m pytest tests`
- Gerar o executável: `construir.bat`

## Restrições de Execução e Contexto
- Nunca use comandos Unix (`source`, `bin/activate`, `python3`, `rm -rf`).
- Nunca instale pacotes globalmente.
- Nunca leia, indexe ou altere `.venv/`, `__pycache__/`, `build/`, `dist/` ou arquivos em `data/`.
- Nunca carregue nem imprima arquivos de dados brutos inteiros; nunca grave senhas, tokens ou cookies no log (`relatorio.py`/`logsetup.py` já ocultam).
- Nunca peça nem guarde o conteúdo de `cookies.txt` do usuário; o app usa uma cópia temporária e não altera o original.

## Estrutura do Projeto (pacote `meuyt/`, sem `src/`: não migrar sem o usuário pedir)
- Python puro, sem PyQt6: `dominio.py` (opções, estados, regras), `conversao.py` (ffmpeg, GPU), `audio.py` (MP3), `historico.py` (histórico de playlists), `downloader.py` (yt-dlp), `caminhos.py`.
- Segundo plano: `servicos.py` (QThreadPool + QRunnable com sinais).
- Interface: `app.py` (composição), `janela.py` (Baixar + barra lateral), `aba_conversao.py`, `aba_audio.py`, `modelos.py`, `tema.py` (estilo Katomart).
- `logsetup.py`, `relatorio.py`, `ambiente.py`: log, relatório de erro, versões.
- `recursos/`: ícone (`icone.ico`, `icone.png`).
- `tests/`: pytest + pytest-qt (offscreen); `conftest.py` isola QSettings e dados.

## Padrões de Código
- *Type hints* em todas as assinaturas; `pathlib.Path`; `encoding="utf-8"` ao ler/gravar texto.
- Enums do PyQt6 sempre qualificados (`Qt.AlignmentFlag.AlignCenter`); `app.exec()`.
- Tarefas longas fora da thread da interface; cancelamento cooperativo; nunca mexer em widgets fora da thread da GUI.
- `core`/domínio não importa PyQt6. Funções curtas; lógica separada da interface.
- Todo botão de ação usa `objectName` `primary` (ação) ou `stop` (parar); o QSS fica em `tema.py`.
- Ao mexer na interface, mantenha o estilo Katomart (tokens em `tema.py`).

## Fluxo de Trabalho com IAs
1. Início: leia `AGENTS.md`, `STATUS.md` e a estrutura de `meuyt/` antes de propor ou editar código.
2. Antes de criar múltiplos arquivos: apresente a estrutura e aguarde confirmação (a menos que o usuário já tenha mandado aplicar).
3. Fim: atualize `STATUS.md` e a versão em `meuyt/__init__.py`; rode os testes e diga o que não foi testado no Windows.

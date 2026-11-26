# Status do Projeto

## Objetivo Atual
- Ferramenta pessoal para baixar vídeos/playlists do YouTube, converter vídeos para MP4 H.264 e extrair áudio MP3.

## Concluído
- [x] Aba **Configurações**: salva imediatamente a pasta padrão e informa se a preferência não pôde ser gravada.
- [x] Aba **Baixar**: baixa links diretos em partes paralelas quando o servidor aceita intervalos HTTP; senão, usa o fluxo padrão.
- [x] Aba **Configurações**: define e salva a pasta padrão de downloads, sincronizada com o destino da aba Baixar.
- [x] Aba **Baixar**: links diretos PHP reutilizam os metadados da análise para não repetir a consulta ao servidor.
- [x] Aba **Baixar**: identifica explicitamente HTTP 503 como indisponibilidade temporária do servidor remoto.
- [x] Aba **Baixar**: exibe velocidade, ETA e bytes baixados/tamanho total (quando informado pelo servidor).
- [x] Aba **Baixar**: links PHP diretos usam um identificador curto no nome do arquivo para evitar nomes inválidos no Windows.
- [x] Aba **Baixar**: links diretos PHP com nome real `.mp4` na consulta são normalizados antes do download.
- [x] Aba **Baixar**: barra de progresso total para acompanhar todos os itens selecionados.
- [x] Aba **Baixar**: playlist, histórico/retomada, conexões, pausa, repetição por estratégias, parada por anti-robô, importação de `cookies.txt`.
- [x] Aba **Converter**: CPU/GPU (NVENC detectado na GTX 1650 após atualizar o driver), limite de uso, codecs na tabela.
- [x] Aba **Áudio**: extrai MP3 (128/192/256/320 kbps) ao lado do vídeo; testes com ffmpeg real.
- [x] Tema Katomart (barra lateral, cartões, ícones de linha) e ícone do app (janela, barra de tarefas, `.exe`).
- [x] Projeto ajustado à skill pyqt6-apps-desktop: `AGENTS.md`, `STATUS.md`, `.gitignore`, `README.md`, `.bat` só com `.venv`, Python 3.11+.

## Em Andamento
- [ ] Nada em andamento.

## Não testado no Windows (só no ambiente de desenvolvimento Linux)
- `.bat` (`iniciar`/`construir`/`executar`/`limpar`) após esta versão, e o `.exe` com o ícone.
- Aba Áudio com o ffmpeg do Windows (libmp3lame do build gyan.dev full costuma existir).

## Decisões Técnicas Tomadas
- Estrutura `meuyt/` mantida (sem migrar para `src/`).
- Cookies do navegador removidos: só `cookies.txt` importado (Opera/Chromium trava o arquivo de cookies).
- NVENC exige driver recente; o app explica o motivo quando a GPU é descartada.
- Limite de uso por *duty cycle* (não é teto rígido; o limite de potência é bloqueado em notebooks).

## Próximos Passos
1. Testar a aba Áudio e `construir.bat` no Windows.
2. Opcional: esperar e continuar sozinho após o anti-robô; modo escuro; refazer a aba Converter no layout da Baixar.

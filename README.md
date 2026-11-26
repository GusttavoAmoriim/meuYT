# MeuYT 2.7.0

Baixa vídeos e playlists (yt-dlp), converte vídeos para MP4 H.264 (ffmpeg, com CPU ou GPU) e extrai o áudio de vídeos para MP3. Uso pessoal.

**Requisitos:** Python 3.11 ou mais novo no PATH (python.org, marcando "Add python.exe to PATH"), **ffmpeg** no PATH
(ou `ffmpeg.exe` + `ffprobe.exe` numa pasta `ffmpeg` ao lado do programa) e **deno** no PATH (o YouTube exige resolver
um desafio de JavaScript).

## Ordem dos arquivos .bat

| Ordem | Arquivo | Quando usar |
|---|---|---|
| 1 | `iniciar.bat` | **Uso diário.** Na primeira vez cria o `.venv` e instala tudo; depois só abre o app (sem janela preta). Todos os `.bat` usam só o `.venv`. |
| 2 | `construir.bat` | Só se quiser o `.exe`. Apaga o executável antigo, gera um novo e roda um autoteste. Rode de novo sempre que mudar o código. |
| 3 | `executar.bat` | Abre o `.exe` gerado (ou o app pelo Python, se não houver `.exe`). Se o app fechar com erro, abre a pasta de logs. |
| 4 | `limpar.bat` | Quando quiser liberar espaço: apaga logs ou logs + preferências + histórico de downloads. |

Resumo: **`iniciar.bat` é o que basta.** Os outros três são opcionais.

## Aba Baixar
Cole o link, **Analisar**, marque os itens e **Baixar selecionados**. Formato MP4 (qualidade escolhida) ou só áudio MP3.
Playlists vão para uma subpasta com o nome da playlist (se a pasta escolhida já tem esse nome, o app não cria outra
igual dentro dela). Barra de progresso por item, **Cancelar** e erros explicados na coluna Status (duplo clique mostra o detalhe).

### Retomar uma playlist (desligou o notebook no meio?)
- O app grava um **histórico** de cada playlist: o estado de cada vídeo (Pendente, Concluído, Erro) é salvo a cada mudança.
- **Opção 1:** cole o mesmo link, **Analisar**. O app confere a pasta, marca como **Concluído** o que já está lá e deixa
  marcado só o que falta. Depois, **Baixar selecionados**.
- **Opção 2:** botão **Histórico…**, escolha a playlist e **Retomar**. Não precisa do link nem da pasta; o download dos que faltam começa na hora.
- **Marcar só os que faltam** refaz a marcação a qualquer momento.
- Vale o que está no disco: se você apagou um vídeo, ele volta a ser baixado. O vídeo que estava no meio continua do
  arquivo `.part` (não apague os `.part`).
### Velocidade e bloqueios do YouTube
- **Conexões (1–8, padrão 4):** baixa vários pedaços ao mesmo tempo. Acelera os formatos HLS (como o 1080p Premium, que vem em
  centenas de pedaços). Se o YouTube começar a recusar, baixe para 1 ou 2.
- **Pausa entre vídeos:** sem pausa, curta (3–8 s, padrão) ou longa (20–40 s, para listas grandes). Evita o 403 e a verificação anti-robô.
- **Repetição automática:** vídeos que deram 403 ou 429 são tentados de novo no fim da lista, depois de 45 s. A cada
  tentativa o app **troca de estratégia** (espera 10 s entre elas) e para no primeiro que funcionar:
  1. H.264 em vez de AV1; 2. vídeo em HLS (m3u8); 3. outro cliente do YouTube (web_safari).
  O log diz qual estratégia funcionou (`Funcionou com a estratégia N`). Os demais erros (privado, removido…) não são repetidos.
- **Verificação anti-robô** ("Sign in to confirm you're not a bot"): o YouTube marcou a sua conexão como suspeita. Insistir
  piora, então depois de **3 erros anti-robô seguidos** o app **interrompe a lista** e avisa. Os vídeos não tentados continuam
  Pendentes. Espere algumas horas e use **Histórico → Retomar**. Use a pausa longa em listas grandes.
- **Cookies do YouTube** (opcional): usa o seu login para passar da verificação anti-robô. Exporte só os cookies do youtube.com com uma
  extensão do navegador (ex.: "Get cookies.txt LOCALLY") e clique em **🍪 Importar cookies.txt…**. O arquivo dá acesso à sua conta: não o
  compartilhe e apague-o depois. O yt-dlp avisa que downloads automáticos com a conta Google podem gerar restrições nela; prefira uma conta
  secundária. O MeuYT usa uma cópia temporária e não altera o original. **Remover** deixa de usar os cookies.
- Quer menos peso e mais velocidade? Use **Qualidade: 720p**.

- O arquivo `downloads.txt` (botão **Abrir diário** no Histórico) tem uma linha por evento: INICIADO, CONCLUIDO, ERRO, CANCELADO.

## Aba Converter
- Equivale a: `ffmpeg -i "arq" -c:v libx264 -crf 22 -preset veryfast -pix_fmt yuv420p -c:a copy -movflags +faststart "arq_1.mp4"`
- O resultado fica **na pasta do original**, com final `_1` (se existir, `_2`, `_3`…). O original não é alterado.
- Adicione pelo botão ou **arrastando** os arquivos. A tabela mostra o **codec/resolução/áudio originais** e o que será gerado.
- **Detectar GPU:** procura NVIDIA (NVENC, uma entrada por placa), Intel (Quick Sync) e AMD (AMF) e **testa cada uma de
  verdade**; só aparece o que funciona. Quando uma placa é descartada, o app mostra **o motivo** (driver antigo, ffmpeg sem NVENC, placa não encontrada…), também gravado no log. Escolha o codificador no menu. Arquivos de GPU costumam sair maiores que os da CPU.
- **Limite de uso (10–100 %, padrão 50 %):** o app pausa e retoma o ffmpeg entre etapas, então a **média** de uso da
  GPU/CPU fica no valor escolhido. **O uso alterna entre rajadas de 100 % e pausas; não é um teto rígido.**
  Quanto menor o limite, mais demora. Para um teto de hardware use o limite de potência da placa
  (`nvidia-smi -pl <watts>` ou MSI Afterburner). O ffmpeg também roda com prioridade abaixo do normal.
- Barra de progresso por vídeo (velocidade e tempo restante) e barra do total.
- Se o MP4 não aceitar copiar o áudio original, o app repete com AAC 192k e registra no log.

## Aba Áudio
- Extrai o áudio de vídeos para **MP3** (`ffmpeg -i "video" -vn -map 0:a:0 -c:a libmp3lame -b:a 192k "video.mp3"`).
- Adicione pelo botão ou **arrastando** os vídeos. Qualidade do MP3: 128, 192 (padrão), 256 ou 320 kbps.
- O MP3 fica **na pasta do vídeo**, com o mesmo nome (`.mp3`). Se já existir, ganha final `_1`, `_2`… O vídeo não é alterado.
- Barra de progresso por arquivo e do total, **Cancelar** (apaga o MP3 incompleto). Vídeo sem faixa de áudio dá o erro "O vídeo não tem faixa de áudio".

## Onde ficam os dados
| O quê | Onde |
|---|---|
| Logs | `%APPDATA%\MeuApps\MeuYT\logs\` (`meuyt.log` com rotação de 1 MB x 5, `faulthandler.log`, `autoteste.txt`) |
| Histórico de downloads | `%APPDATA%\MeuApps\MeuYT\historico\` (um `.json` por playlist e o diário `downloads.txt`) |
| Preferências | Registro: `HKCU\Software\MeuApps\MeuYT` |
| Downloads | Pasta escolhida na janela (padrão `Downloads\MeuYT`) |

O botão **Abrir pasta de logs** abre a pasta de logs. **Desinstalar (apagar a pasta do programa ou o `.venv`) não apaga
os dados acima**: use o `limpar.bat`. Ele **nunca** apaga o programa, o `.venv`, seus vídeos baixados ou convertidos.
O log não grava tokens, cookies nem senhas (são ocultados).

## Quando der erro
- A coluna **Status** mostra o motivo curto; duplo clique abre o detalhe completo.
- **Copiar relatório de erro** copia versões, itens com erro e as últimas linhas do log (dados sensíveis ocultados).
- Erros 403 ou "não identificado" costumam sumir com **Atualizar yt-dlp** (reabra o app depois).

## Testes e o .exe
`.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` e `.venv\Scripts\python.exe -m pytest tests` (offscreen, sem internet; os testes de áudio usam o ffmpeg do PATH e são pulados se ele não tiver libmp3lame).
O .exe não atualiza o yt-dlp sozinho: atualize no `.venv` (`pip install -U "yt-dlp[default]"`) e rode `construir.bat`.

## Estrutura
`meuyt/dominio.py`, `conversao.py`, `audio.py` e `historico.py` são Python puro (sem Qt). `servicos.py` roda as tarefas em segundo plano;
`janela.py`, `aba_conversao.py`, `aba_audio.py`, `modelos.py` e `tema.py` são a interface. Regras para IAs em `AGENTS.md`; estado do projeto em `STATUS.md`.

Use apenas conteúdo que você tem direito de baixar. Licença do projeto: GPL-3.0 (por causa do PyQt6).

## Ícone e visual

O ícone fica em `meuyt/recursos/` (`icone.ico` para o executável e `icone.png` para a janela e a barra lateral). Para trocar, substitua os dois arquivos e rode `construir.bat` de novo. O visual segue o estilo Katomart (claro, vermelho coral, barra lateral).

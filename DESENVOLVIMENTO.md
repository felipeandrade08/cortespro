# CortesPro (uso pessoal)

Baixa vídeos/lives, acha os melhores momentos sozinho, corta na vertical (1080×1920) com webcam enquadrada e legenda automática em português. Roda 100% no seu PC, sem mensalidade.

## Para o cliente: instalador

O cliente só baixa e abre o **`CortesPro-Setup-<versão>.exe`**:

- não pede administrador e instala em `%LOCALAPPDATA%\Programs\CortesPro`;
- Python, ffmpeg e todas as bibliotecas já vão dentro. Ele não precisa instalar mais nada;
- cria atalho na área de trabalho e no menu Iniciar, e tem a opção "Abrir junto com o Windows" pro Monitor 24/7;
- o app abre no navegador e fica no ícone ao lado do relógio, com as opções Abrir, Pasta de cortes e Fechar;
- clicar no atalho com o app já aberto só abre a tela, sem abrir um segundo app;
- reinstalar uma versão nova atualiza o app e mantém os cortes e as configurações;
- o desinstalador aparece em "Aplicativos instalados" e não apaga os cortes do cliente.

Logs ficam em `%APPDATA%\CortesPro\logs\cortespro.log`.

### Gerar uma versão nova do instalador

1. Mude a versão em `core/__init__.py`.
2. Num Linux (ou WSL), rode: `bash instalador/gerar_instalador.sh`
3. Sai em `instalador/saida/CortesPro-Setup-<versão>.exe`. O script também confere se nenhuma DLL ficou faltando.

## Como rodar em modo desenvolvimento (Windows)

1. Extraia a pasta em **`C:\CortesPro`**. Não use `Program Files`, porque o Windows bloqueia gravação lá.
2. Dê dois cliques em **`iniciar.bat`**. Na primeira vez ele faz o seguinte, sozinho:
   - procura um Python 64 bits, de 3.10 a 3.13. Se não achar, instala o Python 3.12 só pro seu usuário, sem mexer em outros Pythons;
   - baixa o ffmpeg pra dentro da pasta do app;
   - instala as dependências. Isso leva alguns minutos.
3. O navegador abre em `http://127.0.0.1:8765`.

Os arquivos ficam em `C:\Users\<você>\CortesPro\Downloads` e `...\Cortes`.
Pra usar outro disco (ex: `D:`), crie um `config.json` ao lado do `app.py`:

```json
{ "base_dir": "D:/CortesPro", "whisper_model": "small" }
```

## Fluxo

1. **Baixar Vídeo**: cole o link (YouTube, TikTok, Instagram, Twitch VOD, Kick). O arquivo sai em MP4 H.264, sem metadados.
2. **Gerar Cortes**: escolha o vídeo e clique em *Analisar*. O app acha os picos de áudio (gritos, risadas, hype) e ajusta o início e o fim nas pausas de fala. Dá pra conferir cada trecho no ▶, ajustar os tempos e colocar um título.
3. Escolha o layout e clique em *Gerar*. Os cortes entram numa fila e vão pra pasta **Cortes**.

| Layout | Quando usar |
|---|---|
| Tela dividida | Live de jogo com webcam. A webcam é achada pelo rosto, ou você escolhe o canto. |
| Fundo desfocado | Qualquer vídeo horizontal, sem cortar nada da imagem. |
| Recorte vertical | Vlog/IRL com a pessoa no centro. |

## Novidades da 1.1

- **Curadoria lendo a fala**: além de áudio e chat, o app transcreve e avalia o que foi dito. Os modos são:
  - Rápido: só áudio e chat;
  - Híbrido: lê os trechos promissores e amostras da live (recomendado);
  - Completo: lê a live inteira.

  Tem o campo "O que procurar" pras suas prioridades, e cada momento mostra a frase que justifica o corte.
- **IA local opcional (Ollama)**: com o Ollama (ollama.com) instalado e um modelo (ex: `ollama pull gemma3:12b`), uma IA local lê a transcrição, escolhe os momentos e sugere títulos. Toda frase que a IA cita é conferida contra a transcrição: se a IA inventar, o momento é descartado. Sem o Ollama, o app usa a análise de texto própria.
- **Tela de revisão** (Meus Cortes → Revisar): ajuste início e fim (±15 s), toque a seleção, corrija o texto da legenda, mude o título e regere só aquele corte.
- **Legenda e Marca**:
  - 7 fontes livres (Bangers, Anton, Archivo Black, Luckiest Guy, Montserrat, Poppins, Bebas Neue);
  - estilos destaque, clássico e palavra por vez;
  - cor, tamanho, contorno, posição e palavras por vez;
  - prévia real;
  - logo PNG com canto, tamanho e opacidade.
- **Layouts novos**:
  - **React** segue o rosto de quem aparece, cena a cena;
  - **Podcast** mostra o plano aberto em cima e o close em quem está falando embaixo (pelo movimento da boca).

  A detecção de rosto agora usa o YuNet (rede neural leve, MIT).
- **Volume padrão das redes**: -14 LUFS em duas passadas.
- **Render na placa de vídeo**: NVIDIA (NVENC), AMD (AMF) e Intel (QuickSync), com a CPU de reserva.
- **Galeria**: selecionar, exportar pra pasta Exportados, apagar e atalhos pras redes.
- **Interface em português e inglês** (botão PT/EN).
- **Atualização assinada (Ed25519)**: veja "Publicar uma atualização".

## Publicar uma versão (automático)

O robô **Publicar versão** (GitHub Actions) gera o instalador, assina a atualização e cria o Release sozinho.

**Uma vez só:** cadastre a chave de atualização como segredo do repositório.

1. Abra o arquivo `cortespro-chave-privada-atualizacao.pem` no Bloco de Notas e copie tudo, incluindo as linhas `-----BEGIN` e `-----END`.
2. No GitHub, vá em **Settings → Secrets and variables → Actions → New repository secret**.
3. Em **Name**, coloque `CORTESPRO_CHAVE_PRIVADA`. Em **Secret**, cole o conteúdo. Depois clique em **Add secret**.

**A cada versão:**

1. Mude a versão em `core/__init__.py` (ex: `"1.4.0"`).
2. Escreva as novidades em `instalador/notas/1.4.0.md`. A primeira linha que começa com `- ` vira o aviso de atualização dentro do app.
3. Envie pro `main`. **O robô dispara sozinho** quando a versão muda. Também dá pra disparar na mão em **Actions → Publicar versão → Run workflow**.
4. Em uns 10 minutos o Release sai com o `CortesPro-Setup.exe`, o `atualizacao.json` e o `atualizacao.json.sig`. O link `.../releases/latest/download/CortesPro-Setup.exe` já entrega a versão nova, e os apps instalados recebem o aviso.

Se a versão já tiver sido publicada, o robô só avisa e não faz nada.

## Publicar uma atualização (manual)

1. Gere o instalador novo (`bash instalador/gerar_instalador.sh`).
2. Rode o comando:
   `python ferramentas/publicar_atualizacao.py instalador/saida/CortesPro-Setup-X.Y.Z.exe https://SEUSITE/CortesPro-Setup-X.Y.Z.exe --chave cortespro-chave-privada-atualizacao.pem --notas "o que mudou"`
3. Suba o `.exe`, o `atualizacao.json` e o `atualizacao.json.sig` no site.
4. Coloque o endereço do `atualizacao.json` em `UPDATE_URL` (core/update.py) antes de gerar a versão que vai pros clientes.

A **chave privada** nunca vai pro site nem pro código. Sem ela, ninguém consegue publicar atualização pros seus clientes. Se você perder a chave, os apps já instalados não aceitam mais atualizações.

## Chat como detector de momentos 💬

O chat costuma acertar mais que o áudio: quando o lance é bom, chove KKKK, KEKW, POG, CLIPA, MDS e 😂.
O CortesPro mede três coisas no chat:

- quantas **pessoas diferentes** reagiram (vale mais que uma pessoa sozinha spammando);
- a **velocidade** das mensagens;
- as **reações de hype**.

Como o chat reage uns segundos depois do lance, ele compensa esse atraso. Depois junta o chat (60%) com o áudio (40%).

Cada momento encontrado mostra o motivo, por exemplo: `🔊 pico de áudio +18 dB · 💬 170 msgs (516/min) · KKKK×41 CLIPA×27`.

De onde vem o chat:

| Situação | Como |
|---|---|
| Monitor 24/7 (Twitch) | Grava o chat ao vivo sozinho, sem login |
| Monitor 24/7 (Kick / YouTube) | Grava ao vivo pelo chat público |
| Download de VOD da Twitch/YouTube | Baixa o chat junto (opção "💬 Baixar junto") |
| Vídeo que você já tem | Em *Gerar Cortes*, clique em "enviar chat": aceita TwitchDownloader `.json`, chat-downloader, yt-dlp `live_chat.json` ou texto `[0:12:34] nome: msg` |

Sem chat, ele continua funcionando só com o áudio, como antes.

## Monitor de Lives 24/7

1. Abra a aba **Monitor de Lives** e clique em **Adicionar criador**. Pode colar só o nome (`gaules`) ou o link (`twitch.tv/gaules`, `youtube.com/@canal`, `kick.com/canal`).
2. Configure o tamanho do bloco, quantos cortes por bloco, o layout e a legenda.
3. Ligue a chave **Monitoramento 24/7** e deixe o app aberto.

Como funciona:
- A cada 1 min (configurável) o app checa quem está ao vivo.
- Quando alguém entra ao vivo, ele grava **sem recodificar**, então quase não usa CPU, e salva em `CortesPro\Lives\<criador>\`.
- Quando um bloco fecha, os picos são detectados e os cortes saem em `CortesPro\Cortes\<criador>\`.
- Se a Twitch derrubar o link no meio da live, ele reconecta sozinho. Ele também percebe quando a live acabou e não regrava o final repetido.
- No modo **só cortes** (padrão), o bloco bruto é apagado depois de cortado. Uma live de 1080p ocupa uns 3 GB por hora.
- Se o disco ficar com menos de 5 GB livres, ele para de gravar.
- **⏹ Parar** fecha o bloco atual e corta o que já foi gravado.
- O chat é gravado junto (`chat_ao_vivo.jsonl`) e dividido por bloco, pra pontuar os cortes.

Dica: pra não perder lives, configure o Windows pra **não suspender** (Configurações → Energia → Suspensão: Nunca).

## Desempenho

- **GPU NVIDIA**: o render usa NVENC automaticamente (aparece "⚡ GPU NVIDIA ativa" no menu).
- **Legenda**: o Whisper baixa o modelo (~500 MB no "small") no primeiro uso. Na CPU, cada corte de 30 s leva uns 10–30 s pra legendar.
  Se a legenda vier ruim, troque pra `"medium"` no config.json. Se estiver lento, use `"base"`.
- Lives de várias horas são analisadas em streaming, sem encher a RAM.

## Testes

```
.venv\Scripts\python tests\test_e2e.py
```

Esse comando gera uma live falsa e testa análise, os 3 layouts, a conversão pra H.264 e a remoção de metadados.

```
.venv\Scripts\python tests\test_monitor.py
```

Esse simula uma live HLS de verdade (com chat) e testa gravação em blocos, auto-corte, detecção do fim e o botão parar. Leva uns 6 minutos.

```
.venv\Scripts\python tests\test_chat.py
```

Esse testa a leitura do chat da Twitch e da Kick, a gravação ao vivo e se o chat escolhe o momento certo.

## Estrutura

```
app.py              servidor local + API
core/downloader.py  yt-dlp + limpeza ffmpeg
core/highlights.py  detecção de picos pelo áudio
core/facecam.py     detecção da webcam
core/subtitles.py   Whisper + legenda estilo TikTok (.ass)
core/render.py      layouts e render em uma passada do ffmpeg
core/jobs.py        fila em segundo plano
core/monitor.py     monitor 24/7: detecção, gravação em blocos, auto-corte
core/chat.py        chat ao vivo (Twitch IRC, Kick, YouTube), import de chat e pontuação
static/index.html   interface
```

## Próximas fases (ideias)

- Pontuar os picos também pelo chat (mensagens/min), não só pelo áudio.
- Publicação pelas APIs oficiais (YouTube Data API, TikTok Content Posting, Instagram Graph).

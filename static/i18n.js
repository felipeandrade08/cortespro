// Interface em inglês: traduz textos, placeholders e dicas da tela, inclusive o que aparece depois
// (fila de tarefas, cards do monitor). Português é o idioma original da interface.
(function () {
  const EN = {
    "(corrija o texto; o tempo de cada frase é mantido)": "(fix the text; each line keeps its timing)",
    "(opcional: o que você mais quer ver nos cortes)": "(optional: what you most want in the clips)",
    "A prévia usa o mesmo motor do corte final.": "The preview uses the same engine as the final clip.",
    "Prévia com um quadro do vídeo escolhido em Gerar Cortes.": "Preview using a frame of the video picked in Make Clips.",
    "Abrir pasta Cortes": "Open Clips folder", "Abrir pasta Downloads": "Open Downloads folder",
    "Abrir pasta Exportados": "Open Exported folder", "Alta": "High", "Apagar selecionados": "Delete selected",
    "Atividade em tempo real": "Live activity", "Ativo": "On", "Automática (pelo layout)": "Automatic (by layout)",
    "Baixar": "Download", "Baixar Mídia": "Download Media", "Baixar Vídeo": "Download Video",
    "Baixar vídeo ou áudio": "Download video or audio", "Bloco de gravação (min)": "Recording block (min)",
    "Canal ou link (ex: gaules, twitch.tv/gaules, youtube.com/@canal, kick.com/canal)": "Channel or link (e.g. gaules, twitch.tv/gaules, youtube.com/@channel, kick.com/channel)",
    "Cancelar": "Cancel", "Canto": "Corner", "Canto inferior direito": "Bottom right corner",
    "Canto inferior esquerdo": "Bottom left corner", "Canto superior direito": "Top right corner",
    "Canto superior esquerdo": "Top left corner", "Chat do VOD (Twitch/YouTube)": "VOD chat (Twitch/YouTube)",
    "Clássico: frase inteira": "Classic: whole line", "Colar": "Paste", "Com legenda": "With captions",
    "Como analisar": "How to analyze", "Completo: lê a live inteira": "Full: reads the whole stream",
    "Confira no ▶, ajuste o tempo e dê um título se quiser": "Check with ▶, adjust timing and add a title if you like",
    "Contorno": "Outline", "Cor da palavra falada": "Spoken word color", "Cor do texto": "Text color",
    "Cortes": "Clips", "Cortes por bloco": "Clips per block", "Cortes prontos": "Finished clips",
    "Destaque: a palavra falada cresce": "Highlight: spoken word pops", "Detectar (rosto)": "Detect (face)",
    "Detectar automático (rosto)": "Auto-detect (face)", "Duração do corte (seg)": "Clip length (sec)",
    "Duração por corte (seg)": "Length per clip (sec)", "Em cima": "Top", "Embaixo": "Bottom",
    "Encontrar os melhores momentos": "Find the best moments", "Escolha um vídeo da pasta Downloads": "Pick a video from the Downloads folder",
    "Estilo": "Style", "Exportar selecionados": "Export selected", "Fechar": "Close", "Fechar CortesPro": "Quit CortesPro",
    "Fila de tarefas": "Task queue", "Fim": "End", "Fonte": "Font",
    "Formato do corte vertical (1080×1920)": "Vertical clip format (1080×1920)", "Fundo desfocado": "Blurred background",
    "Gameplay em cima / webcam embaixo": "Gameplay on top / webcam below", "Gerar Cortes": "Make Clips",
    "Gerar cortes selecionados": "Render selected clips",
    "Grava e corta sozinho assim que seus criadores entram ao vivo (Twitch, YouTube, Kick). Deixe o app aberto.": "Records and clips automatically as soon as your creators go live (Twitch, YouTube, Kick). Keep the app open.",
    "Híbrido: também lê a fala (recomendado)": "Hybrid: also reads the speech (recommended)",
    "IA local não encontrada. O CortesPro usa a análise de texto própria dele. Para ativar a IA, instale o": "Local AI not found. CortesPro uses its own text analysis. To enable AI, install",
    "Imagem (PNG com fundo transparente fica melhor)": "Image (transparent PNG works best)",
    "Inf. direito": "Bottom right", "Inf. esquerdo": "Bottom left", "Inferior direito": "Bottom right",
    "Inferior esquerdo": "Bottom left", "Início": "Start", "Legenda": "Captions",
    "Legenda automática (Whisper)": "Auto captions (Whisper)", "Legenda e Marca": "Captions & Brand",
    "Ligar ou pausar o monitoramento": "Turn monitoring on or off",
    "Link do YouTube, TikTok, Instagram, Twitch ou Kick": "YouTube, TikTok, Instagram, Twitch or Kick link",
    "Logo do canal": "Channel logo",
    "Manter a gravação bruta (ocupa muito disco; desmarcado = só cortes)": "Keep the raw recording (uses lots of disk; unchecked = clips only)",
    "Meus Cortes": "My Clips", "Momentos encontrados": "Moments found", "Monitor de Lives": "Live Monitor",
    "Monitoramento 24/7": "24/7 Monitoring", "Máxima": "Maximum", "No meio": "Middle", "Nome de exibição": "Display name",
    "Novo criador": "New creator", "Não": "No", "O que procurar": "What to look for", "Opacidade": "Opacity",
    "Os picos vêm do áudio e do chat": "Peaks come from audio and chat", "Palavras por vez": "Words at a time",
    "Pausado": "Paused", "Plano aberto em cima e close em quem está falando embaixo": "Wide shot on top, close-up of the speaker below",
    "Plataforma": "Platform", "Podcast: close em quem fala": "Podcast: close-up on speaker", "Posição": "Position",
    "Posição da webcam no corte": "Webcam position in the clip", "Postar:": "Post:", "Prévia": "Preview",
    "Qualidade": "Quality", "Quantidade de cortes": "Number of clips", "React: segue o rosto": "React: follows the face",
    "Recorte vertical": "Vertical crop", "Regerar este corte": "Re-render this clip", "Remover logo": "Remove logo",
    "Render na CPU": "Rendering on CPU", "Render na GPU NVIDIA": "Rendering on NVIDIA GPU", "Resolução máxima": "Max resolution",
    "Revisar corte": "Review clip", "Rápida": "Fast", "Rápido: áudio e chat": "Quick: audio and chat",
    "Sai limpo, sem metadados, em H.264": "Clean output, no metadata, H.264", "Salvar": "Save",
    "Salvar como padrão": "Save as default", "Segue o rosto de quem aparece, cena a cena": "Follows whoever is on screen, scene by scene",
    "Selecionar todos": "Select all", "Sem legenda": "No captions", "Sup. direito": "Top right", "Sup. esquerdo": "Top left",
    "Superior direito": "Top right", "Superior esquerdo": "Top left", "Só áudio MP3": "Audio only MP3",
    "Só áudio e chat. Leva segundos.": "Audio and chat only. Takes seconds.", "Tamanho": "Size",
    "Também lê a fala dos trechos promissores e de amostras da live.": "Also reads the speech of promising parts and samples of the stream.",
    "Tela dividida (webcam)": "Split screen (webcam)", "Tipo": "Type",
    "Transcreve a live inteira. Mais lento, não perde nada.": "Transcribes the whole stream. Slower, misses nothing.",
    "Tudo em MAIÚSCULAS": "ALL CAPS", "Título no topo": "Top title", "Uma palavra por vez": "One word at a time",
    "Vale pros cortes manuais e pros do Monitor 24/7.": "Applies to manual clips and 24/7 Monitor clips.",
    "Vídeo MP4": "MP4 video", "Vídeo base": "Source video", "Webcam em cima / gameplay embaixo": "Webcam on top / gameplay below",
    "Webcam na live": "Webcam in the stream", "Webcam no corte": "Webcam in the clip", "a cada 2 min": "every 2 min",
    "a cada 5 min": "every 5 min", "checar a cada 1 min": "check every 1 min", "e um modelo (ex:": "and a model (e.g.",
    "ex: piadas, jogadas, treta, quando falar do dragão": "e.g. jokes, plays, drama, when the dragon comes up",
    "opcional": "optional", "ou envie do PC": "or upload from PC", "↻ Verificar agora": "↻ Check now",
    "▶ Tocar seleção": "▶ Play selection", "💬 Baixar junto": "💬 Download too",
    "💬 Gravar o chat e usar pra achar os picos": "💬 Record chat and use it to find peaks",
    // conteúdo que aparece durante o uso
    "Nada rodando.": "Nothing running.", "na fila": "queued", "rodando": "running", "concluído": "done", "erro": "error",
    "Offline": "Offline", "Desativado": "Disabled", "● GRAVANDO": "● RECORDING", "Adicionar criador": "Add creator",
    "Twitch, YouTube ou Kick": "Twitch, YouTube or Kick", "Revisar": "Review", "Apagar": "Delete", "Parar": "Stop",
    "Downloads": "Downloads", "Atualizar": "Refresh", "Sem legenda neste corte.": "No captions in this clip.",
    "Nenhum corte ainda. Gere cortes na aba Gerar Cortes ou ligue o Monitor 24/7.": "No clips yet. Make clips in the Make Clips tab or turn on the 24/7 Monitor.",
    "Chat encontrado": "Chat found", "Estúdio de Cortes": "Clip Studio",
    "Sem chat pra este vídeo (só áudio). Tem o chat salvo?": "No chat for this video (audio only). Have the chat saved?",
    "enviar chat": "upload chat", "(TwitchDownloader, chat-downloader ou texto [0:12:34] nome: msg)": "(TwitchDownloader, chat-downloader or text [0:12:34] name: msg)",
    ": os picos vão usar áudio + reações do chat.": ": peaks will use audio + chat reactions.",
    "🧠 IA local ativa:": "🧠 Local AI active:",
    "Ela lê a fala, sugere um título e mostra a frase que justifica cada corte.": "It reads the speech, suggests a title and shows the line behind each clip.",
    "🧠 O Ollama está aberto, mas ainda": "🧠 Ollama is open, but it still has", "não tem nenhum modelo de IA": "no AI model",
    ". Baixe um (só uma vez):": ". Download one (just once):",
    "Leve (Gemma 3 4B, ~3 GB)": "Light (Gemma 3 4B, ~3 GB)", "Melhor (Gemma 3 12B, ~8 GB)": "Best (Gemma 3 12B, ~8 GB)",
    "IA local desligada: o CortesPro usa a análise de texto própria. Pra ligar a IA, instale e abra o": "Local AI is off: CortesPro uses its own text analysis. To turn AI on, install and open",
    "e volte aqui (": "and come back (", "verificar de novo": "check again",
    ". Ela lê a fala, sugere um título e mostra a frase que justifica cada corte.": ". It reads the speech, suggests a title and shows the line behind each clip.",
    "Webcam não encontrada, usando fundo desfocado": "Webcam not found, using blurred background",
    "Ajustando o volume pro padrão das redes (-14 LUFS)…": "Normalizing volume to the social media standard (-14 LUFS)…",
    "Gerando legenda com IA… (no 1º uso baixa o modelo, ~500 MB, só uma vez)": "Generating AI captions… (first use downloads the model, ~500 MB, once)", "-- selecione --": "-- select --", "Sem atividade ainda.": "No activity yet.",
    "Pronto!": "Done!", "Aguardando…": "Waiting…", "Corte pronto!": "Clip ready!", "Renderizando…": "Rendering…",
    "Procurando a webcam…": "Looking for the webcam…", "Analisando rostos e cenas…": "Analyzing faces and scenes…",
    "Uma versão nova do CortesPro está disponível": "A new version of CortesPro is available",
    "Baixar atualização": "Download update", "Depois": "Later",
    // avisos
    "Escolha um vídeo primeiro": "Pick a video first",
    "Estilo salvo. Os próximos cortes já saem assim.": "Style saved. Your next clips will use it.",
    "Informe o canal": "Enter the channel", "O corte precisa ter pelo menos 3 segundos.": "A clip must be at least 3 seconds long.",
    "O vídeo original deste corte não existe mais (foi apagado ou era um bloco do monitor no modo \"só cortes\"). Dá pra apagar ou exportar, mas não regerar.":
      "The source video of this clip no longer exists (it was deleted, or it was a monitor block in \"clips only\" mode). You can delete or export it, but not re-render it.",
    "Selecione os cortes primeiro.": "Select clips first.", "Apagar este corte?": "Delete this clip?",
    "Parar a gravação? O bloco atual será fechado e cortado.": "Stop recording? The current block will be closed and clipped.",
    "Remover este criador?": "Remove this creator?", "Verificar atualizações": "Check for updates",
    "Atualizações automáticas ainda não foram configuradas nesta versão.": "Automatic updates are not set up in this version yet.",
    "Você já está na versão mais nova.": "You already have the latest version.",
    "Baixar e instalar a atualização agora? O CortesPro vai fechar e o instalador vai abrir.": "Download and install the update now? CortesPro will close and the installer will open.",
    "Atualização do CortesPro": "CortesPro update",
    "Edição automática": "Automatic editing", "Avisos no celular": "Phone alerts", "Avisar no celular": "Alert on phone",
    "Avisar no celular quando ficar pronto": "Alert on phone when ready", "Mandar nos avisos": "Send to alerts", "Gancho: melhor momento nos 3 primeiros segundos": "Hook: best moment in the first 3 seconds",
    "Zoom de impacto no momento alto": "Impact zoom on the peak", "Emojis automáticos": "Automatic emojis", "Tirar pausas longas": "Remove long pauses",
    "Mandar no Telegram quando ficar pronto": "Send to Telegram when ready", "Modelo de marca": "Brand preset",
    "Criador da live (crédito nas legendas das redes)": "Stream creator (credited in social captions)", "detectado no download": "detected on download",
    "Novo modelo": "New preset", "Salvar modelo": "Save preset", "@ do canal (marca d'água)": "Channel @ (watermark)",
    "Hashtags fixas (em todas as legendas das redes)": "Fixed hashtags (in every social caption)",
    "Um modelo por canal: cada um tem legenda, logo e @ próprios. O selecionado é o padrão dos cortes.": "One preset per channel: each has its own captions, logo and @. The selected one is the default for clips.",
    "Redes sociais": "Social networks", "Legendas": "Captions", "Legendas e postagem": "Captions & posting", "Copiar": "Copy",
    "Baixar vídeo": "Download video", "Postar": "Post", "Postar no YouTube agora": "Post to YouTube now", "Agendar": "Schedule",
    "Mandar no Telegram": "Send to Telegram", "Painel": "Dashboard", "Painel de resultados": "Results dashboard",
    "cortes nos últimos 7 dias": "clips in the last 7 days", "cortes no total": "clips in total", "postagens": "posts", "views no YouTube": "YouTube views",
    "Cortes por dia": "Clips per day", "Mais vistos no YouTube": "Most viewed on YouTube", "Por criador": "By creator",
    "Gancho nos 3 primeiros segundos": "Hook in the first 3 seconds", "Zoom de impacto": "Impact zoom", "Mandar no Telegram": "Send to Telegram",
    "usa o @ do modelo de marca": "uses the brand preset @", "usa o do modelo": "uses the preset's", "Baixar Vídeo": "Download Video", "Galeria": "Gallery",
    "Monitor": "Monitor", "Mais opções": "More options", "Seções": "Sections",
    "Usar no celular": "Use on phone",
    "Controle o CortesPro pelo celular: escolha vídeos, gere cortes e baixe direto no celular pra postar. O trabalho pesado continua no PC, que precisa ficar ligado com o CortesPro aberto.": "Control CortesPro from your phone: pick videos, make clips and download them straight to your phone to post. The heavy work stays on the PC, which must stay on with CortesPro open.",
    "Permitir acesso pelo celular nesta rede Wi-Fi": "Allow phone access on this Wi-Fi network",
    "Conecte o celular no": "Connect the phone to the", "mesmo Wi-Fi": "same Wi-Fi", "do PC.": "as the PC.",
    "Abra a câmera e aponte pro QR code.": "Open the camera and point it at the QR code.",
    "Pra virar app: no menu do navegador, toque em": "To make it an app: in the browser menu, tap", "Adicionar à tela inicial": "Add to Home screen",
    "Ou digite no celular:": "Or type on the phone:", "Se o Windows perguntar sobre o firewall, clique em": "If Windows asks about the firewall, click",
    "Permitir": "Allow", "(redes privadas).": "(private networks).",
    "Desconectar todos os celulares (gerar novo código)": "Disconnect all phones (new code)",
    "Não encontrei a rede Wi-Fi deste PC. Confira se ele está conectado a um roteador.": "Could not find this PC's Wi-Fi network. Check that it is connected to a router.",
    "Os celulares já conectados vão precisar escanear o QR code de novo. Continuar?": "Phones already connected will need to scan the QR code again. Continue?", "Abrir em": "Open in", "Janela": "Window", "Navegador": "Browser",
    "Janela própria, sem barra de endereço (recomendado)": "Its own window, no address bar (recommended)",
    "No seu navegador padrão": "In your default browser",
    "Da próxima vez o CortesPro abre numa janela própria.": "Next time CortesPro opens in its own window.",
    "Da próxima vez o CortesPro abre no seu navegador.": "Next time CortesPro opens in your browser.",
    "Fechar o CortesPro? Cortes em andamento serão interrompidos.": "Quit CortesPro? Clips in progress will be stopped.",
    "Tem live sendo gravada agora. Fechar mesmo assim? O bloco atual será salvo.": "A live stream is being recorded. Quit anyway? The current block will be saved.",
    "O Monitor 24/7 está ligado e para de funcionar se você fechar. Fechar mesmo assim?": "The 24/7 Monitor is on and stops if you quit. Quit anyway?",
  };
  const PATTERNS = [
    [/^(\d+) criadores?$/, (m) => `${m[1]} creator${m[1] === "1" ? "" : "s"}`],
    [/^([\d.]+) GB livres · (.*)$/, (m) => `${m[1]} GB free · ${m[2]}`],
    [/^(\d+) selecionado\(s\)$/, (m) => `${m[1]} selected`],
    [/^duração ([\d.]+) s$/, (m) => `length ${m[1]} s`],
    [/^Renderizando… (\d+)%$/, (m) => `Rendering… ${m[1]}%`],
    [/^Download: (.*)$/, (m) => `Download: ${m[1]}`], [/^Análise: (.*)$/, (m) => `Analysis: ${m[1]}`],
    [/^Corte: (.*)$/, (m) => `Clip: ${m[1]}`], [/^Auto-corte: (.*)$/, (m) => `Auto-clip: ${m[1]}`],
    [/^Pronto: (\d+) momentos(.*)$/, (m) => `Done: ${m[1]} moments${m[2].replace("IA", "AI")}`],
    [/^Blocos ([\d.]+)min · (\d+) cortes \((\d+)s\) · (só cortes|mantém bruto)(.*)$/,
      (m) => `Blocks ${m[1]}min · ${m[2]} clips (${m[3]}s) · ${m[4] === "só cortes" ? "clips only" : "keeps raw"}${m[5]}`],
    [/^(\d+) corte\(s\) copiado\(s\) para a pasta Exportados\.$/, (m) => `${m[1]} clip(s) copied to the Exported folder.`],
    [/^Apagar (\d+) corte\(s\)\? Os exportados não são apagados\.$/, (m) => `Delete ${m[1]} clip(s)? Exported copies are kept.`],
    [/^Não deu pra verificar: (.*)$/s, (m) => `Could not check: ${m[1]}`],
    [/^Erro: (.*)$/s, (m) => `Error: ${m[1]}`],
    [/^Transcrevendo a fala… (.*)$/, (m) => `Transcribing speech… ${m[1]}`],
    [/^Analisando áudio… (.*)$/, (m) => `Analyzing audio… ${m[1]}`],
  ];
  let lang = "pt";
  try { lang = localStorage.getItem("cortespro_lang") || "pt"; } catch (e) {}
  const tr = (s) => {
    if (lang !== "en" || !s) return s;
    const k = s.trim();
    if (EN[k]) return s.replace(k, EN[k]);
    for (const [re, f] of PATTERNS) { const m = k.match(re); if (m) return s.replace(k, f(m)); }
    return s;
  };
  window.t = tr;
  const _alert = window.alert.bind(window), _confirm = window.confirm.bind(window);
  window.alert = (m) => _alert(tr(String(m)));
  window.confirm = (m) => _confirm(tr(String(m)));
  window.currentLang = () => lang;
  const ATTRS = ["placeholder", "title", "aria-label"];
  function walk(root) {
    if (lang !== "en") return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      if (n.parentElement && n.parentElement.closest("script,style,.log,.notr")) continue;
      const v = tr(n.nodeValue);
      if (v !== n.nodeValue) n.nodeValue = v;
    }
    (root.querySelectorAll ? root.querySelectorAll("*") : []).forEach((el) => {
      ATTRS.forEach((a) => { const v = el.getAttribute(a); if (v) { const x = tr(v); if (x !== v) el.setAttribute(a, x); } });
    });
  }
  window.setLang = (l) => { try { localStorage.setItem("cortespro_lang", l); } catch (e) {} location.reload(); };
  document.addEventListener("DOMContentLoaded", () => {
    document.documentElement.lang = lang === "en" ? "en" : "pt-BR";
    walk(document.body);
    if (lang === "en") {
      new MutationObserver((ms) => ms.forEach((m) => {
        m.addedNodes.forEach((n) => (n.nodeType === 3 ? (n.nodeValue = tr(n.nodeValue)) : n.nodeType === 1 && walk(n)));
        if (m.type === "characterData") { const v = tr(m.target.nodeValue); if (v !== m.target.nodeValue) m.target.nodeValue = v; }
      })).observe(document.body, { childList: true, subtree: true, characterData: true });
    }
    document.querySelectorAll("[data-lang]").forEach((b) => b.classList.toggle("on", b.dataset.lang === lang));
  });
})();

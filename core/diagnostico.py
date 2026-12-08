"""Erros em português claro + relatório de erro pra mandar pro suporte.

- explain(e): transforma a exceção numa mensagem que o cliente entende e numa dica do que fazer.
- Os últimos erros ficam guardados (com o traceback) pro relatório.
- report(): texto com versão, PC, configuração (sem senhas/tokens) e o fim do log.
"""
from __future__ import annotations

import collections
import platform
import re
import subprocess
import sys
import time
import traceback
import urllib.parse
from pathlib import Path

from . import __version__, config

REPO = "felipeandrade08/cortespro"
RECENT: collections.deque = collections.deque(maxlen=20)

# (padrão no texto do erro, mensagem, dica)
RULES = [
    (r"No space left|Errno 28|espaço insuficiente|There is not enough space",
     "O disco ficou cheio.", "Libere espaço ou troque a pasta do CortesPro pra outro disco. Vídeos de live ocupam bastante."),
    (r"Sign in to confirm|confirm you.re not a bot|HTTP Error 403|429: Too Many",
     "O YouTube bloqueou o download por enquanto.", "Espere alguns minutos e tente de novo. Se continuar, atualize o CortesPro: o baixador é atualizado com frequência."),
    (r"Private video|members-only|This video is private|join this channel",
     "Esse vídeo é privado ou só pra membros.", "Use um vídeo público, ou baixe o arquivo e escolha ele no CortesPro."),
    (r"Video unavailable|has been removed|not available in your country|This live event will begin",
     "Esse vídeo não está disponível.", "Confira se o link abre no navegador. Lives que ainda não começaram não dá pra baixar."),
    (r"Unsupported URL|is not a valid URL|no suitable extractor",
     "Esse link não é de um vídeo que o CortesPro consegue baixar.", "Cole o link direto do vídeo (YouTube, Twitch, Kick, TikTok…)."),
    (r"getaddrinfo|Name or service not known|Temporary failure in name|Network is unreachable|No route to host|"
     r"timed out|Connection refused|Connection reset|RemoteDisconnected|URLError",
     "Sem conexão com a internet (ou o site não respondeu).", "Confira sua internet e tente de novo."),
    (r"CUDA out of memory|out of memory|cudaErrorMemory|CUBLAS_STATUS_ALLOC",
     "A placa de vídeo ficou sem memória.", "Feche jogos e outros programas pesados. O CortesPro tenta de novo pelo processador."),
    (r"MemoryError|Unable to allocate|bad_alloc",
     "O PC ficou sem memória RAM.", "Feche outros programas, ou use vídeos menores e qualidade rápida."),
    (r"PermissionError|Permission denied|Acesso negado|being used by another process|WinError 32",
     "O Windows não deixou mexer num arquivo.", "Feche o vídeo em outros programas (player, editor) e tente de novo."),
    (r"ffmpeg não encontrado|ffprobe não encontrado",
     "Falta o ffmpeg (o motor de vídeo).", "Reinstale o CortesPro pelo instalador: ele já traz o ffmpeg."),
    (r"Invalid data found|moov atom not found|corrompido|End of file|Error opening input",
     "O arquivo de vídeo está corrompido ou incompleto.", "Baixe o vídeo de novo. Se foi gravação de live, ela pode ter sido interrompida."),
    (r"No such file or directory|FileNotFoundError|cannot find the file|WinError 2|WinError 3",
     "Um arquivo não foi encontrado (foi movido ou apagado).", "Confira se o vídeo ainda está na pasta e tente de novo."),
]


def explain(e: BaseException | str) -> dict:
    text = e if isinstance(e, str) else f"{type(e).__name__}: {e}"
    for pat, msg, hint in RULES:
        if re.search(pat, text, re.I):
            return {"message": msg, "hint": hint, "raw": text[:400]}
    first = (str(e) if not isinstance(e, str) else e).strip().splitlines()
    msg = first[0][:200] if first and first[0] else type(e).__name__
    return {"message": msg, "hint": "Se continuar acontecendo, mande o relatório de erro (botão Relatório) pra gente olhar.",
            "raw": text[:400]}


def record(label: str, e: BaseException) -> dict:
    info = explain(e)
    RECENT.append({"when": time.strftime("%d/%m %H:%M:%S"), "label": label, **info,
                   "trace": "".join(traceback.format_exception(type(e), e, e.__traceback__))[-4000:]})
    return info


# ---------------------------------------------------------------- relatório

SECRET_KEYS = re.compile(r"token|secret|webhook|refresh|senha|password|key|topic|chat_id|client_id|sugestao", re.I)
SECRET_TEXT = [
    (re.compile(r"\b\d{6,}:[\w-]{30,}\b"), "<token-telegram>"),
    (re.compile(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\S+"), "<webhook-discord>"),
    (re.compile(r"\b1//[\w-]{20,}"), "<token-google>"),
    (re.compile(r"ya29\.[\w.-]+"), "<token-google>"),
    (re.compile(r"([?&](?:t|token|key|code|state)=)[^&\s\"']+"), r"\1<oculto>"),
    (re.compile(r"cortespro-[a-z0-9]{8,}"), "<canal-ntfy>"),
]


def redact(text: str) -> str:
    for rx, rep in SECRET_TEXT:
        text = rx.sub(rep, text)
    home = str(Path.home())
    return text.replace(home, "~") if home and len(home) > 3 else text


def _clean_cfg(obj, depth=0):
    if isinstance(obj, dict):
        return {k: ("<oculto>" if SECRET_KEYS.search(k) and v else _clean_cfg(v, depth + 1)) for k, v in obj.items()
                if k not in ("hw_aplicado",)}
    if isinstance(obj, list):
        return [_clean_cfg(v, depth + 1) for v in obj[:10]]
    return obj


def log_file() -> Path:
    return config.user_data_dir() / "logs" / "cortespro.log"


def log_tail(lines: int = 150) -> str:
    f = log_file()
    if not f.exists():
        return "(sem log)"
    with f.open("rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - 200_000))
        data = fh.read().decode("utf-8", "replace")
    return "\n".join(data.splitlines()[-lines:])


def _ffmpeg_version() -> str:
    try:
        out = subprocess.run([config.ffmpeg_bin(), "-version"], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=10).stdout
        return out.splitlines()[0][:80]
    except Exception as e:
        return f"indisponível ({str(e)[:60]})"


def report() -> str:
    import json

    from . import hardware
    try:
        hw = hardware.detect()
        rec = hardware.recommend(hw)
        vram = f" ({hw['vram_gb']} GB)" if hw["vram_gb"] else ""
        hw_txt = (f"{hw['os']} · {hw['cores']} núcleos · {hw['ram_gb']} GB RAM · GPU: {hw['gpu'] or 'nenhuma'}{vram}"
                  f" · render: {rec['encoder_name']} · Whisper na placa: {'sim' if hardware.cuda_ok() else 'não'}")
    except Exception as e:
        hw_txt = f"não deu pra detectar ({e})"
    cfg = _clean_cfg(config.load())
    errs = "\n\n".join(f"[{x['when']}] {x['label']}\n{x['message']}\n{x['trace']}" for x in list(RECENT)[-5:]) or "(nenhum nesta sessão)"
    txt = f"""=== Relatório do CortesPro ===
Versão: {__version__}
Sistema: {platform.platform()} · Python {sys.version.split()[0]}
PC: {hw_txt}
ffmpeg: {_ffmpeg_version()}
Gerado em: {time.strftime('%d/%m/%Y %H:%M:%S')}

--- Últimos erros ---
{errs}

--- Configuração (sem senhas) ---
{json.dumps(cfg, ensure_ascii=False, indent=1)[:3000]}

--- Fim do log ---
{log_tail()}
"""
    return redact(txt)


def issue_url(summary: str = "") -> str:
    last = RECENT[-1] if RECENT else None
    title = f"Erro: {last['message'][:80]}" if last else "Problema no CortesPro"
    body = (f"**O que eu estava fazendo:**\n(conte aqui)\n\n**Versão:** {__version__} · {platform.platform()}\n"
            + (f"**Erro:** {redact(last['raw'])[:400]}\n" if last else "")
            + "\n**Relatório completo:** (o CortesPro já copiou. Cole aqui embaixo com Ctrl+V)\n\n")
    return f"https://github.com/{REPO}/issues/new?" + urllib.parse.urlencode({"title": title, "body": body})

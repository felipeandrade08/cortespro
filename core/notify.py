"""Avisos no Telegram: o corte pronto chega no celular, com a legenda e as hashtags.

Configuração (uma vez):
1. No Telegram, fale com o @BotFather, mande /newbot e copie o código (token) do robô.
2. Cole o token no CortesPro. O app mostra um link: toque nele e em "Iniciar" (Start).
3. Pronto: o CortesPro descobre o seu chat sozinho e passa a mandar os cortes.
"""
from __future__ import annotations

import json
import mimetypes
import threading
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import config

API = "https://api.telegram.org"
MAX_VIDEO = 49 * 1024 * 1024  # limite de envio de arquivo pra robôs do Telegram (50 MB)
_lock = threading.Lock()


def settings() -> dict:
    t = config.load().get("telegram") or {}
    return {"token": t.get("token", ""), "chat_id": t.get("chat_id"), "enabled": t.get("enabled", True),
            "platform": t.get("platform", "tiktok"), "bot": t.get("bot", ""), "send_video": t.get("send_video", True)}


def _save(**kw) -> dict:
    cfg = config.load()
    cfg["telegram"] = {**settings(), **kw}
    config.save(cfg)
    return settings()


def _call(method: str, token: str | None = None, data: dict | None = None, timeout: int = 20) -> dict:
    token = token or settings()["token"]
    body = urllib.parse.urlencode(data or {}).encode() if data else None
    with urllib.request.urlopen(f"{API}/bot{token}/{method}", data=body, timeout=timeout) as r:
        res = json.loads(r.read())
    if not res.get("ok"):
        raise RuntimeError(res.get("description", "erro do Telegram"))
    return res["result"]


def connect(token: str) -> dict:
    """Confere o token e devolve o link pro usuário tocar em Iniciar."""
    token = token.strip()
    try:
        me = _call("getMe", token)
    except Exception as e:
        raise ValueError(f"Token não aceito pelo Telegram ({str(e)[:80]}). Copie de novo o código do @BotFather.")
    _save(token=token, bot=me.get("username", ""), chat_id=None, enabled=True)
    return status()


def find_chat() -> int | None:
    """Procura quem tocou em Iniciar no robô e guarda o chat."""
    st = settings()
    if not st["token"]:
        return None
    for up in reversed(_call("getUpdates", data={"timeout": 0, "allowed_updates": json.dumps(["message"])})):
        msg = up.get("message") or {}
        if msg.get("chat", {}).get("id"):
            chat_id = msg["chat"]["id"]
            _save(chat_id=chat_id)
            send_text("✅ CortesPro conectado! Os cortes prontos vão chegar aqui, com legenda e hashtags.")
            return chat_id
    return None


def status() -> dict:
    st = settings()
    return {"configured": bool(st["token"]), "connected": bool(st["chat_id"]), "enabled": st["enabled"],
            "bot": st["bot"], "link": f"https://t.me/{st['bot']}?start=cortespro" if st["bot"] else None,
            "platform": st["platform"], "send_video": st["send_video"]}


def send_text(text: str) -> None:
    st = settings()
    _call("sendMessage", data={"chat_id": st["chat_id"], "text": text[:4096], "disable_web_page_preview": "true"})


def _multipart(fields: dict, file_field: str, path: Path) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{path.name}"\r\n'
                 f"Content-Type: {ctype}\r\n\r\n".encode())
    parts.append(path.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def send_video(path: Path, caption: str) -> None:
    st = settings()
    body, ctype = _multipart({"chat_id": st["chat_id"], "caption": caption[:1024], "supports_streaming": "true"},
                             "video", path)
    req = urllib.request.Request(f"{API}/bot{st['token']}/sendVideo", data=body, headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=300) as r:
        res = json.loads(r.read())
    if not res.get("ok"):
        raise RuntimeError(res.get("description", "erro ao enviar vídeo"))


def caption_for(clip: Path) -> str:
    from . import render
    rec = render.recipe(clip) or {}
    soc = (rec.get("social") or {}).get(settings()["platform"]) or {}
    head = f"✂️ Corte pronto: {clip.stem}"
    if soc.get("title") and settings()["platform"] == "shorts":
        return f"{head}\n\n{soc['title']}\n\n{soc.get('caption', '')}"
    return f"{head}\n\n{soc.get('caption', '')}".strip()


def clip_ready(clip: str | Path) -> bool:
    """Manda o corte pro Telegram (se configurado). Nunca derruba o corte se der erro."""
    st = settings()
    if not (st["token"] and st["chat_id"] and st["enabled"]):
        return False
    clip = Path(clip)
    try:
        with _lock:  # um envio por vez
            cap = caption_for(clip)
            if st["send_video"] and clip.stat().st_size <= MAX_VIDEO:
                send_video(clip, cap)
            else:
                send_text(cap + f"\n\n(arquivo com {clip.stat().st_size / 1e6:.0f} MB: grande demais pro Telegram; "
                                "está na pasta Cortes do PC e no CortesPro Mobile)")
        return True
    except Exception as e:
        print(f"[telegram] não deu pra enviar {clip.name}: {e}", flush=True)
        return False


def disable() -> dict:
    _save(enabled=False)
    return status()


def configure(**kw) -> dict:
    allowed = {k: v for k, v in kw.items() if k in ("enabled", "platform", "send_video")}
    _save(**allowed)
    return status()

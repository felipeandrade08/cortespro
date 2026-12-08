"""Avisos no celular quando um corte fica pronto, com a legenda e as hashtags.

Três canais, todos opcionais (o corte é mandado pra cada um que estiver ligado):
- ntfy: app grátis de notificações (Android/iPhone), sem conta. Basta assinar um canal com nome secreto.
- Discord: um webhook num canal seu. Vai o vídeo junto (até 10 MB).
- Telegram: um robô criado no @BotFather. Vai o vídeo junto (até 50 MB).

Telegram, configuração (uma vez):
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
NTFY = "https://ntfy.sh"
UA = "CortesPro (https://github.com/felipeandrade08/cortespro)"
MAX_DISCORD = 10 * 1024 * 1024 - 64 * 1024  # limite de anexo do Discord sem Nitro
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


def platform() -> str:
    """Rede cuja legenda vai junto no aviso (vale pra todos os canais)."""
    cfg = config.load()
    return (cfg.get("avisos") or {}).get("platform") or settings()["platform"]


def caption_for(clip: Path, head: bool = True) -> str:
    from . import render
    rec = render.recipe(clip) or {}
    net = platform()
    soc = (rec.get("social") or {}).get(net) or {}
    head = f"✂️ Corte pronto: {clip.stem}" if head else ""
    if soc.get("title") and net == "shorts":
        return f"{head}\n\n{soc['title']}\n\n{soc.get('caption', '')}"
    return f"{head}\n\n{soc.get('caption', '')}".strip()


def _telegram_ready(clip: Path) -> bool:
    st = settings()
    if not (st["token"] and st["chat_id"] and st["enabled"]):
        return False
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


# ---------------- ntfy ----------------
def ntfy_settings() -> dict:
    n = config.load().get("ntfy") or {}
    return {"topic": n.get("topic", ""), "server": (n.get("server") or NTFY).rstrip("/"), "enabled": n.get("enabled", True)}


def new_topic() -> str:
    """Nome de canal difícil de adivinhar (no ntfy.sh, quem sabe o nome lê as mensagens)."""
    import secrets
    return "cortespro-" + secrets.token_urlsafe(9).replace("_", "x").replace("-", "y").lower()


def _suggested() -> str:
    """Sugestão fixa (não muda a cada vez que a tela abre, senão não bate com o que a pessoa assinou)."""
    cfg = config.load()
    if not cfg.get("ntfy_sugestao"):
        cfg["ntfy_sugestao"] = new_topic()
        config.save(cfg)
    return cfg["ntfy_sugestao"]


def ntfy_connect(topic: str, server: str = "") -> dict:
    import re
    topic = topic.strip().rsplit("/", 1)[-1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", topic):
        raise ValueError("Nome do canal inválido: use de 6 a 64 letras, números, - ou _ (sem espaço).")
    server = (server or NTFY).strip().rstrip("/")
    if not re.match(r"https?://", server):
        raise ValueError("Endereço do servidor ntfy inválido.")
    cfg = config.load()
    cfg["ntfy"] = {"topic": topic, "server": server, "enabled": True}
    config.save(cfg)
    ntfy_send("CortesPro conectado", "✅ Os cortes prontos vão chegar aqui, com legenda e hashtags.", tags=["white_check_mark"])
    return status_all()


def _open_url() -> str | None:
    """Link que abre o CortesPro Mobile ao tocar no aviso (só funciona na mesma Wi-Fi do PC)."""
    try:
        from . import remoto
        if remoto.settings().get("enabled") and remoto.lan_ip():
            return f"http://{remoto.lan_ip()}:{remoto.PORT}/m/#cortes"
    except Exception:
        pass
    return None


def ntfy_send(title: str, message: str, tags: list | None = None) -> None:
    st = ntfy_settings()
    body = {"topic": st["topic"], "title": title[:200], "message": message[:3900], "tags": tags or ["scissors"]}
    if _open_url():
        body["click"] = _open_url()
    req = urllib.request.Request(st["server"], data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def _ntfy_ready(clip: Path) -> bool:
    st = ntfy_settings()
    if not (st["topic"] and st["enabled"]):
        return False
    try:
        ntfy_send(f"✂️ Corte pronto: {clip.stem}"[:200], caption_for(clip, head=False) or "Abra o CortesPro pra ver.")
        return True
    except Exception as e:
        print(f"[ntfy] não deu pra avisar {clip.name}: {e}", flush=True)
        return False


# ---------------- Discord ----------------
def discord_settings() -> dict:
    d = config.load().get("discord") or {}
    return {"webhook": d.get("webhook", ""), "enabled": d.get("enabled", True), "send_video": d.get("send_video", True),
            "channel": d.get("channel", "")}


def _discord_post(webhook: str, content: str, video: Path | None = None) -> dict:
    payload = json.dumps({"content": content[:2000], "username": "CortesPro", "allowed_mentions": {"parse": []}})
    url = webhook + ("&" if "?" in webhook else "?") + "wait=true"
    if video:
        body, ctype = _multipart({"payload_json": payload}, "files[0]", video)
    else:
        body, ctype = payload.encode(), "application/json"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read() or b"{}")


def discord_connect(webhook: str) -> dict:
    import re
    webhook = webhook.strip()
    if not re.fullmatch(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+", webhook) \
            and not webhook.startswith(DISCORD_TEST_PREFIX):
        raise ValueError("Esse não parece um link de webhook do Discord. Ele começa com https://discord.com/api/webhooks/…")
    try:
        req = urllib.request.Request(webhook, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            info = json.loads(r.read() or b"{}")
    except Exception as e:
        raise ValueError(f"O Discord não aceitou esse webhook ({str(e)[:80]}). Copie o link de novo.")
    cfg = config.load()
    cfg["discord"] = {"webhook": webhook, "enabled": True, "send_video": True, "channel": info.get("name", "")}
    config.save(cfg)
    _discord_post(webhook, "✅ CortesPro conectado! Os cortes prontos vão chegar aqui, com legenda e hashtags.")
    return status_all()


DISCORD_TEST_PREFIX = "http://127.0.0.1:"  # só pros testes automáticos


def _discord_ready(clip: Path) -> bool:
    st = discord_settings()
    if not (st["webhook"] and st["enabled"]):
        return False
    try:
        with _lock:
            cap = caption_for(clip)
            if st["send_video"] and clip.stat().st_size <= MAX_DISCORD:
                _discord_post(st["webhook"], cap, clip)
            else:
                _discord_post(st["webhook"], cap + f"\n\n(vídeo com {clip.stat().st_size / 1e6:.0f} MB: grande demais pro Discord; "
                                                   "está na pasta Cortes do PC e no CortesPro Mobile)")
        return True
    except Exception as e:
        print(f"[discord] não deu pra enviar {clip.name}: {e}", flush=True)
        return False


# ---------------- todos os canais ----------------
def status_all() -> dict:
    n, d = ntfy_settings(), discord_settings()
    return {"platform": platform(), "telegram": status(),
            "ntfy": {"connected": bool(n["topic"]), "enabled": n["enabled"], "topic": n["topic"], "server": n["server"],
                     "suggested": _suggested()},
            "discord": {"connected": bool(d["webhook"]), "enabled": d["enabled"], "send_video": d["send_video"], "channel": d["channel"]}}


def any_connected() -> bool:
    st = status_all()
    return st["telegram"]["connected"] or st["ntfy"]["connected"] or st["discord"]["connected"]


def set_option(channel: str, **kw) -> dict:
    cfg = config.load()
    if channel == "avisos":
        if kw.get("platform") in ("tiktok", "reels", "shorts", "facebook"):
            cfg["avisos"] = {**(cfg.get("avisos") or {}), "platform": kw["platform"]}
    elif channel in ("ntfy", "discord"):
        keys = ("enabled",) if channel == "ntfy" else ("enabled", "send_video")
        cfg[channel] = {**(cfg.get(channel) or {}), **{k: bool(v) for k, v in kw.items() if k in keys}}
    config.save(cfg)
    return status_all()


def disconnect(channel: str) -> dict:
    cfg = config.load()
    cfg.pop(channel if channel in ("telegram", "ntfy", "discord") else "_", None)
    config.save(cfg)
    return status_all()


def test(channel: str) -> None:
    msg = "👋 Teste do CortesPro: está tudo certo por aqui!"
    if channel == "ntfy":
        ntfy_send("Teste do CortesPro", msg, tags=["wave"])
    elif channel == "discord":
        _discord_post(discord_settings()["webhook"], msg)
    else:
        send_text(msg)


def clip_ready(clip: str | Path) -> bool:
    """Avisa em todos os canais ligados. Nunca derruba o corte se der erro."""
    clip = Path(clip)
    sent = [f(clip) for f in (_ntfy_ready, _discord_ready, _telegram_ready)]
    return any(sent)


def disable() -> dict:
    _save(enabled=False)
    return status()


def configure(**kw) -> dict:
    allowed = {k: v for k, v in kw.items() if k in ("enabled", "platform", "send_video")}
    _save(**allowed)
    return status()

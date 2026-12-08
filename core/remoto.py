"""Usar o CortesPro pelo celular, na mesma rede Wi-Fi.

O app continua rodando no PC (é lá que estão os vídeos, a placa de vídeo e a IA); o celular abre a
interface pela rede local. Fica DESLIGADO por padrão. Quando ligado:
- sobe um segundo servidor na porta 8766, visível na rede local;
- só entra quem tiver o código secreto (vai embutido no QR code); o celular guarda um cookie;
- "Gerar novo código" desconecta todos os celulares já pareados.
"""
from __future__ import annotations

import io
import secrets
import socket
import threading

from . import config

PORT = 8766
_server = None
_thread: threading.Thread | None = None


def settings() -> dict:
    r = config.load().get("remote") or {}
    if not r.get("token"):
        r["token"] = secrets.token_urlsafe(18)
        cfg = config.load()
        cfg["remote"] = {**r, "enabled": r.get("enabled", False)}
        config.save(cfg)
    return {"enabled": bool(r.get("enabled")), "token": r["token"]}


def lan_ip() -> str | None:
    """IP do PC na rede local (o que o celular usa pra chegar nele)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.0.1", 9))  # não envia nada; só escolhe a placa de rede da rede local
        ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None
    finally:
        s.close()


def url() -> str | None:
    ip = lan_ip()
    return f"http://{ip}:{PORT}/m/?t={settings()['token']}" if ip else None


def qr_svg(text: str) -> str:
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathFillImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def start(app) -> None:
    global _server, _thread
    if running():
        return
    import uvicorn
    _server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=PORT, log_level="warning", log_config=None))
    _thread = threading.Thread(target=_server.run, daemon=True)
    _thread.start()


def stop() -> None:
    global _server, _thread
    if _server is not None:
        _server.should_exit = True
    if _thread is not None:
        _thread.join(timeout=5)
    _server = _thread = None


def set_enabled(app, on: bool) -> None:
    cfg = config.load()
    st = settings()
    cfg["remote"] = {"enabled": bool(on), "token": st["token"]}
    config.save(cfg)
    start(app) if on else stop()


def new_token() -> None:
    cfg = config.load()
    cfg["remote"] = {"enabled": settings()["enabled"], "token": secrets.token_urlsafe(18)}
    config.save(cfg)


def token_ok(value: str | None) -> bool:
    return bool(value) and secrets.compare_digest(value, settings()["token"])

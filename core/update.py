"""Atualização do app com assinatura digital (Ed25519).

Como funciona
1. Você publica, num endereço fixo (ex: seu site), dois arquivos:
     atualizacao.json      {"version": "1.1.0", "url": "https://.../CortesPro-Setup-1.1.0.exe",
                            "sha256": "...", "notes": "o que mudou"}
     atualizacao.json.sig  assinatura do .json feita com a SUA chave privada
   (o script ferramentas/publicar_atualizacao.py gera os dois).
2. O app baixa o .json, confere a assinatura com a chave pública que vem dentro dele e compara a versão.
3. Só depois que o usuário confirma, ele baixa o instalador, confere o SHA-256 e abre o instalador.
Se a assinatura ou o hash não baterem, nada é instalado.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import __version__, config

PUBKEY_FILE = Path(__file__).resolve().parent / "update_pubkey.txt"
# Endereço do atualizacao.json (Releases do repositório felipeandrade08/cortespro (precisa ser público)).
# O GitHub redireciona "latest/download" pro arquivo da versão mais recente.
UPDATE_URL = os.environ.get(
    "CORTESPRO_UPDATE_URL",
    "https://github.com/felipeandrade08/cortespro/releases/latest/download/atualizacao.json")
_state: dict = {"checking": False, "available": None, "error": None, "checked_at": None, "download": None}


def _ver(v: str) -> tuple:
    out = []
    for p in v.strip().lstrip("v").split("."):
        num = "".join(c for c in p if c.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out + [0] * (3 - len(out)))


def verify(manifest: bytes, signature_b64: str) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBKEY_FILE.read_text().strip()))
        key.verify(base64.b64decode(signature_b64.strip()), manifest)
        return True
    except (InvalidSignature, ValueError, OSError):
        return False


def _url() -> str:
    return config.load().get("update_url") or UPDATE_URL


def _get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"CortesPro/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check() -> dict:
    """Confere se há versão nova (não baixa nada grande)."""
    url = _url()
    if not url:
        _state.update(error=None, available=None, checked_at=time.time())
        return status()
    _state["checking"] = True
    try:
        manifest = _get(url)
        sig = _get(url + ".sig").decode()
        if not verify(manifest, sig):
            raise ValueError("assinatura inválida: a atualização foi ignorada por segurança")
        info = json.loads(manifest)
        newer = _ver(info["version"]) > _ver(__version__)
        _state.update(available=info if newer else None, error=None)
    except Exception as e:
        _state.update(error=str(e)[:160])
    finally:
        _state.update(checking=False, checked_at=time.time())
    return status()


def status() -> dict:
    return {"current": __version__, "configured": bool(_url()), **{k: v for k, v in _state.items()}}


def check_in_background(every_hours: float = 12) -> None:
    def loop():
        time.sleep(20)
        while True:
            check()
            time.sleep(every_hours * 3600)
    if _url():
        threading.Thread(target=loop, daemon=True).start()


def download_and_install(progress=None) -> str:
    """Baixa o instalador da versão nova, confere o hash e abre o instalador (Windows)."""
    info = _state.get("available")
    if not info:
        raise RuntimeError("Nenhuma atualização disponível")
    dst = config.work_dir() / Path(info["url"]).name
    req = urllib.request.Request(info["url"], headers={"User-Agent": f"CortesPro/{__version__}"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=60) as r, dst.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total * 95, f"Baixando atualização… {done / total * 100:.0f}%")
    if h.hexdigest().lower() != info["sha256"].lower():
        dst.unlink(missing_ok=True)
        raise RuntimeError("O arquivo baixado não confere com a assinatura. Atualização cancelada.")
    if progress:
        progress(100, "Abrindo o instalador…")
    if sys.platform == "win32":
        subprocess.Popen([str(dst)], close_fds=True)  # o instalador fecha o app aberto e atualiza
    return str(dst)

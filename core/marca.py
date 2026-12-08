"""Modelos de marca: vários estilos salvos (ex: um por canal de cortes), cada um com
legenda (fonte, cores, posição…), logo e @ próprios. Um deles é o "ativo" (padrão dos cortes).
"""
from __future__ import annotations

import re
from pathlib import Path

from . import config, subtitles

DEFAULT = "Padrão"


def _slug(name: str) -> str:
    return re.sub(r"[^\w-]+", "_", name, flags=re.UNICODE).strip("_")[:40] or "modelo"


def _load(cfg: dict | None = None) -> tuple[dict, str]:
    cfg = cfg or config.load()
    presets = cfg.get("brand_presets")
    if not presets:  # versão antiga: estilo e logo soltos viram o modelo "Padrão"
        presets = {DEFAULT: {"style": subtitles.style_from(cfg.get("caption_style")),
                             "logo": cfg.get("logo") or None, "handle": cfg.get("handle", "")}}
    active = cfg.get("brand_active") if cfg.get("brand_active") in presets else next(iter(presets))
    return presets, active


def _save(presets: dict, active: str) -> None:
    cfg = config.load()
    cfg["brand_presets"], cfg["brand_active"] = presets, active
    config.save(cfg)


def listing() -> dict:
    presets, active = _load()
    return {"presets": list(presets), "active": active}


def get(name: str | None = None) -> dict:
    presets, active = _load()
    p = presets.get(name or active) or presets[active]
    logo = p.get("logo") or None
    if logo and not Path(logo.get("path", "")).exists():
        logo = None
    return {"name": name if name in presets else active, "style": subtitles.style_from(p.get("style")),
            "logo": logo, "handle": p.get("handle", "")}


def update(name: str, style: dict | None = None, logo_opts: dict | None | bool = False, handle: str | None = None) -> None:
    presets, active = _load()
    p = presets.setdefault(name, {"style": subtitles.style_from(None), "logo": None, "handle": ""})
    if style is not None:
        p["style"] = subtitles.style_from(style)
    if logo_opts is None:
        p["logo"] = None
    elif logo_opts and p.get("logo"):
        p["logo"].update({k: logo_opts[k] for k in ("pos", "size", "opacity") if k in logo_opts})
    if handle is not None:
        p["handle"] = handle.strip()
    _save(presets, active)


def set_logo(name: str, data: bytes) -> None:
    presets, active = _load()
    d = config.user_data_dir() / "marca"
    d.mkdir(exist_ok=True)
    ext = "png" if data[:4] == b"\x89PNG" else "jpg"
    base = f"logo_{_slug(name)}"
    for old in d.glob(base + ".*"):
        old.unlink()
    dst = d / f"{base}.{ext}"
    dst.write_bytes(data)
    p = presets.setdefault(name, {"style": subtitles.style_from(None), "logo": None, "handle": ""})
    p["logo"] = {**(p.get("logo") or {"pos": "cima-dir", "size": 0.16, "opacity": 0.9}), "path": str(dst)}
    _save(presets, active)


def create(name: str, copy_from: str | None = None) -> None:
    name = name.strip()[:40]
    if not name:
        raise ValueError("Dê um nome pro modelo.")
    presets, active = _load()
    if name in presets:
        raise ValueError("Já existe um modelo com esse nome.")
    src = presets.get(copy_from or active, {})
    presets[name] = {"style": dict(src.get("style") or {}), "logo": dict(src["logo"]) if src.get("logo") else None,
                     "handle": src.get("handle", "")}
    _save(presets, name)


def delete(name: str) -> None:
    presets, active = _load()
    if len(presets) <= 1:
        raise ValueError("Precisa ter pelo menos um modelo.")
    presets.pop(name, None)
    _save(presets, active if active in presets else next(iter(presets)))


def activate(name: str) -> None:
    presets, _ = _load()
    if name not in presets:
        raise ValueError("Modelo não encontrado.")
    _save(presets, name)

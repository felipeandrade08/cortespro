""""Gerar tudo com 1 toque": link (ou vídeo) → baixa → acha os momentos → corta → legendas das redes → Telegram.

Pensado pro celular: cola o link, toca um botão e recebe os cortes prontos.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from . import config, curation, downloader, marca, notify, render


def run(url: str = "", path: str = "", count: int = 3, clip_len: float = 30, mode: str = "hibrido",
        layout: str = "dividida", preset: str | None = None, quality: str = "alta", priorities: str = "",
        hook: bool = True, cut_silence: bool = False, zoom: bool = True, emojis: bool = True,
        send_telegram: bool = True, creator: str = "", progress: Callable[[float, str], None] | None = None) -> list[str]:
    progress = progress or (lambda p, m: None)
    stage = {"a": 0.0, "b": 100.0}

    def sub(a: float, b: float):
        stage.update(a=a, b=b)
        return lambda p, m: progress(stage["a"] + (stage["b"] - stage["a"]) * min(max(p, 0), 100) / 100, m)

    # 1) vídeo
    if url:
        src = downloader.download(url, "video", 1080, sub(0, 30))
    else:
        src = Path(path)
        if not src.exists():
            raise RuntimeError("Vídeo não encontrado.")
    info = downloader.meta(src)
    creator = creator or info.get("creator", "")

    # 2) momentos
    a0 = 30 if url else 0
    picks = curation.find_moments(src, count, clip_len, mode, priorities, progress=sub(a0, a0 + 25))
    if not picks:
        raise RuntimeError("Não achei momentos nesse vídeo (ele tem áudio?).")
    picks.sort(key=lambda p: p.get("rank", 99))

    # 3) cortes
    b = marca.get(preset)
    outs = []
    span = (100 - (a0 + 25)) / len(picks)
    for i, pk in enumerate(picks):
        a = a0 + 25 + i * span
        out = render.render_clip(src, pk["start"], pk["end"], layout=layout, quality=quality, style=b["style"],
                                 logo=b["logo"], handle=b["handle"], title=pk.get("title", ""), peak=pk.get("peak"),
                                 quote=pk.get("quote", ""), creator=creator, hook=hook, cut_silence=cut_silence,
                                 zoom=zoom, emojis=emojis,
                                 progress=lambda p, m, a=a: progress(a + span * p / 100, f"Corte {i + 1}/{len(picks)}: {m}"))
        render.update_recipe(out, rank=pk.get("rank"), why=pk.get("why", ""), auto=True)
        if send_telegram:
            notify.clip_ready(out)
        outs.append(str(out))
    progress(100, f"{len(outs)} cortes prontos" + (" e enviados no Telegram" if send_telegram and notify.status()["connected"] else ""))
    return outs

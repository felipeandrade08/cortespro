"""Painel de resultados: o que foi produzido e o que deu audiência."""
from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from . import config

_yt_cache: dict = {"at": 0, "data": {}}


def _clips() -> list[tuple[Path, dict]]:
    out = []
    for js in config.cuts_dir().rglob("*.json"):
        mp4 = js.with_suffix(".mp4")
        if not mp4.exists() or js.name.endswith(".meta.json"):
            continue
        try:
            out.append((mp4, json.loads(js.read_text(encoding="utf-8"))))
        except Exception:
            continue
    return out


def _yt_stats(ids: list[str]) -> dict:
    from . import youtube
    if not ids or not youtube.status()["connected"]:
        return {}
    if time.time() - _yt_cache["at"] > 900 or not set(ids) <= set(_yt_cache["data"]):
        try:
            _yt_cache.update(at=time.time(), data=youtube.stats(ids))
        except Exception:
            pass
    return _yt_cache["data"]


def summary() -> dict:
    clips = _clips()
    today = datetime.now().date()
    days = [(today - timedelta(days=i)) for i in range(13, -1, -1)]
    per_day = Counter(datetime.fromtimestamp(p.stat().st_mtime).date() for p, _ in clips)
    by_creator = Counter((r.get("creator") or "Sem criador") for _, r in clips)
    status = Counter(r.get("status", "novo") for _, r in clips)
    posts = [(p, post) for p, r in clips for post in (r.get("posts") or [])]
    yt_ids = [post["id"] for _, post in posts if post.get("platform") == "youtube"]
    stats = _yt_stats(yt_ids)
    top = sorted(((p, post, stats.get(post["id"], {})) for p, post in posts if post.get("platform") == "youtube"),
                 key=lambda x: -x[2].get("viewCount", 0))[:5]
    return {
        "total": len(clips),
        "week": sum(per_day.get(d, 0) for d in days[-7:]),
        "per_day": [{"day": d.strftime("%d/%m"), "n": per_day.get(d, 0)} for d in days],
        "by_creator": by_creator.most_common(8),
        "approved": status.get("aprovado", 0), "discarded": status.get("descartado", 0), "new": status.get("novo", 0),
        "posted": len(posts),
        "views": sum(s.get("viewCount", 0) for s in stats.values()),
        "likes": sum(s.get("likeCount", 0) for s in stats.values()),
        "top": [{"name": p.stem, "path": str(p), "url": post.get("url"), "views": st.get("viewCount", 0),
                 "likes": st.get("likeCount", 0)} for p, post, st in top],
        "layouts": Counter(r.get("layout", "?") for _, r in clips).most_common(),
    }

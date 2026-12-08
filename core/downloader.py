"""Download de YouTube/TikTok/Instagram/Twitch/Kick via yt-dlp, saída limpa (sem metadados, H.264)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Callable

from . import chat, config

Progress = Callable[[float, str], None]


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w\s.-]", "", name, flags=re.UNICODE).strip()
    name = re.sub(r"\s+", " ", name)
    return name[:80] or "video"


def download(url: str, mode: str = "video", max_height: int | None = None,
             progress: Progress | None = None, with_chat: bool = True) -> Path:
    """mode: 'video' (MP4 H.264) ou 'audio' (MP3). max_height: None=máxima, 1080, 720."""
    import yt_dlp

    progress = progress or (lambda p, m: None)
    out_dir = config.downloads_dir()
    tmp_dir = config.work_dir()

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct = (d.get("downloaded_bytes", 0) / total * 100) if total else 0
            progress(min(pct * 0.8, 80), f"Baixando… {pct:.0f}%")
        elif d["status"] == "finished":
            progress(80, "Download concluído, processando…")

    if mode == "audio":
        fmt = "bestaudio/best"
    else:
        h = f"[height<={max_height}]" if max_height else ""
        # Prefere H.264 (avc1) pra não precisar recodificar; cai pro melhor disponível se não houver.
        fmt = (f"bestvideo{h}[vcodec^=avc1]+bestaudio[ext=m4a]/"
               f"bestvideo{h}+bestaudio/best{h}/best")

    opts = {
        "format": fmt,
        "ffmpeg_location": config.ffmpeg_dir(),  # ffmpeg que vem com o app (fora do PATH do Windows)
        "outtmpl": str(tmp_dir / "%(id)s.%(ext)s"),
        "merge_output_format": "mp4" if mode != "audio" else None,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "concurrent_fragment_downloads": 4,
    }
    opts = {k: v for k, v in opts.items() if v is not None}

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        src = Path(ydl.prepare_filename(info))
        if not src.exists():  # após merge a extensão pode mudar
            cands = list(tmp_dir.glob(f"{info['id']}.*"))
            if not cands:
                raise RuntimeError("Arquivo baixado não encontrado.")
            src = cands[0]

    title = _safe_name(info.get("title") or info.get("id", "video"))
    out = finalize(src, title, mode, progress)
    try:  # quem é o criador (vai no crédito das legendas das redes)
        import json as _json
        out.with_name(out.stem + ".meta.json").write_text(_json.dumps({
            "title": info.get("title"), "creator": info.get("uploader") or info.get("channel") or "",
            "url": url, "platform": info.get("extractor_key", "")}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    if with_chat and mode != "audio" and any(d in url for d in ("twitch.tv", "youtube.com", "youtu.be")):
        progress(99, "Procurando o chat do VOD…")
        try:
            n = chat.download_vod_chat(url, out, lambda m: progress(99, m))
            progress(100, f"Pronto! + chat ({n} mensagens)" if n else "Pronto! (vídeo sem chat)")
        except Exception:
            progress(100, "Pronto! (chat indisponível pra este vídeo)")
    return out


def finalize(src: Path, title: str, mode: str, progress: Progress) -> Path:
    """Remove metadados e garante H.264/AAC (ou MP3)."""
    out_dir = config.downloads_dir()
    ff = config.ffmpeg_bin()

    if mode == "audio":
        dst = _unique(out_dir / f"{title}.mp3")
        cmd = [ff, "-y", "-i", str(src), "-vn", "-map_metadata", "-1",
               "-c:a", "libmp3lame", "-q:a", "0", str(dst)]
    else:
        info = config.probe(src)
        dst = _unique(out_dir / f"{title}.mp4")
        if info["vcodec"] == "h264":
            vargs = ["-c:v", "copy"]
            progress(85, "Removendo metadados…")
        else:
            vargs = config.encoder_args("alta")
            progress(85, f"Convertendo {info['vcodec']} → H.264 (compatível com tudo)…")
        cmd = [ff, "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
               *vargs, "-c:a", "aac", "-b:a", "192k",
               "-map_metadata", "-1", "-map_chapters", "-1",
               "-movflags", "+faststart", str(dst)]

    subprocess.run(cmd, capture_output=True, check=True)
    src.unlink(missing_ok=True)
    progress(100, "Pronto!")
    return dst


def _unique(p: Path) -> Path:
    if not p.exists():
        return p
    i = 2
    while True:
        c = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not c.exists():
            return c
        i += 1


def meta(video: str | Path) -> dict:
    """Informações salvas no download (título original, criador, link)."""
    import json as _json
    p = Path(video)
    try:
        return _json.loads(p.with_name(p.stem + ".meta.json").read_text(encoding="utf-8"))
    except Exception:
        return {}

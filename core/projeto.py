"""Editor de vídeo: projetos (com coleções e favoritos) e a exportação pelo ffmpeg.

Um projeto é um JSON em <pasta do CortesPro>/Projetos/<id>.json:

  media:   arquivos usados (vídeo, áudio ou imagem). Cada mídia pode ter `words` (legenda palavra por
           palavra, no tempo DA MÍDIA). Assim, cortar/dividir/acelerar um clipe leva a legenda junto.
  tracks:
    main    clipes em sequência (sem buracos): {id, media, in, out, speed, volume, mute, fit, transform,
            color, effect, fade_in, fade_out}
    overlay clipes por cima, com `start` livre (logo, imagem, vídeo em cima do outro)
    titles  textos na tela: {id, text, start, dur, font, size, color, bg, x, y, anim}
    audio   músicas/efeitos: {id, media, in, out, start, volume, fade_in, fade_out}
  captions: {enabled, style} — o texto vem das `words` das mídias dos clipes principais.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
import uuid
from pathlib import Path
from typing import Callable

from . import config, subtitles

FORMATS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
FPS = 30
EFFECTS = {  # id -> (nome, filtro do ffmpeg, filtro CSS da prévia)
    "nenhum": ("Original", "", "none"),
    "pb": ("Preto e branco", "hue=s=0", "grayscale(1)"),
    "sepia": ("Sépia", "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131", "sepia(1)"),
    "vivo": ("Vivo", "eq=saturation=1.45:contrast=1.08", "saturate(1.45) contrast(1.08)"),
    "frio": ("Frio", "colorbalance=bs=.18:bm=.08:rs=-.08", "hue-rotate(12deg) saturate(1.1)"),
    "quente": ("Quente", "colorbalance=rs=.16:rm=.08:bs=-.12", "sepia(.25) saturate(1.2)"),
    "cinema": ("Cinema", "eq=contrast=1.15:saturation=.85,colorbalance=bs=.06:rh=.06", "contrast(1.15) saturate(.85)"),
    "desbotado": ("Desbotado", "eq=contrast=.82:saturation=.7:brightness=.05", "contrast(.82) saturate(.7) brightness(1.05)"),
    "vinheta": ("Vinheta", "vignette=PI/4", "none"),
    "nitidez": ("Nitidez", "unsharp=5:5:1.1", "contrast(1.05)"),
    "desfoque": ("Desfoque", "gblur=sigma=8", "blur(4px)"),
    "granulacao": ("Granulação", "noise=alls=18:allf=t", "contrast(1.05)"),
}
# movimento de câmera: (zoom, x, y) do zoompan; `on` = quadro atual, {n} = total de quadros do clipe
MOVES = {
    "zoom_in": ("1+0.12*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "zoom_out": ("1.12-0.12*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    "pan_right": ("1.12", "(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),
    "pan_left": ("1.12", "(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),
    "pan_up": ("1.12", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/{n})"),
}
TITLE_PRESETS = [
    {"id": "destaque", "name": "Destaque", "font": "bangers", "size": 110, "color": "#FFFFFF", "bg": "", "upper": True},
    {"id": "faixa", "name": "Faixa", "font": "anton", "size": 80, "color": "#14200F", "bg": "#F2E34B", "upper": True},
    {"id": "limpo", "name": "Limpo", "font": "poppins", "size": 72, "color": "#FFFFFF", "bg": "", "upper": False},
    {"id": "caixa", "name": "Caixa escura", "font": "montserrat", "size": 64, "color": "#FFFFFF", "bg": "#000000", "upper": False},
    {"id": "neon", "name": "Neon", "font": "bangers", "size": 100, "color": "#59E0A8", "bg": "", "upper": True},
]


def _now() -> float:
    return round(time.time(), 1)


def projects_dir() -> Path:
    d = config.base_dir() / "Projetos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file(pid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{8,32}", pid or ""):
        raise ValueError("Projeto inválido.")
    return projects_dir() / f"{pid}.json"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


# ------------------------------------------------------------------ mídia

def media_info(path: str | Path) -> dict:
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
        try:
            import cv2
            img = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
            h, w = img.shape[:2]
        except Exception:
            w, h = 1080, 1080
        return {"kind": "image", "dur": 5.0, "w": w, "h": h, "has_audio": False}
    info = config.probe(p)
    if not info.get("width"):
        return {"kind": "audio", "dur": info["duration"], "w": 0, "h": 0, "has_audio": True}
    return {"kind": "video", "dur": info["duration"], "w": info["width"], "h": info["height"],
            "has_audio": info["has_audio"]}


def add_media(proj: dict, path: str | Path, words: list | None = None, name: str = "") -> dict:
    p = Path(path).resolve()
    for m in proj["media"]:
        if Path(m["path"]) == p:
            if words is not None:
                m["words"] = words
            return m
    m = {"id": new_id(), "path": str(p), "name": name or p.name, **media_info(p)}
    if words is not None:
        m["words"] = words
    proj["media"].append(m)
    return m


def media_of(proj: dict, mid: str) -> dict:
    for m in proj["media"]:
        if m["id"] == mid:
            return m
    raise ValueError("Mídia não encontrada no projeto.")


# ------------------------------------------------------------------ projeto

def blank(name: str = "Projeto sem nome", fmt: str = "9:16") -> dict:
    fmt = fmt if fmt in FORMATS else "9:16"
    return {"id": new_id(), "name": name.strip()[:80] or "Projeto sem nome", "format": fmt,
            "created": _now(), "updated": _now(), "collection": "", "fav": False,
            "media": [], "tracks": {"main": [], "overlay": [], "titles": [], "audio": []},
            "captions": {"enabled": True, "style": subtitles.style_from(None)}, "exports": []}


def clip_for(media: dict, start: float = 0.0) -> dict:
    d = media["dur"]
    return {"id": new_id(), "media": media["id"], "in": 0.0, "out": round(d, 3), "start": round(start, 3),
            "speed": 1.0, "volume": 1.0, "mute": False, "fit": "cover",
            "transform": {"scale": 1.0, "x": 0.0, "y": 0.0, "rot": 0.0, "opacity": 1.0},
            "color": {"brightness": 0.0, "contrast": 1.0, "saturation": 1.0}, "effect": "nenhum",
            "fade_in": 0.0, "fade_out": 0.0, "move": "none"}


def clip_len(c: dict) -> float:
    return max(0.05, (float(c["out"]) - float(c["in"])) / max(0.1, float(c.get("speed", 1.0))))


def layout_main(proj: dict) -> list[dict]:
    """Recalcula o `start` dos clipes principais (ficam colados, um depois do outro)."""
    t = 0.0
    for c in proj["tracks"]["main"]:
        c["start"] = round(t, 3)
        t += clip_len(c)
    return proj["tracks"]["main"]


def duration(proj: dict) -> float:
    layout_main(proj)
    ends = [c["start"] + clip_len(c) for c in proj["tracks"]["main"] + proj["tracks"]["overlay"] + proj["tracks"]["audio"]]
    ends += [float(t["start"]) + float(t["dur"]) for t in proj["tracks"]["titles"]]
    return round(max(ends, default=0.0), 3)


def caption_words(proj: dict) -> list[dict]:
    """Palavras da legenda no tempo do PROJETO: da fala dos clipes principais e da letra das músicas (faixa A1)."""
    out = []
    layout_main(proj)
    for c in proj["tracks"]["main"] + proj["tracks"]["audio"]:
        try:
            m = media_of(proj, c["media"])
        except ValueError:
            continue
        sp = max(0.1, float(c.get("speed", 1.0)))
        for w in m.get("words") or []:
            if c["in"] <= w["s"] < c["out"]:
                s = c["start"] + (w["s"] - c["in"]) / sp
                e = c["start"] + (min(w["e"], c["out"]) - c["in"]) / sp
                out.append({"w": w["w"], "s": round(s, 3), "e": round(max(e, s + 0.05), 3)})
    out.sort(key=lambda w: w["s"])
    return out


def save(proj: dict) -> dict:
    proj["updated"] = _now()
    proj["duration"] = duration(proj)
    f = _file(proj["id"])
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(proj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return proj


def load(pid: str) -> dict:
    f = _file(pid)
    if not f.exists():
        raise ValueError("Projeto não encontrado.")
    p = json.loads(f.read_text(encoding="utf-8"))
    for k in ("main", "overlay", "titles", "audio"):
        p.setdefault("tracks", {}).setdefault(k, [])
    p.setdefault("captions", {"enabled": True, "style": subtitles.style_from(None)})
    p.setdefault("exports", [])
    return p


def create(name: str = "", fmt: str = "9:16") -> dict:
    return save(blank(name or "Projeto sem nome", fmt))


def delete(pid: str) -> None:
    _file(pid).unlink(missing_ok=True)
    th = projects_dir() / "miniaturas" / f"{pid}.jpg"
    th.unlink(missing_ok=True)


def duplicate(pid: str) -> dict:
    p = load(pid)
    p["id"], p["name"], p["created"], p["exports"] = new_id(), f"{p['name']} (cópia)", _now(), []
    return save(p)


def listing() -> list[dict]:
    out = []
    for f in projects_dir().glob("*.json"):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        W, H = FORMATS.get(p.get("format"), (1080, 1920))
        first = next(iter(p.get("tracks", {}).get("main") or []), None)
        thumb = None
        if first:
            m = next((m for m in p.get("media", []) if m["id"] == first["media"]), None)
            if m:
                thumb = {"path": m["path"], "t": first["in"] + 0.5, "kind": m["kind"]}
        out.append({"id": p["id"], "name": p["name"], "format": p.get("format", "9:16"), "w": W, "h": H, "fps": FPS,
                    "duration": p.get("duration", 0), "collection": p.get("collection", ""), "fav": p.get("fav", False),
                    "updated": p.get("updated", 0), "created": p.get("created", 0), "clips": len(p["tracks"]["main"]),
                    "thumb": thumb})
    out.sort(key=lambda x: -x["updated"])
    return out


def set_meta(pid: str, **kw) -> dict:
    p = load(pid)
    if "name" in kw and str(kw["name"]).strip():
        p["name"] = str(kw["name"]).strip()[:80]
    if "collection" in kw:
        p["collection"] = str(kw["collection"] or "").strip()[:40]
    if "fav" in kw:
        p["fav"] = bool(kw["fav"])
    return save(p)


def collections() -> list[str]:
    cfg = config.load()
    names = list(cfg.get("colecoes") or [])
    for p in listing():
        if p["collection"] and p["collection"] not in names:
            names.append(p["collection"])
    return names


def set_collections(names: list[str]) -> list[str]:
    cfg = config.load()
    cfg["colecoes"] = [n.strip()[:40] for n in names if n and n.strip()]
    config.save(cfg)
    return collections()


# ------------------------------------------------------------------ exportação

def _atempo(speed: float) -> str:
    parts, s = [], speed
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        parts.append("atempo=0.5")
        s /= 0.5
    parts.append(f"atempo={s:.4f}")
    return ",".join(parts)


def _video_chain(c: dict, m: dict, W: int, H: int) -> tuple[str, str, str]:
    """Filtros de um clipe: tempo, encaixe, cor, efeito, transformação. Retorna (filtros, x, y) do overlay."""
    sp = max(0.1, float(c.get("speed", 1.0)))
    tr = {"scale": 1.0, "x": 0.0, "y": 0.0, "rot": 0.0, "opacity": 1.0, **(c.get("transform") or {})}
    col = {"brightness": 0.0, "contrast": 1.0, "saturation": 1.0, **(c.get("color") or {})}
    sc = max(0.05, float(tr["scale"]))
    f = [f"setpts=(PTS-STARTPTS)/{sp:.4f}", f"fps={FPS}"]
    if c.get("fit") == "contain":
        f.append(f"scale=w='trunc({W}*{sc:.4f}/2)*2':h='trunc({H}*{sc:.4f}/2)*2':force_original_aspect_ratio=decrease")
    else:  # cover: preenche a tela
        f.append(f"scale=w='trunc({W}*{sc:.4f}/2)*2':h='trunc({H}*{sc:.4f}/2)*2':force_original_aspect_ratio=increase")
    f.append("setsar=1")
    mv = c.get("move") or "none"
    if mv in MOVES and c.get("fit") != "contain" and sc >= 0.999:
        # movimento de câmera (Ken Burns): recorta a tela cheia e anda/aproxima devagar, suave (zoompan em 2x)
        L = clip_len(c)
        n = max(1, int(round(L * FPS)))
        f.append(f"crop={W}:{H},scale={W * 3 // 2}:{H * 3 // 2}")
        z, x, y = MOVES[mv]
        f.append(f"zoompan=z='{z.format(n=n)}':x='{x.format(n=n)}':y='{y.format(n=n)}':d=1:s={W}x{H}:fps={FPS}")
        f.append("setsar=1")
    b, ct, sa = float(col["brightness"]), float(col["contrast"]), float(col["saturation"])
    if abs(b) > 1e-3 or abs(ct - 1) > 1e-3 or abs(sa - 1) > 1e-3:
        f.append(f"eq=brightness={b:.3f}:contrast={ct:.3f}:saturation={sa:.3f}")
    eff = EFFECTS.get(c.get("effect") or "nenhum", EFFECTS["nenhum"])[1]
    if eff:
        f.append(eff)
    f.append("format=rgba")
    rot = float(tr["rot"])
    if abs(rot) > 0.01:
        f.append(f"rotate={rot:.3f}*PI/180:c=none:ow=rotw({rot:.3f}*PI/180):oh=roth({rot:.3f}*PI/180)")
    op = max(0.0, min(1.0, float(tr["opacity"])))
    if op < 0.999:
        f.append(f"colorchannelmixer=aa={op:.3f}")
    L = clip_len(c)
    if float(c.get("fade_in") or 0) > 0:
        f.append(f"fade=t=in:st=0:d={min(L, float(c['fade_in'])):.3f}:alpha=1")
    if float(c.get("fade_out") or 0) > 0:
        d = min(L, float(c["fade_out"]))
        f.append(f"fade=t=out:st={max(0, L - d):.3f}:d={d:.3f}:alpha=1")
    f.append(f"setpts=PTS+{float(c['start']):.3f}/TB")
    x = f"(W-w)/2+{float(tr['x']):.4f}*W"
    y = f"(H-h)/2+{float(tr['y']):.4f}*H"
    return ",".join(f), x, y


def _audio_chain(c: dict, has_speed: bool = True) -> str:
    sp = max(0.1, float(c.get("speed", 1.0)))
    L = clip_len(c)
    f = ["asetpts=PTS-STARTPTS", "aresample=48000", "aformat=channel_layouts=stereo"]
    if has_speed and abs(sp - 1) > 1e-3:
        f.append(_atempo(sp))
    f.append(f"volume={max(0.0, float(c.get('volume', 1.0))):.3f}")
    if float(c.get("fade_in") or 0) > 0:
        f.append(f"afade=t=in:st=0:d={min(L, float(c['fade_in'])):.3f}")
    if float(c.get("fade_out") or 0) > 0:
        d = min(L, float(c["fade_out"]))
        f.append(f"afade=t=out:st={max(0, L - d):.3f}:d={d:.3f}")
    f.append(f"atrim=0:{L:.3f}")
    ms = int(round(float(c["start"]) * 1000))
    f.append(f"adelay={ms}|{ms}")
    return ",".join(f)


def _hex_ass(h: str, alpha: int = 0) -> str:
    return subtitles._ass_color(h or "#FFFFFF", alpha)


def build_ass(proj: dict, W: int, H: int, T: float) -> str:
    """Legenda (palavra por palavra) + títulos do projeto num .ass só."""
    cap = proj.get("captions") or {}
    words = caption_words(proj) if cap.get("enabled", True) else []
    style = subtitles.style_from(cap.get("style"))
    auto_y = int(H * (0.7 if H > W else 0.82))
    doc = subtitles.build_ass(words, T, "", "", auto_y, style=style, W=W, H=H)
    extra_styles, lines = [], []
    for i, t in enumerate(proj["tracks"]["titles"]):
        txt = (t.get("text") or "").strip()
        if not txt:
            continue
        fam = subtitles._family(t.get("font") or "poppins")
        size = int(max(20, min(260, float(t.get("size", 80)))))
        bg = t.get("bg") or ""
        name = f"T{i}"
        if bg:  # caixa atrás do texto
            extra_styles.append(f"Style: {name},{fam},{size},{_hex_ass(t.get('color'))},{_hex_ass(t.get('color'))},"
                                f"{_hex_ass(bg)},{_hex_ass(bg)},0,0,0,0,100,100,1,0,3,{max(8, size // 5)},0,5,40,40,0,1")
        else:
            extra_styles.append(f"Style: {name},{fam},{size},{_hex_ass(t.get('color'))},{_hex_ass(t.get('color'))},"
                                f"&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,{max(3, size // 14)},2,5,40,40,0,1")
        x = int(W / 2 + float(t.get("x", 0)) * W)
        y = int(H / 2 + float(t.get("y", -0.3)) * H)
        anim = t.get("anim") or "pop"
        tag = rf"{{\an5\pos({x},{y})"
        if anim == "pop":
            tag += r"\fscx70\fscy70\t(0,160,\fscx100\fscy100)"
        elif anim == "fade":
            tag += r"\fad(250,250)"
        elif anim == "subir":
            tag = rf"{{\an5\move({x},{y + 80},{x},{y},0,250)\fad(200,150)"
        tag += "}"
        s = float(t["start"])
        e = s + max(0.2, float(t["dur"]))
        body = subtitles._esc(txt.upper() if t.get("upper") else txt).replace("\n", r"\N")
        lines.append(f"Dialogue: 3,{subtitles._ts(s)},{subtitles._ts(e)},{name},,0,0,0,,{tag}{body}")
    if extra_styles:
        doc = doc.replace("\n\n[Events]", "\n" + "\n".join(extra_styles) + "\n\n[Events]", 1)
    return doc + "\n".join(lines) + ("\n" if lines else "")


def export(proj: dict, quality: str = "alta", out_name: str = "", progress: Callable[[float, str], None] | None = None) -> Path:
    progress = progress or (lambda p, m: None)
    W, H = FORMATS.get(proj.get("format"), (1080, 1920))
    layout_main(proj)
    T = duration(proj)
    if T <= 0.05 or not (proj["tracks"]["main"] or proj["tracks"]["overlay"]):
        raise ValueError("A linha do tempo está vazia: coloque pelo menos um vídeo ou imagem.")
    progress(3, "Montando a exportação…")
    inputs, graph, amix = [], [f"color=c=black:s={W}x{H}:r={FPS}:d={T:.3f},format=rgba[bg0]"], []
    cur, n_in = "bg0", 0

    def add_input(m: dict, c: dict) -> int:
        nonlocal n_in
        if m["kind"] == "image":
            inputs.extend(["-loop", "1", "-framerate", str(FPS), "-t", f"{clip_len(c) + 0.1:.3f}", "-i", m["path"]])
        else:
            inputs.extend(["-ss", f"{float(c['in']):.3f}", "-t", f"{float(c['out']) - float(c['in']):.3f}", "-i", m["path"]])
        n_in += 1
        return n_in - 1

    visual = [("main", c) for c in proj["tracks"]["main"]] + \
             [("overlay", c) for c in sorted(proj["tracks"]["overlay"], key=lambda c: c["start"])]
    for k, (track, c) in enumerate(visual):
        m = media_of(proj, c["media"])
        if m["kind"] == "audio":
            continue
        idx = add_input(m, c)
        chain, x, y = _video_chain(c, m, W, H)
        s, e = float(c["start"]), float(c["start"]) + clip_len(c)
        graph.append(f"[{idx}:v]{chain}[c{k}]")
        graph.append(f"[{cur}][c{k}]overlay=x='{x}':y='{y}':eof_action=pass:enable='between(t,{s:.3f},{e - 0.001:.3f})'[bg{k + 1}]")
        cur = f"bg{k + 1}"
        if m["kind"] == "video" and m.get("has_audio") and not c.get("mute") and float(c.get("volume", 1)) > 0:
            graph.append(f"[{idx}:a]{_audio_chain(c)}[a{k}]")
            amix.append(f"[a{k}]")
    for k, c in enumerate(proj["tracks"]["audio"]):
        m = media_of(proj, c["media"])
        if not m.get("has_audio") or c.get("mute"):
            continue
        idx = add_input(m, c)
        graph.append(f"[{idx}:a]{_audio_chain(c, has_speed=False)}[m{k}]")
        amix.append(f"[m{k}]")

    tmp = config.work_dir() / f"proj_{proj['id']}"
    tmp.mkdir(parents=True, exist_ok=True)
    ass = build_ass(proj, W, H, T)
    (tmp / "texto.ass").write_text(ass, encoding="utf-8")
    from . import render
    graph.append(f"[{cur}]format=yuv420p,ass=texto.ass:fontsdir={render._fonts_dir()}[v]")
    if amix:
        graph.append(f"{''.join(amix)}amix=inputs={len(amix)}:normalize=0:dropout_transition=0,"
                     f"alimiter=limit=0.97,apad=whole_dur={T:.3f}[a]")
    else:
        graph.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{T:.3f}[a]")

    out_dir = config.cuts_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    base = re.sub(r'[\\/:*?"<>|]+', " ", out_name or proj["name"]).strip()[:60] or "Projeto"
    dst = out_dir / f"{base}.mp4"
    i = 2
    while dst.exists():
        dst = out_dir / f"{base} ({i}).mp4"
        i += 1
    tmp_out = dst.with_name(dst.stem + ".renderizando.mp4")
    cmd = [config.ffmpeg_bin(), "-y", "-hide_banner", *inputs, "-filter_complex", ";".join(graph),
           "-map", "[v]", "-map", "[a]", *config.encoder_args(quality), "-r", str(FPS), "-t", f"{T:.3f}",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-map_metadata", "-1", "-movflags", "+faststart",
           "-progress", "pipe:1", "-nostats", str(tmp_out.resolve())]
    progress(8, "Exportando…")
    import tempfile
    with tempfile.TemporaryFile() as errf:
        proc = subprocess.Popen(cmd, cwd=tmp, stdout=subprocess.PIPE, stderr=errf, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace")
        for line in proc.stdout:
            mt = re.match(r"out_time_us=(\d+)", line)
            if mt and T > 0:
                p = min(1.0, int(mt.group(1)) / 1e6 / T)
                progress(8 + p * 90, f"Exportando… {p * 100:.0f}%")
        proc.wait()
        errf.seek(0)
        err = errf.read().decode("utf-8", "replace")
    if proc.returncode != 0 or not tmp_out.exists():
        tmp_out.unlink(missing_ok=True)
        raise RuntimeError("Falha ao exportar: " + "\n".join(err.strip().splitlines()[-6:]))
    tmp_out.replace(dst)
    # receita mínima: o corte aparece na galeria com as legendas das redes
    try:
        from . import social
        words = caption_words(proj)
        fala = " ".join(w["w"] for w in words)
        rec = {"src": "", "start": 0, "end": T, "title": proj["name"], "layout": "editor", "quality": quality,
               "captions": bool(words), "projeto": proj["id"], "created": time.time(),
               "social": social.generate(proj["name"], fala[:200], fala, "", "", use_llm=False)}
        dst.with_suffix(".json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"[editor] receita não gravada: {e}", flush=True)
    p2 = load(proj["id"]) if _file(proj["id"]).exists() else proj
    p2.setdefault("exports", []).append({"path": str(dst), "at": _now()})
    save(p2)
    progress(100, "Pronto!")
    return dst


# ------------------------------------------------------------------ abrir um corte no editor

def from_clip(clip: str | Path, progress: Callable[[float, str], None] | None = None) -> dict:
    """Cria um projeto a partir de um corte: gera a base sem legenda e deixa a legenda editável."""
    from . import edicao, render, transcribe
    progress = progress or (lambda p, m: None)
    clip = Path(clip)
    rec = render.recipe(clip)
    proj = blank(clip.stem[:80], "9:16")
    if not rec or not rec.get("src") or not Path(rec["src"]).exists():
        # sem a receita/original: edita o próprio arquivo (a legenda já vem gravada nele)
        m = add_media(proj, clip)
        proj["tracks"]["main"].append(clip_for(m))
        proj["captions"]["enabled"] = False
        return save(proj)
    src = Path(rec["src"])
    progress(5, "Preparando o vídeo sem legenda…")
    clean_dir = projects_dir() / "midia"
    clean_dir.mkdir(parents=True, exist_ok=True)
    base = render.render_clip(src, rec["start"], rec["end"], layout=rec.get("layout", "dividida"),
                              cam_pos=rec.get("cam_pos", "cima"), cam_corner=rec.get("cam_corner", "auto"),
                              quality="alta", captions=False, title="", handle="", logo=None,
                              normalize=rec.get("normalize", True), hook=tuple(rec["segments"][0]) if len(rec.get("segments") or []) > 1 else False,
                              zoom=bool(rec.get("zoom_at")), peak=rec.get("peak"), emojis=False,
                              out_dir=clean_dir, out_name=f"{proj['id']}_{clip.stem[:40]}",
                              progress=lambda p, msg: progress(5 + p * 0.8, msg))
    words = []
    if rec.get("captions", True):
        progress(88, "Trazendo a legenda…")
        try:
            raw = transcribe.words_for(src, rec["start"], rec["end"])
            segs = [tuple(s) for s in rec.get("segments") or [(rec["start"], rec["end"])]]
            words = edicao.remap_words([{"w": w["w"], "s": w["s"] + rec["start"], "e": w["e"] + rec["start"]} for w in raw], segs)
        except Exception as e:
            print(f"[editor] sem legenda: {e}", flush=True)
    m = add_media(proj, base, words=words, name=clip.name)
    proj["tracks"]["main"].append(clip_for(m))
    proj["captions"] = {"enabled": bool(words), "style": subtitles.style_from(rec.get("style"))}
    if rec.get("title"):
        proj["tracks"]["titles"].append({"id": new_id(), "text": rec["title"], "start": 0.0, "dur": round(m["dur"], 3),
                                         **{k: v for k, v in TITLE_PRESETS[1].items() if k not in ("id", "name")},
                                         "x": 0.0, "y": -0.38, "anim": "pop"})
    if rec.get("handle"):
        h = rec["handle"] if rec["handle"].startswith("@") else "@" + rec["handle"]
        proj["tracks"]["titles"].append({"id": new_id(), "text": h, "start": 0.0, "dur": round(m["dur"], 3),
                                         "font": "poppins", "size": 40, "color": "#FFFFFF", "bg": "", "upper": False,
                                         "x": 0.0, "y": 0.45, "anim": "none"})
    lg = rec.get("logo") or {}
    if lg.get("path") and Path(lg["path"]).exists():
        lm = add_media(proj, lg["path"], name="Logo")
        lc = clip_for(lm)
        lc.update({"out": round(m["dur"], 3), "fit": "contain"})
        lm["dur"] = max(lm["dur"], m["dur"])
        size = float(lg.get("size", 0.18))
        lc["transform"].update({"scale": size, "opacity": float(lg.get("opacity", 0.9)),
                                "x": 0.5 - size / 2 - 0.04 if "dir" in lg.get("pos", "cima-dir") else -0.5 + size / 2 + 0.04,
                                "y": -0.5 + size * 0.3 + 0.03 if "cima" in lg.get("pos", "cima-dir") else 0.5 - size * 0.3 - 0.08})
        proj["tracks"]["overlay"].append(lc)
    progress(100, "Pronto!")
    return save(proj)


def transcribe_media(proj: dict, mid: str) -> dict:
    from . import transcribe
    m = media_of(proj, mid)
    if m["kind"] == "image":
        raise ValueError("Imagem não tem fala.")
    m["words"] = transcribe.words_for(Path(m["path"]), 0, m["dur"])
    return m

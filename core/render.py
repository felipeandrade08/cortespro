"""Renderiza o corte vertical 1080x1920 com layout, título, @ e legenda, numa passada só do ffmpeg."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Callable

from . import config, edicao, facecam, reframe, social, subtitles, transcribe

W, H = config.OUT_W, config.OUT_H
CAM_H = 640  # altura da webcam no layout dividido (1/3 da tela)

LAYOUTS = {
    "dividida": "Tela dividida (webcam + gameplay)",
    "desfocado": "Fundo desfocado",
    "vertical": "Recorte vertical (centro)",
    "react": "React: segue o rosto, cena a cena",
    "podcast": "Podcast: plano aberto + close em quem fala",
}


def _filter(layout: str, src_w: int, src_h: int, cam: tuple | None, cam_pos: str,
            src: Path | None = None, start: float = 0, end: float = 0) -> tuple[str, int]:
    """Retorna (filtergraph, posição Y da legenda)."""
    if layout == "dividida" and cam:
        x, y, w, h = cam
        game_h = H - CAM_H
        cam_f = (f"[0:v]crop={w}:{h}:{x}:{y},scale={W}:{CAM_H}:force_original_aspect_ratio=increase,"
                 f"crop={W}:{CAM_H},setsar=1[cam]")
        game_f = (f"[0:v]scale=-2:{game_h}:force_original_aspect_ratio=increase,"
                  f"crop={W}:{game_h},setsar=1[game]")
        top, bottom = ("cam", "game") if cam_pos == "cima" else ("game", "cam")
        cap_y = CAM_H if cam_pos == "cima" else game_h
        full = reframe.fullcam_scenes(src, start, end, src_w, src_h, cam) if src is not None else []
        if not full:
            return f"{cam_f};{game_f};[{top}][{bottom}]vstack=inputs=2[base]", cap_y
        # o streamer trocou pra câmera em tela cheia em alguns trechos: close no rosto nesses trechos
        cw = int(min(src_w, src_h * W / H)) // 2 * 2
        xs = [(t0, t1, max(0, min(src_w - cw, cx - cw / 2))) for t0, t1, cx in full]
        x = reframe.piecewise(xs, (src_w - cw) / 2)
        on = "+".join(f"between(t\\,{t0:.2f}\\,{t1:.2f})" for t0, t1, _ in full)
        return (f"{cam_f};{game_f};[{top}][{bottom}]vstack=inputs=2[sp];"
                f"[0:v]crop={cw}:{src_h}:{x}:0,scale={W}:{H},setsar=1[fc];"
                f"[sp][fc]overlay=0:0:enable='{on}'[base]"), cap_y

    if layout == "react" and src is not None:
        return reframe.react_filter(src, start, end, src_w, src_h, W, H), int(H * 0.72)

    if layout == "podcast" and src is not None:
        r = reframe.podcast_filter(src, start, end, src_w, src_h, W, H)
        if r:
            return r
        layout = "desfocado"  # ninguém detectado: cai pro fundo desfocado

    if layout == "vertical":
        return (f"[0:v]scale=-2:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[base]",
                int(H * 0.68))

    # desfocado (padrão / fallback)
    fg_h = int(src_h * W / src_w) // 2 * 2
    return (f"[0:v]split=2[a][b];"
            f"[a]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},"
            f"gblur=sigma=12,scale={W}:{H},eq=brightness=-0.08[bg];"
            f"[b]scale={W}:-2,setsar=1[fg];"
            f"[bg][fg]overlay=0:(H-h)/2[base]", min(H - 260, (H + fg_h) // 2 + 120))


LOGO_POS = {"cima-esq": ("40", "40"), "cima-dir": ("W-w-40", "40"),
            "baixo-esq": ("40", "H-h-150"), "baixo-dir": ("W-w-40", "H-h-150")}


def _fonts_dir() -> str:
    """Copia as fontes de legenda pra pasta de trabalho e devolve o caminho RELATIVO (evita o "C:\\" no filtro)."""
    dst = config.work_dir() / "fontes"
    dst.mkdir(exist_ok=True)
    for f in subtitles.FONTS_DIR.glob("*.ttf"):
        t = dst / f.name
        if not t.exists() or t.stat().st_size != f.stat().st_size:
            shutil.copyfile(f, t)
    return "fontes"


def measure_loudness(src: Path, start: float, dur: float) -> dict | None:
    """1ª passada do loudnorm: mede o volume do trecho."""
    r = subprocess.run([config.ffmpeg_bin(), "-hide_banner", "-nostats", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}",
                        "-i", str(src), "-vn", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        return None
    d = json.loads(m.group(0))
    try:
        if float(d["input_i"]) < -60:  # trecho praticamente mudo: não mexe
            return None
    except ValueError:
        return None
    return d


def render_clip(src: str | Path, start: float, end: float, *, layout: str = "dividida",
                cam_pos: str = "cima", cam_corner: str = "auto", quality: str = "alta",
                captions: bool = True, title: str = "", handle: str = "",
                out_name: str | None = None, out_dir: str | Path | None = None,
                style: dict | None = None, logo: dict | None = None, normalize: bool = True,
                words: list[dict] | None = None, replace: str | Path | None = None,
                hook: bool | tuple | list | None = False, cut_silence: bool = False, zoom: bool = False,
                emojis: bool = False, peak: float | None = None, creator: str = "", quote: str = "",
                progress: Callable[[float, str], None] | None = None) -> Path:
    """Gera o corte. `words` força uma legenda (tela de revisão); `replace` sobrescreve um corte existente."""
    progress = progress or (lambda p, m: None)
    src = Path(src)
    info = config.probe(src)
    start = max(0.0, float(start))
    end = min(float(end), info["duration"] or float(end))
    dur = end - start
    params = {"src": str(src), "start": round(start, 3), "end": round(end, 3), "layout": layout,
              "cam_pos": cam_pos, "cam_corner": cam_corner, "quality": quality, "captions": captions,
              "title": title, "handle": handle, "style": subtitles.style_from(style), "logo": logo,
              "normalize": normalize, "hook": hook, "cut_silence": cut_silence, "zoom": zoom, "emojis": emojis,
              "peak": peak}

    cam = None
    if layout == "dividida":
        progress(3, "Procurando a webcam…")
        if cam_corner and cam_corner != "auto":
            cam = facecam.corner_box(info["width"], info["height"], cam_corner)
        else:
            cam = facecam.detect_webcam(src, start, end)
        if cam is None:
            if reframe.has_big_face(reframe.analyze(src, start, end), info["height"]):
                progress(5, "Câmera em tela cheia: seguindo o rosto")
                layout = "react"
            else:
                progress(5, "Webcam não encontrada, usando fundo desfocado")
                layout = "desfocado"

    if layout in ("react", "podcast"):
        progress(6, "Analisando rostos e cenas…")
    graph, cap_y = _filter(layout, info["width"], info["height"], cam, cam_pos, src=src, start=start, end=end)

    # ---------- edição automática: gancho + cortar silêncios (lista de trechos do original)
    if (zoom or hook is True) and peak is None and info["has_audio"]:
        peak = edicao.peak_in(src, start, end)
    hook_rng = None
    if isinstance(hook, (tuple, list)) and len(hook) == 2:
        hook_rng = (max(start, float(hook[0])), min(end, float(hook[1])))
    elif hook is True and peak is not None:
        hook_rng = (max(start, peak - 1.6), min(end, peak + 1.4))
    if hook_rng or cut_silence:
        progress(8, "Montando a edição (gancho / cortes de silêncio)…")
    segs = edicao.plan(src, start, end, hook=hook_rng, cut_silence=cut_silence and info["has_audio"])
    total = edicao.duration(segs)
    params["segments"] = segs

    if words is None:
        words = []
        if captions and info["has_audio"]:
            progress(10, "Gerando legenda com IA… (no 1º uso baixa o modelo, ~500 MB, só uma vez)")
            try:
                words = transcribe.words_for(src, start, end)
            except Exception as e:  # legenda falhou: entrega o corte mesmo assim, sem legenda
                msg = str(e).splitlines()[0][:120] if str(e) else type(e).__name__
                progress(12, f"Legenda indisponível ({msg}). Seguindo sem legenda.")
                params["captions_error"] = msg
                words = []
    elif not captions:
        words = []
    # palavras: relativo ao início -> absoluto -> tempo do corte final (depois do gancho/cortes)
    words = edicao.remap_words([{"w": w["w"], "s": w["s"] + start, "e": w["e"] + start} for w in words], segs)

    # ---------- montagem: layout -> edição -> zoom -> legenda -> emojis -> logo
    inputs = ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src.resolve())]
    aud = "0:a:0" if info["has_audio"] else None
    if segs != [(round(start, 3), round(end, 3))]:
        graph += ";" + edicao.concat_graph(segs, start, "base", aud, "ed", "aed" if aud else None)
        aud = "aed" if aud else None
    else:
        graph += ";[base]null[ed]"

    peaks_out = []
    if zoom and peak is not None:
        off = 0.0
        for a_, b_ in segs:
            if a_ <= peak < b_:
                peaks_out.append(off + peak - a_)
            off += b_ - a_
    graph += ";" + edicao.zoom_graph("ed", "zm", peaks_out, W, H)
    params["zoom_at"] = [round(x, 2) for x in peaks_out]

    tmp = config.work_dir()
    ass_name = f"sub_{uuid.uuid4().hex[:8]}.ass"
    if words or title or handle:
        (tmp / ass_name).write_text(subtitles.build_ass(words, total, title, handle, cap_y, style=style),
                                    encoding="utf-8")
        graph += f";[zm]ass={ass_name}:fontsdir={_fonts_dir()}[sub]"
    else:
        graph += ";[zm]null[sub]"

    lg = logo or {}
    logo_path = Path(lg.get("path") or "")
    has_logo = bool(lg.get("path") and logo_path.exists())
    if has_logo:
        inputs += ["-loop", "1", "-t", f"{total:.3f}", "-i", str(logo_path.resolve())]

    ev = edicao.emoji_events(words) if (emojis and words) else []
    params["emoji_events"] = ev
    st = subtitles.style_from(style)
    cy = subtitles.caption_y(st["position"], cap_y)
    emoji_y = cy - st["size"] - 110 if cy > 500 else cy + st["size"] + 110
    e_inputs, e_graph = edicao.emoji_inputs_and_graph(ev, 2 if has_logo else 1, "sub", "emo", W // 2, emoji_y, total)
    inputs += e_inputs
    graph += ";" + e_graph

    if has_logo:
        size = max(0.06, min(0.4, float(lg.get("size", 0.18))))
        op = max(0.1, min(1.0, float(lg.get("opacity", 0.9))))
        x, y = LOGO_POS.get(lg.get("pos", "cima-dir"), LOGO_POS["cima-dir"])
        graph += (f";[1:v]scale={int(W * size)}:-1,format=rgba,colorchannelmixer=aa={op:.2f}[lg];"
                  f"[emo][lg]overlay={x}:{y}:shortest=1[v]")
    else:
        graph += ";[emo]null[v]"

    amap = (["-map", "[aed]"] if aud == "aed" else ["-map", "0:a:0?"])
    if info["has_audio"] and normalize:
        progress(15, "Ajustando o volume pro padrão das redes (-14 LUFS)…")
        ld = measure_loudness(src, start, dur)
        if ld:
            graph += (f";[{aud}]loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={ld['input_i']}:"
                      f"measured_TP={ld['input_tp']}:measured_LRA={ld['input_lra']}:"
                      f"measured_thresh={ld['input_thresh']}:offset={ld['target_offset']}:linear=true,"
                      f"aresample=48000[a]")
            amap = ["-map", "[a]"]

    if replace:
        dst = Path(replace)
    else:
        out_dir = Path(out_dir) if out_dir else config.cuts_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        name = out_name or f"{src.stem[:50]}_corte_{int(start // 60):02d}m{int(start % 60):02d}s"
        dst = out_dir / f"{name}.mp4"
        i = 2
        while dst.exists():
            dst = out_dir / f"{name} ({i}).mp4"
            i += 1
    tmp_out = dst.with_name(dst.stem + ".renderizando.mp4")

    cmd = [config.ffmpeg_bin(), "-y", "-hide_banner", *inputs,
           "-filter_complex", graph, "-map", "[v]", *amap,
           *config.encoder_args(quality), "-r", "30", "-t", f"{total:.3f}",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-map_metadata", "-1", "-movflags", "+faststart",
           "-progress", "pipe:1", "-nostats", str(tmp_out.resolve())]

    progress(20, "Renderizando…")
    # stderr vai pra um arquivo: lendo os dois por pipe, o ffmpeg trava quando enche o buffer do stderr
    # (no Windows o buffer é minúsculo e qualquer aviso de fonte/legenda enchia)
    import tempfile as _tf
    with _tf.TemporaryFile() as errf:
        proc = subprocess.Popen(cmd, cwd=tmp, stdout=subprocess.PIPE, stderr=errf, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace")
        for line in proc.stdout:
            m = re.match(r"out_time_us=(\d+)", line)
            if m and total > 0:
                p = int(m.group(1)) / 1e6 / total
                progress(20 + min(p, 1) * 78, f"Renderizando… {min(p, 1) * 100:.0f}%")
        proc.wait()
        errf.seek(0)
        err = errf.read().decode("utf-8", "replace")
    (tmp / ass_name).unlink(missing_ok=True)
    if proc.returncode != 0:
        tmp_out.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg falhou:\n" + err[-1500:])
    tmp_out.replace(dst)
    # textos de postagem por rede (título, legenda, hashtags); não atrapalha o corte se falhar
    params["creator"] = creator
    try:
        progress(99, "Escrevendo legendas e hashtags pras redes…")
        fala = " ".join(w["w"] for w in words)
        params["social"] = social.generate(title, quote or fala[:200], fala, creator, src.stem)
    except Exception as e:
        params["social_error"] = str(e)[:160]
    # "receita" do corte: permite revisar e regerar depois, pela galeria
    dst.with_suffix(".json").write_text(json.dumps(params, ensure_ascii=False, indent=1), encoding="utf-8")
    progress(100, "Corte pronto!")
    return dst


def saved_brand(preset: str | None = None) -> tuple[dict, dict | None]:
    """Estilo de legenda e logo do modelo de marca (o ativo, se não disser qual)."""
    from . import marca
    b = marca.get(preset)
    return b["style"], b["logo"]


def update_recipe(clip: str | Path, **kw) -> dict:
    """Acrescenta informações na receita do corte (ex: postagens, aprovado/descartado)."""
    p = Path(clip).with_suffix(".json")
    rec = recipe(clip) or {}
    rec.update(kw)
    p.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec


def recipe(clip: str | Path) -> dict | None:
    p = Path(clip).with_suffix(".json")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


PREVIEW_WORDS = "olha o que ele fez nessa jogada"


def preview_png(style: dict | None, src: str | Path | None = None, at: float | None = None,
                layout: str = "desfocado", title: str = "", handle: str = "", logo: dict | None = None) -> bytes:
    """Um quadro do corte com a legenda no estilo escolhido (mesmo motor do render final)."""
    tmp = config.work_dir()
    ws = PREVIEW_WORDS.split()
    words = [{"w": w, "s": i * 0.3, "e": i * 0.3 + 0.28} for i, w in enumerate(ws)]
    t_show = 0.3 * 5 + 0.1  # momento em que a 6ª palavra está em destaque
    if src and Path(src).exists():
        info = config.probe(src)
        at = min(max(0.0, at or info["duration"] * 0.3), max(0.0, info["duration"] - 0.5))
        lay = layout if layout != "dividida" else "desfocado"
        graph, cap_y = _filter(lay, info["width"], info["height"], None, "cima")
        inputs = ["-ss", f"{at:.2f}", "-i", str(Path(src).resolve())]
        graph = graph.replace("[0:v]", "[0:v]loop=loop=-1:size=1,setpts=N/30/TB,", 1) if "split" not in graph \
            else graph.replace("[0:v]split", "[0:v]loop=loop=-1:size=1,setpts=N/30/TB,split", 1)
    else:
        inputs = ["-f", "lavfi", "-i", f"gradients=s={W}x{H}:c0=0x10302F:c1=0x0E1A1B:x0=0:y0=0:x1={W}:y1={H}:d=3,fps=30"]
        graph, cap_y = "[0:v]null[base]", int(H * 0.68)
    name = f"prev_{uuid.uuid4().hex[:8]}"
    (tmp / f"{name}.ass").write_text(subtitles.build_ass(words, 3, title, handle, cap_y, style=style), encoding="utf-8")
    graph += f";[base]ass={name}.ass:fontsdir={_fonts_dir()}[sub]"
    lg = logo or {}
    if lg.get("path") and Path(lg["path"]).exists():
        size = max(0.06, min(0.4, float(lg.get("size", 0.18))))
        op = max(0.1, min(1.0, float(lg.get("opacity", 0.9))))
        x, y = LOGO_POS.get(lg.get("pos", "cima-dir"), LOGO_POS["cima-dir"])
        inputs += ["-i", str(Path(lg["path"]).resolve())]
        graph += (f";[1:v]scale={int(W * size)}:-1,format=rgba,colorchannelmixer=aa={op:.2f}[lg];"
                  f"[sub][lg]overlay={x}:{y}[v]")
    else:
        graph += ";[sub]null[v]"
    graph = graph.replace("[v]", "[vv]") + ";[vv]scale=360:640[v]"
    out = tmp / f"{name}.png"
    r = subprocess.run([config.ffmpeg_bin(), "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[v]",
                        "-ss", f"{t_show:.2f}", "-frames:v", "1", str(out)],
                       cwd=tmp, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (tmp / f"{name}.ass").unlink(missing_ok=True)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(r.stderr[-600:])
    data = out.read_bytes()
    out.unlink(missing_ok=True)
    return data

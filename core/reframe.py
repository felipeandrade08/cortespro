"""Reenquadramento inteligente pra 9:16.

- React: detecta as trocas de cena e, em cada cena, centraliza o recorte vertical no(s) rosto(s).
  Dentro da cena o recorte fica parado (fica profissional, sem "câmera tremendo").
- Podcast: plano aberto em cima + close embaixo em QUEM ESTÁ FALANDO. Quem fala é estimado pelo
  movimento da boca (região de baixo do rosto) e a troca respeita um tempo mínimo, pra não ficar piscando.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from . import facecam

SAMPLE_FPS = 5.0


def _frames(src: Path, start: float, end: float, fps: float = SAMPLE_FPS, width: int = 640):
    """Gera (t_relativo, frame_reduzido, escala) a `fps` quadros por segundo."""
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        return
    W = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1
    scale = width / W
    t = start
    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, int(round(src_fps / fps)))
    i = 0
    while t < end:
        ok, frame = cap.read()
        if not ok:
            break
        if i % step == 0:
            small = cv2.resize(frame, (width, int(frame.shape[0] * scale)))
            yield t - start, small, scale
        i += 1
        t = start + i / src_fps
    cap.release()


def _hist(frame: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
    return cv2.normalize(h, h).flatten()


def analyze(src: str | Path, start: float, end: float) -> dict:
    """Uma passada só pelo trecho: trocas de cena + rostos por quadro."""
    samples = []
    prev = None
    cuts = [0.0]
    for t, fr, scale in _frames(Path(src), start, end):
        h = _hist(fr)
        if prev is not None and cv2.compareHist(prev, h, cv2.HISTCMP_CORREL) < 0.55 and t - cuts[-1] > 0.8:
            cuts.append(t)
        prev = h
        gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        faces = [(x / scale, y / scale, w / scale, h_ / scale) for x, y, w, h_ in facecam.detect_faces(fr)]
        samples.append({"t": t, "faces": faces, "gray": gray, "scale": scale})
    return {"cuts": cuts, "samples": samples, "dur": end - start}


# ------------------------------------------------------------------ React

def react_plan(src: str | Path, start: float, end: float, src_w: int, src_h: int) -> list[tuple[float, float, float]]:
    """[(t0, t1, centro_x)] por cena. Sem rosto na cena: mantém a cena anterior (ou o centro)."""
    a = analyze(src, start, end)
    cuts = a["cuts"] + [a["dur"]]
    plan = []
    last_cx = src_w / 2
    for i in range(len(cuts) - 1):
        t0, t1 = cuts[i], cuts[i + 1]
        fs = [f for s in a["samples"] if t0 <= s["t"] < t1 for f in s["faces"]]
        if fs:
            # rosto dominante = o maior; se houver 2 perto, centraliza no meio dos dois
            fs.sort(key=lambda f: -f[2] * f[3])
            big = fs[0]
            cxs = [f[0] + f[2] / 2 for f in fs if f[2] * f[3] > 0.5 * big[2] * big[3]]
            cx = float(np.median(cxs))
            last_cx = cx
        else:
            cx = last_cx
        plan.append((t0, t1, cx))
    return plan


def piecewise(values: list[tuple[float, float, float]], default: float) -> str:
    """Expressão do ffmpeg que muda de valor em cada intervalo de tempo: if(lt(t,T1),V0,if(...))."""
    if not values:
        return f"{default:.0f}"
    expr = f"{values[-1][2]:.0f}"
    for t0, t1, v in reversed(values[:-1]):
        expr = f"if(lt(t\\,{t1:.2f})\\,{v:.0f}\\,{expr})"
    return expr


def react_filter(src: str | Path, start: float, end: float, src_w: int, src_h: int, W: int, H: int) -> str:
    cw = int(min(src_w, src_h * W / H)) // 2 * 2
    plan = react_plan(src, start, end, src_w, src_h)
    xs = [(t0, t1, max(0, min(src_w - cw, cx - cw / 2))) for t0, t1, cx in plan]
    x = piecewise(xs, (src_w - cw) / 2)
    return f"[0:v]crop={cw}:{src_h}:{x}:0,scale={W}:{H},setsar=1[base]"


# ------------------------------------------------------------------ Streamer (webcam + jogo)

def fullcam_scenes(src: str | Path, start: float, end: float, src_w: int, src_h: int,
                   cam: tuple, analysis: dict | None = None) -> list[tuple[float, float, float]]:
    """Cenas em que o streamer trocou pra câmera em tela cheia (no OBS): [(t0, t1, centro_x)].

    Nessas cenas o layout webcam+jogo mostraria a parede no lugar da webcam e o rosto cortado embaixo,
    então o corte troca pra um close vertical no rosto e volta quando o jogo volta.
    """
    a = analysis or analyze(src, start, end)
    cuts = a["cuts"] + [a["dur"]]
    bx, by, bw, bh = cam
    out = []
    for i in range(len(cuts) - 1):
        t0, t1 = cuts[i], cuts[i + 1]
        ss = [s for s in a["samples"] if t0 <= s["t"] < t1]
        if not ss or t1 - t0 < 0.6:
            continue
        big, in_cam = [], 0
        for s in ss:
            for f in s["faces"]:
                cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
                if bx <= cx <= bx + bw and by <= cy <= by + bh and f[3] < src_h * 0.24:
                    in_cam += 1
                elif f[3] >= src_h * 0.24:
                    big.append(cx)
        # maioria dos quadros com rosto grande fora da webcam, e a webcam sem rosto
        if len(big) >= max(1, len(ss) * 0.5) and in_cam <= len(ss) * 0.2:
            out.append((t0, t1, float(np.median(big))))
    # junta cenas vizinhas de câmera cheia
    merged = []
    for t0, t1, cx in out:
        if merged and abs(merged[-1][1] - t0) < 0.05:
            merged[-1] = (merged[-1][0], t1, (merged[-1][2] + cx) / 2)
        else:
            merged.append((t0, t1, cx))
    return merged


def has_big_face(analysis: dict, src_h: int) -> bool:
    return any(f[3] >= src_h * 0.24 for s in analysis["samples"] for f in s["faces"])


# ------------------------------------------------------------------ Podcast

def _people(samples: list[dict], src_w: int) -> list[dict]:
    """Agrupa os rostos detectados em "pessoas" pela posição (câmera de podcast é fixa)."""
    people: list[dict] = []
    for s in samples:
        for f in s["faces"]:
            cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
            for p in people:
                if abs(p["cx"] - cx) < max(f[2], p["w"]) * 0.8 and abs(p["cy"] - cy) < max(f[3], p["h"]) * 0.8:
                    p["boxes"].append(f)
                    n = len(p["boxes"])
                    p["cx"] += (cx - p["cx"]) / n
                    p["cy"] += (cy - p["cy"]) / n
                    p["w"] = max(p["w"], f[2])
                    p["h"] = max(p["h"], f[3])
                    break
            else:
                people.append({"cx": cx, "cy": cy, "w": f[2], "h": f[3], "boxes": [f]})
    n_samples = max(1, len(samples))
    # descarta "rostos" que aparecem pouco (falso positivo, gente passando)
    return [p for p in people if len(p["boxes"]) >= max(3, 0.2 * n_samples)]


def podcast_plan(src: str | Path, start: float, end: float, src_w: int, src_h: int, min_hold: float = 2.5):
    """Retorna (pessoas, [(t0, t1, idx_pessoa)]) com quem está falando em cada trecho."""
    a = analyze(src, start, end)
    samples = a["samples"]
    people = _people(samples, src_w)
    if not people:
        return [], []
    if len(people) == 1:
        return people, [(0.0, a["dur"], 0)]
    # movimento da boca: diferença entre quadros na metade de baixo de cada rosto
    act = np.zeros((len(samples), len(people)))
    for i in range(1, len(samples)):
        g0, g1, sc = samples[i - 1]["gray"], samples[i]["gray"], samples[i]["scale"]
        for j, p in enumerate(people):
            x0 = int((p["cx"] - p["w"] * 0.35) * sc)
            x1 = int((p["cx"] + p["w"] * 0.35) * sc)
            y0 = int((p["cy"] + p["h"] * 0.05) * sc)
            y1 = int((p["cy"] + p["h"] * 0.5) * sc)
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(g1.shape[1], x1), min(g1.shape[0], y1)
            if x1 > x0 and y1 > y0:
                act[i, j] = float(np.mean(cv2.absdiff(g0[y0:y1, x0:x1], g1[y0:y1, x0:x1])))
    # suaviza ~1,5 s e escolhe o mais "falante"; troca só depois de `min_hold` segundos
    k = max(1, int(1.5 * SAMPLE_FPS))
    sm = np.array([np.convolve(act[:, j], np.ones(k) / k, mode="same") for j in range(len(people))]).T
    segs = []
    cur, t_start = int(np.argmax(sm[0])) if len(sm) else 0, 0.0
    for i, s in enumerate(samples):
        best = int(np.argmax(sm[i]))
        if best != cur and s["t"] - t_start >= min_hold and sm[i, best] > sm[i, cur] * 1.25:
            segs.append((t_start, s["t"], cur))
            cur, t_start = best, s["t"]
    segs.append((t_start, a["dur"], cur))
    return people, segs


def podcast_filter(src: str | Path, start: float, end: float, src_w: int, src_h: int, W: int, H: int,
                   top_h: int = 810) -> tuple[str, int] | None:
    people, segs = podcast_plan(src, start, end, src_w, src_h)
    if not people:
        return None
    bot_h = H - top_h
    # close: recorte com a proporção da área de baixo, ~3x a altura do rosto
    fh = max(p["h"] for p in people)
    ch = int(min(src_h, fh * 3.0)) // 2 * 2
    cw = int(min(src_w, ch * W / bot_h)) // 2 * 2
    ch = int(min(ch, cw * bot_h / W)) // 2 * 2

    def clampx(p):
        return max(0, min(src_w - cw, p["cx"] - cw / 2))

    def clampy(p):
        return max(0, min(src_h - ch, p["cy"] - ch * 0.42))

    xs = [(t0, t1, clampx(people[i])) for t0, t1, i in segs]
    ys = [(t0, t1, clampy(people[i])) for t0, t1, i in segs]
    x = piecewise(xs, (src_w - cw) / 2)
    y = piecewise(ys, (src_h - ch) / 2)
    graph = (f"[0:v]split=2[pw][pc];"
             f"[pw]scale={W}:{top_h}:force_original_aspect_ratio=increase,crop={W}:{top_h},setsar=1[wide];"
             f"[pc]crop={cw}:{ch}:{x}:{y},scale={W}:{bot_h},setsar=1[close];"
             f"[wide][close]vstack=inputs=2[base]")
    return graph, top_h

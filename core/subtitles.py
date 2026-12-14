"""Legendas automáticas com Whisper (local, grátis) no estilo TikTok: 2-3 palavras, palavra atual destacada."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import config

_MODEL = None
_MODEL_NAME = None


def _model():
    global _MODEL, _MODEL_NAME
    name = config.load()["whisper_model"]
    if _MODEL is None or _MODEL_NAME != name:
        from faster_whisper import WhisperModel
        from . import hardware
        gpu = hardware.cuda_ok()
        _MODEL = WhisperModel(name, device="cuda" if gpu else "cpu",
                              compute_type="float16" if gpu else "int8")
        _MODEL_NAME = name
    return _MODEL


def transcribe_words(path: str | Path, start: float, end: float) -> list[dict]:
    """Transcreve só o trecho do corte. Retorna [{w, s, e}] com tempos relativos ao início do corte."""
    wav = config.work_dir() / f"seg_{abs(hash((str(path), start, end)))}.wav"
    subprocess.run([config.ffmpeg_bin(), "-y", "-v", "error", "-ss", str(start), "-t", str(end - start),
                    "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
    try:
        try:
            return _run(wav)
        except RuntimeError as e:  # GPU sem as libs CUDA (cuBLAS/cuDNN) -> tenta na CPU
            if "cuda" not in str(e).lower() and "cublas" not in str(e).lower() and "cudnn" not in str(e).lower():
                raise
            global _MODEL
            from faster_whisper import WhisperModel
            from . import hardware
            hardware.gpu_failed()
            _MODEL = WhisperModel(config.load()["whisper_model"], device="cpu", compute_type="int8")
            return _run(wav)
    finally:
        wav.unlink(missing_ok=True)


def _run(wav: Path) -> list[dict]:
    from .transcribe import load_wav
    segs, _ = _model().transcribe(load_wav(wav), language=config.load()["whisper_language"],
                                  word_timestamps=True, vad_filter=True, beam_size=5)
    words = []
    for seg in segs:
        for w in seg.words or []:
            t = w.word.strip()
            if t:
                words.append({"w": t, "s": float(w.start), "e": float(w.end)})
    return words


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(t: str) -> str:
    return t.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


# ------------------------------------------------------------------ estilos de legenda

FONTS_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts" / "legenda"


def fonts() -> list[dict]:
    """Fontes de legenda que vêm com o app (todas com licença livre)."""
    try:
        return json.loads((FONTS_DIR / "fontes.json").read_text(encoding="utf-8"))
    except Exception:
        return []


DEFAULT_STYLE = {
    "font": "bangers",       # id de fonts()
    "mode": "destaque",      # destaque | classico | palavra | letra (música: palavra com efeito fantasma)
    "size": 92,              # px na tela 1080x1920
    "color": "#FFFFFF",      # cor do texto
    "highlight": "#F2E34B",  # cor da palavra falada (modo destaque)
    "outline": 7,            # contorno preto
    "position": "auto",      # auto (depende do layout) | cima | meio | baixo
    "words": 3,              # palavras por vez (1 a 5)
    "upper": True,
}


def style_from(d: dict | None) -> dict:
    st = dict(DEFAULT_STYLE)
    if d:
        st.update({k: v for k, v in d.items() if k in DEFAULT_STYLE and v not in (None, "")})
    st["size"] = int(max(40, min(160, float(st["size"]))))
    st["words"] = int(max(1, min(5, int(st["words"]))))
    st["outline"] = int(max(0, min(14, int(st["outline"]))))
    return st


def _family(font_id: str) -> str:
    for f in fonts():
        if f["id"] == font_id:
            return f["family"]
    return "Arial Black"


def _ass_color(hexc: str, alpha: int = 0) -> str:
    h = hexc.lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def caption_y(position: str, auto_y: int, H: int | None = None) -> int:
    H = H or config.OUT_H
    return {"cima": int(H * 0.24), "meio": int(H * 0.5), "baixo": int(H * 0.76)}.get(position, auto_y)


def group_words(words: list[dict], per: int) -> list[list[dict]]:
    """Quebra em grupos de até `per` palavras, cortando também nas pausas e no fim das frases."""
    groups, cur = [], []
    for i, w in enumerate(words):
        if cur and (len(cur) >= per or w["s"] - cur[-1]["e"] > 0.6 or cur[-1]["w"][-1:] in ".!?…"):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def build_ass(words: list[dict], duration: float, title: str = "", handle: str = "",
              caption_y_auto: int = 1250, words_per_line: int | None = None, style: dict | None = None,
              W: int | None = None, H: int | None = None) -> str:
    """Gera o .ass com: título no topo, @ marca d'água e legenda no estilo escolhido."""
    st = style_from(style)
    if words_per_line:
        st["words"] = words_per_line
    W, H = W or config.OUT_W, H or config.OUT_H
    fam = _family(st["font"])
    col, hl = _ass_color(st["color"]), _ass_color(st["highlight"])
    y = caption_y(st["position"], caption_y_auto, H)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{fam},{st['size']},{col},{col},&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,{st['outline']},3,5,60,60,0,1
Style: Title,{fam},64,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,1,0,3,18,0,8,70,70,90,1
Style: Handle,{fam},40,&H50FFFFFF,&H50FFFFFF,&H64000000,&H00000000,0,0,0,0,100,100,1,0,1,2,0,2,40,40,70,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    if title:
        lines.append(f"Dialogue: 2,{_ts(0)},{_ts(duration)},Title,,0,0,0,,{_esc(title.upper())}")
    if handle:
        h = handle if handle.startswith("@") else "@" + handle
        lines.append(f"Dialogue: 1,{_ts(0)},{_ts(duration)},Handle,,0,0,0,,{_esc(h)}")

    up = (lambda t: t.upper()) if st["upper"] else (lambda t: t)
    pos = rf"{{\an5\pos({W // 2},{y})}}"
    pop = r"{\fscx80\fscy80\t(0,90,\fscx100\fscy100)}"
    HL = "{\\c" + hl[:-0 or None].replace("&H00", "&H", 1) + "&\\fscx122\\fscy122}"
    NORMAL = "{\\c" + col.replace("&H00", "&H", 1) + "&\\fscx100\\fscy100}"
    mode = st["mode"]
    # cada palavra fica na tela até a próxima começar, se a pausa for curta (evita a legenda piscar)
    words = [dict(w) for w in words]
    for i in range(len(words) - 1):
        gap = words[i + 1]["s"] - words[i]["e"]
        if 0 < gap < 0.6:
            words[i]["e"] = words[i + 1]["s"]
    if mode == "letra":
        # música: uma palavra por vez no meio, que entra desfocada e grande e "assenta"; um eco dela se
        # expande e some atrás (o efeito das edits de letra do TikTok)
        for i, cur in enumerate(words):
            s0 = cur["s"]
            nxt = words[i + 1]["s"] if i + 1 < len(words) else cur["e"] + 0.5
            e0 = nxt if nxt - cur["e"] < 1.2 else cur["e"] + 0.35
            t = _esc(up(cur["w"]))
            p0 = rf"\an5\pos({W // 2},{y})"
            lines.append(rf"Dialogue: 0,{_ts(s0)},{_ts(e0)},Cap,,0,0,0,,{{{p0}\bord9\blur14\shad0\3c&H000000&\1a&HFF&\3a&H88&}}{t}")
            lines.append(rf"Dialogue: 1,{_ts(s0)},{_ts(min(e0, s0 + 0.45))},Cap,,0,0,0,,"
                         rf"{{{p0}\bord0\shad0\blur4\fscx150\fscy150\alpha&HA0&\t(0,420,\fscx250\fscy250\alpha&HFF&)}}{t}")
            lines.append(rf"Dialogue: 2,{_ts(s0)},{_ts(e0)},Cap,,0,0,0,,"
                         rf"{{{p0}\bord0\shad0\fscx132\fscy132\blur9\alpha&H90&\t(0,210,\fscx100\fscy100\blur0\alpha&H00&)}}{t}")
        return head + "\n".join(lines) + "\n"
    for group in group_words(words, 1 if mode == "palavra" else st["words"]):
        g_end = group[-1]["e"]
        if mode == "classico":
            txt = " ".join(_esc(up(g["w"])) for g in group)
            lines.append(f"Dialogue: 0,{_ts(group[0]['s'])},{_ts(max(g_end, group[0]['s'] + 0.3))},Cap,,0,0,0,,{pos}{pop}{txt}")
            continue
        for j, cur in enumerate(group):
            s0 = cur["s"]
            e0 = group[j + 1]["s"] if j + 1 < len(group) else cur["e"]
            if mode == "palavra":
                txt = HL + _esc(up(cur["w"]))
            else:
                txt = " ".join((HL if k == j else NORMAL) + _esc(up(g["w"])) for k, g in enumerate(group))
            lines.append(f"Dialogue: 0,{_ts(s0)},{_ts(max(e0, s0 + 0.08))},Cap,,0,0,0,,{pos}{pop if j == 0 else ''}{txt}")
    return head + "\n".join(lines) + "\n"

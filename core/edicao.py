"""Edição automática do corte: deixa o vídeo mais "de rede social" sem trabalho manual.

- Gancho: os primeiros ~3 s mostram o melhor momento e depois o corte começa do início
  (segura quem está rolando o feed).
- Cortar silêncios: pausas longas dentro do corte são removidas (fica mais dinâmico).
- Zoom de impacto: a imagem dá um "punch-in" rápido no pico (grito, jogada).
- Emojis: aparecem sozinhos quando certas palavras são ditas (KKKK → 😂, absurdo → 🔥...).

Tudo trabalha com uma LISTA DE EDIÇÃO: trechos do vídeo original, em ordem, que viram o corte final.
"""
from __future__ import annotations

import math
import re
import subprocess
import unicodedata
from pathlib import Path

import numpy as np

from . import config

EMOJI_DIR = Path(__file__).resolve().parent.parent / "static" / "emoji"

# palavra (sem acento, minúscula) -> emoji (arquivo Twemoji)
EMOJI_RULES = [
    (r"^(k{3,}|(ha){2,}h?|(he){2,}|(rs){2,}|kkk\w*)$", "1f602"),
    (r"^(fogo|insano|insana|absurdo|absurda|brabo|braba|monstro|incrivel|pica|lenda)$", "1f525"),
    (r"^(morreu|morri|morto|morta|mataram|matou|eliminado)$", "1f480"),
    (r"^(socorro|medo|assustei|susto|cagaco)$", "1f628"),
    (r"^(acredito|mds|deus|caramba|nossa|meudeus)$", "1f631"),
    (r"^(ganhei|ganhamos|vitoria|campeao|campeoes|gol|golaco|vencemos)$", "1f3c6"),
    (r"^(dinheiro|pix|grana|milhao|milhoes|rico|reais|dolar|dolares)$", "1f4b0"),
    (r"^(amo|amor|coracao|apaixonado|lindo|linda)$", "2764"),
    (r"^(chorei|chorando|triste|tristeza)$", "1f62d"),
    (r"^(olha|olhem|ve|veja|repara)$", "1f440"),
    (r"^(sera|pensa|pensando|hmm+|ideia)$", "1f914"),
    (r"^(parabens|perfeito|perfeita|aplausos|boa)$", "1f44f"),
    (r"^(explodiu|explosao|bomba|bum|boom)$", "1f4a5"),
    (r"^(corre|correndo|rapido|voando|fugiu)$", "1f4a8"),
    (r"^(raiva|odio|irritado|puto|puta)$", "1f621"),
    (r"^(vergonha|vergonhoso|constrangedor)$", "1f633"),
    (r"^(estilo|chave|tranquilo|suave|facil)$", "1f60e"),
    (r"^(mindblow|surreal|inacreditavel|impossivel)$", "1f92f"),
]


def _plain(w: str) -> str:
    w = unicodedata.normalize("NFKD", w.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", w)


# ------------------------------------------------------------------ silêncios

def silences(src: str | Path, a: float, b: float, noise_db: float = -35, min_len: float = 0.7) -> list[tuple[float, float]]:
    """Silêncios dentro de [a, b], em tempo absoluto do vídeo."""
    r = subprocess.run([config.ffmpeg_bin(), "-hide_banner", "-nostats", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
                        "-i", str(src), "-vn", "-af", f"silencedetect=noise={noise_db}dB:d={min_len}", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out, cur = [], None
    for line in r.stderr.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            cur = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and cur is not None:
            out.append((a + cur, a + float(m.group(1))))
            cur = None
    if cur is not None:
        out.append((a + cur, b))
    return out


def peak_in(src: str | Path, a: float, b: float) -> float | None:
    """Instante mais alto (grito/explosão) dentro de [a, b], em tempo absoluto."""
    sr, hop = 8000, 0.1
    r = subprocess.run([config.ffmpeg_bin(), "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src),
                        "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True)
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768
    n = int(sr * hop)
    if len(x) < n * 5:
        return None
    x = x[: len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt((x * x).mean(axis=1)) + 1e-9)
    if db.max() - np.median(db) < 8:  # sem pico de verdade: não dá zoom à toa
        return None
    return a + float(np.argmax(db)) * hop


# ------------------------------------------------------------------ lista de edição

def plan(src: str | Path, start: float, end: float, *, hook: tuple[float, float] | None = None,
         cut_silence: bool = False) -> list[tuple[float, float]]:
    """Trechos (início, fim) do vídeo original, na ordem em que entram no corte."""
    main = [(start, end)]
    if cut_silence:
        keep, cur = [], start
        pad = 0.18  # respiro antes/depois de cada fala
        for s, e in silences(src, start, end):
            if s <= start + 0.05 or e >= end - 0.05:  # silêncio na borda: o corte já começa/termina na fala
                continue
            if s + pad - cur > 0.3:
                keep.append((cur, s + pad))
            cur = max(cur, e - pad)
        keep.append((cur, end))
        kept = sum(b - a for a, b in keep)
        if keep and kept >= (end - start) * 0.6:  # não deixa o corte "picotado" demais
            main = keep
    segs = list(main)
    if hook:
        hs, he = hook
        if hs - start > 4 and he - hs >= 1.5:  # gancho só faz sentido se o melhor momento não está já no começo
            segs = [(hs, he)] + segs
    return [(round(a, 3), round(b, 3)) for a, b in segs]


def duration(segs: list[tuple[float, float]]) -> float:
    return sum(b - a for a, b in segs)


def remap_words(words_abs: list[dict], segs: list[tuple[float, float]]) -> list[dict]:
    """Palavras em tempo absoluto -> tempo do corte final (uma palavra do gancho aparece 2 vezes)."""
    out, off = [], 0.0
    for a, b in segs:
        for w in words_abs:
            if w["e"] > a and w["s"] < b:
                out.append({"w": w["w"], "s": off + max(0.0, w["s"] - a), "e": off + min(b, w["e"]) - a})
        off += b - a
    return out


def remap_time(t: float, segs: list[tuple[float, float]]) -> float | None:
    """Primeira vez que o instante t (absoluto) aparece no corte final."""
    off = 0.0
    for a, b in segs:
        if a <= t < b:
            return off + t - a
        off += b - a
    return None


def emoji_events(words: list[dict], max_n: int = 5, gap: float = 2.5) -> list[tuple[float, str]]:
    """(tempo no corte, código do emoji) — no máximo um a cada `gap` s."""
    ev: list[tuple[float, str]] = []
    rules = [(re.compile(rx), code) for rx, code in EMOJI_RULES]
    words = sorted(words, key=lambda w: w["s"])
    for i, w in enumerate(words):
        p = _plain(w["w"])
        if p in ("deus", "acredito") and i > 0 and _plain(words[i - 1]["w"]) not in ("meu", "nao"):
            continue  # só "meu deus" / "não acredito"
        for rx, code in rules:
            if rx.match(p) and (EMOJI_DIR / f"{code}.png").exists():
                if not ev or w["s"] - ev[-1][0] >= gap:
                    ev.append((w["s"], code))
                break
        if len(ev) >= max_n:
            break
    return ev


# ------------------------------------------------------------------ pedaços de filtro (ffmpeg)

def concat_graph(segs: list[tuple[float, float]], t0: float, vin: str, ain: str | None,
                 vout: str, aout: str | None) -> str:
    """trim + concat dos trechos (tempos relativos à entrada que começa em t0)."""
    parts, labels = [], []
    k = len(segs)
    vs = f"[{vin}]split={k}" + "".join(f"[ev{i}]" for i in range(k)) if k > 1 else f"[{vin}]null[ev0]"
    parts.append(vs)
    if ain:
        parts.append(f"[{ain}]asplit={k}" + "".join(f"[ea{i}]" for i in range(k)) if k > 1 else f"[{ain}]anull[ea0]")
    for i, (a, b) in enumerate(segs):
        ra, rb = a - t0, b - t0
        parts.append(f"[ev{i}]trim=start={ra:.3f}:end={rb:.3f},setpts=PTS-STARTPTS[tv{i}]")
        labels.append(f"[tv{i}]")
        if ain:
            parts.append(f"[ea{i}]atrim=start={ra:.3f}:end={rb:.3f},asetpts=PTS-STARTPTS[ta{i}]")
            labels.append(f"[ta{i}]")
    parts.append("".join(labels) + f"concat=n={k}:v=1:a={1 if ain else 0}[{vout}]" + (f"[{aout}]" if ain else ""))
    return ";".join(parts)


def zoom_graph(vin: str, vout: str, peaks: list[float], W: int, H: int, fps: int = 30, amount: float = 0.13) -> str:
    """Punch-in suave (curva de sino de ~0,7 s) em cada pico."""
    if not peaks:
        return f"[{vin}]null[{vout}]"
    z = "+".join(f"{amount}*exp(-pow((it-{p:.2f})/0.28\\,2))" for p in peaks)
    # fps antes do zoompan: ele solta 1 quadro por quadro de entrada no fps dele; com live em 60 fps o vídeo
    # saía 2x mais lento que o áudio (câmera lenta e fala fora de sincronia)
    return (f"[{vin}]fps={fps},zoompan=z='1+{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={fps},"
            f"setsar=1[{vout}]")


def emoji_inputs_and_graph(events: list[tuple[float, str]], first_input: int, vin: str, vout: str,
                           x_center: int, y_center: int, dur: float, size: int = 170) -> tuple[list[str], str]:
    """Entradas (-i png) e filtros pra mostrar cada emoji por ~1,2 s com um "pulo" na entrada."""
    if not events:
        return [], f"[{vin}]null[{vout}]"
    inputs, parts, cur = [], [], vin
    for i, (t, code) in enumerate(events):
        idx = first_input + i
        inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(EMOJI_DIR / f"{code}.png")]
        nxt = vout if i == len(events) - 1 else f"emo{i}"
        a, b = t, t + 1.2
        parts.append(f"[{idx}:v]scale={size}:{size},format=rgba[em{i}]")
        y = f"{y_center - size // 2}-28*exp(-pow((t-{a:.2f})/0.09\\,2))"
        parts.append(f"[{cur}][em{i}]overlay=x={x_center - size // 2}:y='{y}':enable='between(t\\,{a:.2f}\\,{b:.2f})'"
                     f":shortest=0:eof_action=pass[{nxt}]")
        cur = nxt
    return inputs, ";".join(parts)

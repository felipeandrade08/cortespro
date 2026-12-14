"""Vídeo com música ("letra animada"): a música toca, a letra aparece palavra por palavra no meio da tela e
as cenas de fundo trocam no ritmo, com movimento de câmera e cor de cinema.

Monta um projeto normal do editor, então tudo fica editável depois (letra, cenas, cortes, cor, estilo).
"""
from __future__ import annotations

import difflib
import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Callable

import numpy as np

from . import config, projeto, subtitles

PACES = {"calmo": 7.0, "medio": 4.0, "rapido": 2.2}  # segundos por cena (mais ou menos, cai na batida)
LOOKS = {"por-do-sol": "quente", "cinema": "cinema", "noite": "frio", "vivo": "vivo", "original": "nenhum"}
MOVES = ["zoom_in", "pan_right", "zoom_out", "pan_left"]
LETRA_STYLE = {"font": "anton", "size": 84, "color": "#FFFFFF", "highlight": "#FFFFFF", "outline": 0,
               "position": "meio", "words": 1, "mode": "letra", "upper": True}


# ------------------------------------------------------------------ áudio

def _pcm(path: str | Path, start: float = 0.0, dur: float | None = None, sr: int = 11025) -> np.ndarray:
    cmd = [config.ffmpeg_bin(), "-v", "error", "-ss", f"{start:.3f}"]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, timeout=600).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def energy(path: str | Path, hop: float = 0.05) -> np.ndarray:
    """Volume (RMS) a cada 50 ms, da música inteira."""
    sr = 11025
    a = _pcm(path, sr=sr)
    n = int(sr * hop)
    if len(a) < n:
        return np.zeros(1)
    a = a[: len(a) // n * n].reshape(-1, n)
    return np.sqrt((a ** 2).mean(axis=1))


def beats(path: str | Path, start: float, dur: float, hop: float = 0.05) -> list[float]:
    """Batidas (ataques) do trecho, em segundos a partir de `start`: picos do fluxo espectral."""
    sr = 11025
    a = _pcm(path, start, dur, sr)
    n = int(sr * hop)
    if len(a) < n * 4:
        return []
    frames = a[: len(a) // n * n].reshape(-1, n) * np.hanning(n)
    spec = np.abs(np.fft.rfft(frames, axis=1))
    flux = np.maximum(0, np.diff(np.log1p(spec), axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    k = 5
    smooth = np.convolve(flux, np.ones(k) / k, mode="same")
    thr = smooth + flux.std() * 0.5
    out = []
    for i in range(1, len(flux) - 1):
        if flux[i] > thr[i] and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]:
            t = i * hop
            if not out or t - out[-1] > 0.25:
                out.append(round(t, 3))
    return out


def best_section(path: str | Path, length: float, total: float | None = None) -> float:
    """Início do trecho mais animado (normalmente o refrão), pra quando a pessoa não escolhe."""
    e = energy(path)
    hop = 0.05
    total = total or len(e) * hop
    if total <= length + 1:
        return 0.0
    w = int(length / hop)
    cs = np.concatenate([[0], np.cumsum(e)])
    means = (cs[w:] - cs[:-w]) / w
    # evita começar colado no início e prefere entrar onde a música "sobe"
    starts = np.arange(len(means)) * hop
    means = means * np.where(starts < 4, 0.85, 1.0)
    i = int(np.argmax(means))
    t = i * hop
    # recua até um ataque/pausa próximo pra não começar no meio de uma palavra
    lo = max(0, i - int(1.5 / hop))
    j = lo + int(np.argmin(e[lo:i + 1])) if i > lo else i
    return round(max(0.0, min(j * hop, total - length)), 2)


# ------------------------------------------------------------------ letra

def transcribe_lyrics(path: str | Path, start: float, dur: float) -> list[dict]:
    """Letra com tempo de cada palavra (relativo ao ARQUIVO). O Whisper ouve melhor a voz com o grave cortado."""
    tmp = config.work_dir() / "letra.wav"
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(path),
                    "-af", "highpass=f=180,lowpass=f=6000,dynaudnorm", "-ac", "1", "-ar", "16000", str(tmp)],
                   check=True, capture_output=True)
    from . import transcribe
    audio = transcribe.load_wav(tmp)
    segs, _ = subtitles._model().transcribe(audio, language=config.load()["whisper_language"], word_timestamps=True,
                                            vad_filter=True, beam_size=5, condition_on_previous_text=False)
    out = []
    for seg in segs:
        for w in seg.words or []:
            if w.word.strip():
                out.append({"w": w.word.strip(), "s": round(start + float(w.start), 3), "e": round(start + float(w.end), 3)})
    tmp.unlink(missing_ok=True)
    return out


def _norm(w: str) -> str:
    w = unicodedata.normalize("NFKD", w.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", w)


def align_lyrics(text: str, heard: list[dict], start: float, end: float) -> list[dict]:
    """Encaixa a letra colada pela pessoa nos tempos que o Whisper ouviu.

    As palavras que batem servem de âncora; as que o Whisper errou ou não ouviu ganham tempo distribuído
    entre as âncoras vizinhas. Assim a letra fica certinha e no ritmo."""
    toks = [t for t in re.split(r"\s+", text.strip()) if t]
    if not toks:
        return []
    if not heard:  # sem nada ouvido: espalha a letra igualmente no trecho
        step = (end - start) / len(toks)
        return [{"w": t, "s": round(start + i * step, 3), "e": round(start + (i + 0.85) * step, 3)} for i, t in enumerate(toks)]
    a, b = [_norm(t) for t in toks], [_norm(h["w"]) for h in heard]
    times: list[tuple[float, float] | None] = [None] * len(toks)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            h = heard[blk.b + k]
            times[blk.a + k] = (h["s"], h["e"])
    # preenche os buracos entre âncoras
    i = 0
    while i < len(toks):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(toks) and times[j] is None:
            j += 1
        t0 = times[i - 1][1] if i > 0 else max(start, heard[0]["s"] - 0.4 * (j - i))
        t1 = times[j][0] if j < len(toks) else min(end, heard[-1]["e"] + 0.4 * (j - i))
        t1 = max(t1, t0 + 0.12 * (j - i))
        step = (t1 - t0) / (j - i)
        for k in range(i, j):
            s = t0 + (k - i) * step
            times[k] = (s, s + step * 0.9)
        i = j
    return [{"w": t, "s": round(s, 3), "e": round(max(e, s + 0.08), 3)} for t, (s, e) in zip(toks, times)]


# ------------------------------------------------------------------ cenas

def scene_cuts(path: str | Path, start: float, dur: float, pace: str = "medio") -> list[float]:
    """Onde trocar de cena (segundos desde o início do trecho), sempre numa batida perto do ritmo escolhido."""
    every = PACES.get(pace, 4.0)
    bt = beats(path, start, dur)
    cuts, t = [0.0], 0.0
    while t + every < dur - every * 0.5:
        target = t + every
        near = [x for x in bt if abs(x - target) < every * 0.35]
        nxt = min(near, key=lambda x: abs(x - target)) if near else target
        cuts.append(round(nxt, 3))
        t = nxt
    return cuts + [round(dur, 3)]


# ------------------------------------------------------------------ montar o projeto

def build(pid: str, song_mid: str, bg_mids: list[str], start: float | None = None, length: float = 30.0,
          pace: str = "medio", look: str = "por-do-sol", lyrics: str = "", progress: Callable | None = None) -> dict:
    progress = progress or (lambda p, m: None)
    p = projeto.load(pid)
    song = projeto.media_of(p, song_mid)
    bgs = [projeto.media_of(p, m) for m in bg_mids if m != song_mid]
    bgs = [m for m in bgs if m["kind"] in ("video", "image")]
    if not bgs:
        raise ValueError("Escolha pelo menos um vídeo ou imagem de fundo.")
    length = max(5.0, min(float(length), song["dur"]))
    progress(5, "Procurando o melhor trecho da música…")
    if start is None:
        start = best_section(song["path"], length, song["dur"])
    start = max(0.0, min(float(start), song["dur"] - length))
    end = start + length
    progress(15, "Ouvindo a letra…")
    try:
        heard = transcribe_lyrics(song["path"], start, length)
    except Exception as e:
        print(f"[musica] sem letra do Whisper: {e}", flush=True)
        heard = []
    words = align_lyrics(lyrics, heard, start, end) if lyrics.strip() else heard
    song["words"] = words
    song["words_ouvidas"] = heard
    progress(70, "Cortando as cenas no ritmo…")
    cuts = scene_cuts(song["path"], start, length, pace)
    main = []
    for k in range(len(cuts) - 1):
        m = bgs[k % len(bgs)]
        d = cuts[k + 1] - cuts[k]
        c = projeto.clip_for(m)
        if m["kind"] == "video":
            # pega um pedaço diferente do vídeo a cada vez que ele volta
            uses = k // len(bgs)
            span = max(0.0, m["dur"] - d)
            off = (uses * d * 1.7) % span if span > 0 else 0.0
            c["in"], c["out"] = round(off, 3), round(min(m["dur"], off + d), 3)
            if c["out"] - c["in"] < d - 0.01:  # vídeo menor que a cena: desacelera um pouco pra cobrir
                c["speed"] = round(max(0.5, (c["out"] - c["in"]) / d), 3)
        else:
            c["out"] = round(d, 3)
        c.update({"fit": "cover", "effect": LOOKS.get(look, "quente"), "mute": True, "move": MOVES[k % len(MOVES)],
                  "fade_in": 0.25 if k == 0 else 0.0, "fade_out": 0.4 if k == len(cuts) - 2 else 0.0})
        c["transform"]["scale"] = 1.0
        main.append(c)
    sc = projeto.clip_for(song)
    sc.update({"in": round(start, 3), "out": round(end, 3), "start": 0.0, "fade_in": 0.3, "fade_out": 1.2, "volume": 1.0})
    p["tracks"] = {"main": main, "overlay": [], "titles": [], "audio": [sc]}
    p["captions"] = {"enabled": True, "style": subtitles.style_from(LETRA_STYLE)}
    p["format"] = "9:16"
    progress(100, "Pronto!")
    return projeto.save(p)


def resync(pid: str, mid: str, lyrics: str) -> dict:
    """A pessoa colou a letra certa no editor: encaixa nos tempos ouvidos daquele trecho."""
    p = projeto.load(pid)
    m = projeto.media_of(p, mid)
    clips = [c for c in p["tracks"]["audio"] + p["tracks"]["main"] if c["media"] == mid]
    if not clips:
        raise ValueError("Essa música não está na linha do tempo.")
    a, b = min(c["in"] for c in clips), max(c["out"] for c in clips)
    heard = m.get("words_ouvidas") or [w for w in m.get("words") or [] if a <= w["s"] < b]
    if not m.get("words_ouvidas"):
        m["words_ouvidas"] = heard
    m["words"] = align_lyrics(lyrics, heard, a, b)
    return projeto.save(p)

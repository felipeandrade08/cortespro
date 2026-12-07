"""Detecção de melhores momentos pelo áudio (gritos, risadas, hype) + ajuste nas pausas de fala.

Funciona em lives de várias horas sem estourar memória: o áudio é lido em streaming
e reduzido a um valor de energia a cada 0,25 s.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

import numpy as np

from . import chat, config

SR = 16000
HOP = 0.25  # segundos por amostra de energia


def energy_curve(path: str | Path, progress: Callable[[float, str], None] | None = None) -> np.ndarray:
    """Retorna a curva de volume (dB) do áudio, uma amostra a cada HOP segundos."""
    progress = progress or (lambda p, m: None)
    dur = config.probe(path)["duration"] or 1
    hop_n = int(SR * HOP)
    chunk_bytes = hop_n * 2 * 400  # ~100 s por leitura
    proc = subprocess.Popen(
        [config.ffmpeg_bin(), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR),
         "-f", "s16le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    vals: list[np.ndarray] = []
    leftover = b""
    read_s = 0.0
    while True:
        buf = proc.stdout.read(chunk_bytes)
        if not buf:
            break
        buf = leftover + buf
        n = (len(buf) // (hop_n * 2)) * hop_n * 2
        leftover = buf[n:]
        if n == 0:
            continue
        x = np.frombuffer(buf[:n], dtype=np.int16).astype(np.float32) / 32768.0
        x = x.reshape(-1, hop_n)
        rms = np.sqrt(np.mean(x * x, axis=1) + 1e-10)
        vals.append(20 * np.log10(rms))
        read_s += len(rms) * HOP
        progress(min(read_s / dur * 100, 99), f"Analisando áudio… {read_s / 60:.0f}/{dur / 60:.0f} min")
    proc.wait()
    if not vals:
        raise RuntimeError("Não foi possível ler o áudio do vídeo (o arquivo tem áudio?).")
    return np.concatenate(vals)


def _smooth(x: np.ndarray, n: int) -> np.ndarray:
    if n <= 1 or len(x) < n:
        return x.copy()
    k = np.ones(n) / n
    return np.convolve(x, k, mode="same")


def _norm(x: np.ndarray) -> np.ndarray:
    """Escala robusta: mediana -> 0, topo do vídeo -> ~1."""
    lo = np.median(x)
    hi = np.percentile(x, 99.5)
    return np.clip((x - lo) / (hi - lo + 1e-9), 0, None)


class Signals:
    """Curvas por instante (a cada HOP s): áudio, chat e a combinação dos dois."""

    def __init__(self, db, floor, audio, chat_s, details, score):
        self.db, self.floor, self.audio, self.chat_s, self.details, self.score = db, floor, audio, chat_s, details, score
        self.total = len(db) * HOP
        # Quanto o áudio "varia" de verdade: áudio sem picos (só conversa/ruído) não deve mandar na escolha.
        self.audio_strength = float(np.clip((np.percentile(db, 99.5) - floor - 4) / 10, 0, 1))

    def weighted(self) -> np.ndarray:
        """Áudio+chat já com o peso do áudio ajustado pela força real dele."""
        a = self.audio * self.audio_strength
        return 0.4 * a + 0.6 * self.chat_s if self.chat_s is not None else a


def signals(path: str | Path, clip_len: float = 30.0,
            progress: Callable[[float, str], None] | None = None, use_chat: bool = True) -> Signals:
    db = energy_curve(path, progress)
    total = len(db) * HOP
    clip_len = max(5.0, min(clip_len, total))
    win = max(1, int(clip_len / HOP))

    # ---- áudio: picos curtos (gritos/risadas) + energia sustentada na janela do corte
    floor = np.median(db)
    spread = np.percentile(db, 90) - floor + 1e-6
    z = (db - floor) / spread
    spikes = np.clip(z - 1.0, 0, None) ** 2
    audio = _norm(0.6 * _smooth(_smooth(spikes, int(3 / HOP)), win) * 3 + 0.4 * _smooth(z, win))

    # ---- chat: explosão de mensagens, pessoas diferentes reagindo, KKKK/POG/CLIPA
    msgs = chat.load(path) if use_chat else []
    details = None
    if len(msgs) >= 30:
        raw, details = chat.curve(msgs, len(db), HOP)
        burst = _smooth(raw, int(6 / HOP))            # reação concentrada em ~6 s
        chat_s = _norm(0.65 * _smooth(burst, win) + 0.35 * _smooth(raw, win))
        score = 0.4 * audio + 0.6 * chat_s
        if progress:
            progress(99, f"Chat: {len(msgs)} mensagens analisadas")
    else:
        chat_s = None
        score = audio
    return Signals(db, floor, audio, chat_s, details, score)


def find_highlights(path: str | Path, count: int = 5, clip_len: float = 30.0,
                    progress: Callable[[float, str], None] | None = None,
                    use_chat: bool = True, sig: Signals | None = None) -> list[dict]:
    sig = sig or signals(path, clip_len, progress, use_chat)
    db, floor, audio, chat_s, details, score = sig.db, sig.floor, sig.audio, sig.chat_s, sig.details, sig.score
    total = sig.total
    clip_len = max(5.0, min(clip_len, total))

    picks: list[dict] = []
    s = score.copy()
    for _ in range(count):
        if not np.isfinite(s).any():
            break
        c = int(np.nanargmax(s))
        if s[c] == -np.inf:
            break
        # O pico costuma ser a reação: começa um pouco antes pra dar contexto.
        start = c * HOP - clip_len * 0.55
        start = max(0.0, min(start, total - clip_len))
        start, end = _snap_to_pauses(db, start, start + clip_len, total)
        picks.append({"start": round(start, 2), "end": round(end, 2),
                      "score": round(float(score[c]), 3), "peak": round(c * HOP, 2),
                      "audio": round(float(audio[c]), 2),
                      "chat": round(float(chat_s[c]), 2) if chat_s is not None else None,
                      "why": _why(db, floor, details, start, end, float(audio[c]),
                                  float(chat_s[c]) if chat_s is not None else None)})
        # Bloqueia a vizinhança pra não repetir o mesmo momento.
        a = max(0, int((start - clip_len * 0.5) / HOP))
        b = min(len(s), int((end + clip_len * 0.5) / HOP))
        s[a:b] = -np.inf

    top = max((p["score"] for p in picks), default=1) or 1
    for i, p in enumerate(sorted(picks, key=lambda p: -p["score"])):
        p["rank"] = i + 1
        p["nota"] = max(1, int(round(100 * p["score"] / top)))
    picks.sort(key=lambda p: p["start"])
    return picks


def _why(db, floor, details, start, end, audio_v, chat_v) -> str:
    """Explica em português por que o trecho foi escolhido."""
    a, b = int(start / HOP), int(end / HOP)
    parts = []
    loud = float(np.max(db[a:b]) - floor) if b > a else 0
    if loud > 8:
        parts.append(f"🔊 pico de áudio +{loud:.0f} dB")
    if details:
        n = sum(d["msgs"] for d in details[a:b])
        tags: dict[str, int] = {}
        for d in details[a:b]:
            for k, v in d["tags"].items():
                tags[k] = tags.get(k, 0) + v
        if n:
            per_min = n / max(1e-6, (end - start)) * 60
            parts.append(f"💬 {n} msgs ({per_min:.0f}/min)")
        top = sorted(tags.items(), key=lambda kv: -kv[1])[:3]
        if top:
            parts.append(" ".join(f"{k}×{v}" for k, v in top))
    if not parts:
        parts.append("🔊 trecho mais animado" if (chat_v is None or audio_v >= chat_v) else "💬 chat agitado")
    return " · ".join(parts)


def _snap_to_pauses(db: np.ndarray, start: float, end: float, total: float, reach: float = 2.5):
    """Move início/fim para o ponto mais silencioso por perto, pra não cortar no meio da frase."""
    def quietest(t: float) -> float:
        a = max(0, int((t - reach) / HOP))
        b = min(len(db), int((t + reach) / HOP) + 1)
        if b - a < 2:
            return t
        seg = _smooth(db[a:b], 3)
        return (a + int(np.argmin(seg))) * HOP

    s = max(0.0, quietest(start))
    e = min(total, quietest(end))
    if e - s < (end - start) * 0.7:  # ajuste estragou a duração -> mantém original
        return start, end
    return s, e

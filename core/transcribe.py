"""Transcrição (Whisper local) com cache em disco.

Cada trecho de cada vídeo é transcrito uma vez só. A análise, a legenda do corte
e a tela de revisão reaproveitam o mesmo texto, então regerar um corte não roda o Whisper de novo.
Formato de um segmento: {"s": 12.3, "e": 15.8, "text": "...", "words": [{"w","s","e"}]} (tempos absolutos).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from pathlib import Path
from typing import Callable

from . import config

_lock = threading.Lock()


def _file_id(path: Path) -> str:
    st = path.stat()
    return hashlib.sha1(f"{path.name}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]


def _cache_file(path: Path) -> Path:
    d = config.base_dir() / ".cache" / "transcricoes"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{_file_id(path)}.json"


def _load(path: Path) -> dict:
    f = _cache_file(path)
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"windows": [], "segments": []}


def _save(path: Path, data: dict) -> None:
    _cache_file(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_wav(wav: Path) -> "np.ndarray":
    """Lê o .wav (16 kHz, mono, 16 bits, gerado pelo ffmpeg) como áudio float32.

    O Whisper recebe o áudio já pronto na memória, então não depende do PyAV pra decodificar
    (versões novas do PyAV quebram o decodificador do faster-whisper: "metadata_errors")."""
    import wave

    import numpy as np
    with wave.open(str(wav), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise RuntimeError("áudio intermediário em formato inesperado")
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def _engine(wav: Path, a: float = 0.0, b: float | None = None) -> list[dict]:
    """Roda o Whisper num .wav e devolve segmentos com tempos relativos ao .wav."""
    from . import subtitles
    audio = load_wav(wav)

    def run():
        segs, _ = subtitles._model().transcribe(audio, language=config.load()["whisper_language"],
                                                word_timestamps=True, vad_filter=True, beam_size=5)
        return list(segs)

    try:
        segs = run()
    except RuntimeError as e:  # GPU NVIDIA sem as bibliotecas CUDA -> cai pra CPU
        if not any(k in str(e).lower() for k in ("cuda", "cublas", "cudnn")):
            raise
        from faster_whisper import WhisperModel
        from . import hardware
        hardware.gpu_failed()
        subtitles._MODEL = WhisperModel(config.load()["whisper_model"], device="cpu", compute_type="int8")
        segs = run()
    out = []
    for seg in segs:
        words = [{"w": w.word.strip(), "s": float(w.start), "e": float(w.end)}
                 for w in (seg.words or []) if w.word.strip()]
        out.append({"s": float(seg.start), "e": float(seg.end), "text": seg.text.strip(), "words": words})
    return out


def _covered(windows: list, a: float, b: float) -> bool:
    return any(wa <= a + 0.05 and wb >= b - 0.05 for wa, wb in windows)


def window(path: str | Path, a: float, b: float) -> list[dict]:
    """Segmentos que caem em [a, b] (tempos absolutos). Transcreve só se ainda não estiver no cache."""
    path = Path(path)
    a, b = max(0.0, a), max(a + 0.5, b)
    with _lock:
        data = _load(path)
        if not _covered(data["windows"], a, b):
            wav = config.work_dir() / f"tr_{_file_id(path)}_{int(a * 10)}.wav"
            subprocess.run([config.ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
                            "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
            try:
                segs = _engine(wav, a, b)
            finally:
                wav.unlink(missing_ok=True)
            for sg in segs:
                sg["s"] += a
                sg["e"] += a
                for w in sg["words"]:
                    w["s"] += a
                    w["e"] += a
            # remove o que já existia nesse intervalo e grava o novo
            data["segments"] = [x for x in data["segments"] if x["e"] <= a or x["s"] >= b] + segs
            data["segments"].sort(key=lambda x: x["s"])
            data["windows"].append([a, b])
            _save(path, data)
        return [x for x in data["segments"] if x["e"] > a and x["s"] < b]


def windows(path: str | Path, spans: list[tuple[float, float]],
            progress: Callable[[float, str], None] | None = None) -> list[dict]:
    """Transcreve vários trechos (já juntando os que se sobrepõem)."""
    spans = sorted((max(0.0, a), b) for a, b in spans)
    merged: list[list[float]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1] + 2:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out = []
    total = sum(b - a for a, b in merged) or 1
    done = 0.0
    for a, b in merged:
        if progress:
            progress(done / total * 100, f"Transcrevendo a fala… {done / 60:.0f}/{total / 60:.0f} min")
        out += window(path, a, b)
        done += b - a
    seen, uniq = set(), []
    for sg in sorted(out, key=lambda x: x["s"]):
        k = (round(sg["s"], 2), sg["text"])
        if k not in seen:
            seen.add(k)
            uniq.append(sg)
    return uniq


def words_for(path: str | Path, start: float, end: float) -> list[dict]:
    """Palavras do corte com tempo relativo ao início do corte (pra legenda)."""
    out = []
    for sg in window(path, start, end):
        for w in sg["words"]:
            if w["e"] > start and w["s"] < end:
                out.append({"w": w["w"], "s": max(0.0, w["s"] - start), "e": min(end, w["e"]) - start})
    return out


def edit_words(path: str | Path, start: float, end: float, new_words: list[dict]) -> None:
    """Grava no cache a legenda corrigida na tela de revisão (tempos relativos ao corte)."""
    path = Path(path)
    with _lock:
        data = _load(path)
        keep = []
        for x in data["segments"]:
            if x["e"] <= start or x["s"] >= end:
                keep.append(x)
                continue
            # segmento atravessa a borda do corte: preserva as palavras que ficam fora dele
            for part in ([w for w in x["words"] if w["e"] <= start], [w for w in x["words"] if w["s"] >= end]):
                if part:
                    keep.append({"s": part[0]["s"], "e": part[-1]["e"],
                                 "text": " ".join(w["w"] for w in part), "words": part})
        ws = [{"w": w["w"], "s": float(w["s"]) + start, "e": float(w["e"]) + start} for w in new_words if w["w"].strip()]
        if ws:
            keep.append({"s": ws[0]["s"], "e": ws[-1]["e"], "text": " ".join(w["w"] for w in ws), "words": ws})
        data["segments"] = sorted(keep, key=lambda x: x["s"])
        if not _covered(data["windows"], start, end):
            data["windows"].append([start, end])
        _save(path, data)

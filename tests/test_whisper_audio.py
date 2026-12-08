"""Regressão: o Whisper recebe o áudio pronto (numpy) e NUNCA usa o PyAV pra decodificar.
(PyAV 15+ quebrou o decodificador do faster-whisper: "open() got an unexpected keyword argument 'metadata_errors'")
Uso: python tests/test_whisper_audio.py"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config, subtitles, transcribe  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_wav_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


class W:  # palavra/segmento no formato do faster-whisper
    def __init__(self, **k): self.__dict__.update(k)


got = {}


class FakeModel:
    def transcribe(self, audio, **kw):
        got["audio"] = audio
        if not isinstance(audio, np.ndarray):
            from faster_whisper.audio import decode_audio  # o caminho que quebra com PyAV novo
            audio = decode_audio(audio)
        seg = W(start=0.5, end=1.5, text=" olá pessoal", words=[W(word=" olá", start=0.5, end=0.9), W(word=" pessoal", start=0.9, end=1.5)])
        return iter([seg]), None


try:
    import faster_whisper.audio as fa
    fa.decode_audio = lambda *a, **k: (_ for _ in ()).throw(AssertionError("PyAV foi usado"))
    subtitles._model = lambda: FakeModel()
    v = tmp / "v.mp4"
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=320x180:d=6", "-f", "lavfi",
                    "-i", "sine=f=440:d=6", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(v)], check=True)
    segs = transcribe.window(v, 2, 5)
    a = got["audio"]
    ok(isinstance(a, np.ndarray) and a.dtype == np.float32, "Whisper recebeu o áudio pronto (float32), sem PyAV")
    ok(abs(len(a) / 16000 - 3.0) < 0.05, f"duração certa ({len(a) / 16000:.2f}s a 16 kHz)")
    ok(0.05 < float(np.abs(a).max()) <= 1.0, f"amplitude normalizada (pico {float(np.abs(a).max()):.3f})")
    ok(segs and abs(segs[0]["s"] - 2.5) < 0.01 and segs[0]["words"][1]["w"] == "pessoal", "tempos voltam absolutos")
    print("\nWHISPER-ÁUDIO OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

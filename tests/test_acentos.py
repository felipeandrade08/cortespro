"""Nome de arquivo com acento num Windows em português (cp1252). Uso: python -X utf8=0 tests/test_acentos.py"""
import locale, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
locale.getencoding = lambda: "cp1252"  # simula o Windows em português
locale.getpreferredencoding = lambda do_setlocale=True: "cp1252"
from core import config  # noqa: E402

v = Path(tempfile.mkdtemp()) / "GANHEI UM PODER INCRÍVEL ção.mp4"
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=1", "-f", "lavfi", "-i", "sine=d=1",
                "-shortest", str(v)], check=True)
info = config.probe(v)
assert info["duration"] > 0.5 and info["has_audio"], info
print("ACENTOS OK ✅")

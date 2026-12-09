"""Configuração central: pastas de saída, encoder de vídeo, presets de qualidade."""
from __future__ import annotations

import json
import os
import shutil
import subprocess


class _SafePopen(subprocess.Popen):
    """Padrões seguros pra todo processo que o CortesPro abre (ffmpeg, yt-dlp…):
    - stdin vazio: o ffmpeg lê o teclado e pode ficar esperando pra sempre sem janela;
    - texto em UTF-8: no Windows o padrão é cp1252 e nome com acento quebrava a leitura."""

    def __init__(self, *a, **k):
        if k.get("stdin") is None:
            k["stdin"] = subprocess.DEVNULL
        if (k.get("text") or k.get("universal_newlines")) and not k.get("encoding"):
            k["encoding"] = "utf-8"
            k.setdefault("errors", "replace")
        super().__init__(*a, **k)


if not issubclass(subprocess.Popen, _SafePopen):
    subprocess.Popen = _SafePopen
from functools import lru_cache
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
# Versão instalada: <instalação>/app (código), <instalação>/runtime (Python), <instalação>/ffmpeg
INSTALL_DIR = APP_DIR.parent if (APP_DIR.parent / "runtime").is_dir() else None


def user_data_dir() -> Path:
    """Onde ficam config, logs e pid. Na versão instalada: %APPDATA%\\CortesPro."""
    if INSTALL_DIR:
        p = Path(os.environ.get("APPDATA") or Path.home()) / "CortesPro"
    else:
        p = APP_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


CONFIG_FILE = Path(os.environ["CORTESPRO_CONFIG"]) if os.environ.get("CORTESPRO_CONFIG") else user_data_dir() / "config.json"

DEFAULTS = {
    # Pasta base onde ficam Downloads/ e Cortes/. Pode trocar no config.json (ex: "D:/CortesPro").
    "base_dir": str(Path.home() / "CortesPro"),
    # Modelo do Whisper: tiny, base, small, medium, large-v3. "small" é o melhor custo/benefício em PT.
    "whisper_model": "small",
    "whisper_language": "pt",
}

# Qualidade -> CRF (libx264) / CQ (nvenc). Menor = melhor.
QUALITY = {
    "maxima": {"crf": 17, "preset": "slow", "nv_preset": "p6"},
    "alta": {"crf": 20, "preset": "medium", "nv_preset": "p5"},
    "rapida": {"crf": 24, "preset": "veryfast", "nv_preset": "p2"},
}

OUT_W, OUT_H = 1080, 1920


def load() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    return cfg


def save(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def base_dir() -> Path:
    p = Path(load()["base_dir"])
    p.mkdir(parents=True, exist_ok=True)
    return p


def downloads_dir() -> Path:
    p = base_dir() / "Downloads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cuts_dir() -> Path:
    p = base_dir() / "Cortes"
    p.mkdir(parents=True, exist_ok=True)
    return p


def work_dir() -> Path:
    p = base_dir() / ".tmp"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _local(name: str) -> str | None:
    """ffmpeg baixado pelo iniciar.bat fica em <app>/ffmpeg/bin."""
    for root in filter(None, (INSTALL_DIR, APP_DIR)):
        for ext in (".exe", ""):
            p = root / "ffmpeg" / "bin" / (name + ext)
            if p.exists():
                return str(p)
    return None


def ffmpeg_bin() -> str:
    exe = _local("ffmpeg") or shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg não encontrado. Abra o iniciar.bat, que ele baixa o ffmpeg sozinho.")
    return exe


def ffmpeg_dir() -> str:
    """Pasta do ffmpeg que o app usa (pra passar ao yt-dlp e pôr no PATH)."""
    return str(Path(ffmpeg_bin()).parent)


def ensure_ffmpeg_on_path() -> None:
    """Na versão instalada o ffmpeg fica dentro da pasta do app, fora do PATH do Windows.
    Bibliotecas que procuram o ffmpeg sozinhas (yt-dlp) passam a encontrar ele."""
    try:
        d = ffmpeg_dir()
    except RuntimeError:
        return
    parts = os.environ.get("PATH", "").split(os.pathsep)
    if d not in parts:
        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def ffprobe_bin() -> str:
    exe = _local("ffprobe") or shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe não encontrado (vem junto com o ffmpeg).")
    return exe


ENCODER_NAMES = {"h264_nvenc": "GPU NVIDIA", "h264_amf": "GPU AMD", "h264_qsv": "GPU Intel", "libx264": "processador"}


def _encoder_works(enc: str) -> bool:
    try:
        r = subprocess.run(
            [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
             "color=black:s=256x256:d=0.2", "-c:v", enc, "-f", "null", "-"],
            capture_output=True, timeout=25,
        )
        return r.returncode == 0
    except Exception:
        return False


@lru_cache(maxsize=1)
def video_encoder() -> str:
    """Usa a placa de vídeo que estiver disponível: NVIDIA (NVENC), AMD (AMF), Intel (QuickSync); senão, CPU."""
    pref = load().get("encoder", "auto")
    if os.environ.get("CORTESPRO_FORCE_CPU") or pref == "cpu":
        return "libx264"
    order = ["h264_nvenc", "h264_amf", "h264_qsv"]
    if pref in order:
        order.remove(pref)
        order.insert(0, pref)
    for enc in order:
        if _encoder_works(enc):
            return enc
    return "libx264"


def encoder_args(quality: str = "alta") -> list[str]:
    q = QUALITY.get(quality, QUALITY["alta"])
    enc = video_encoder()
    if enc == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", q["nv_preset"], "-rc", "vbr",
                "-cq", str(q["crf"] + 2), "-b:v", "0", "-pix_fmt", "yuv420p"]
    if enc == "h264_amf":
        qual = {"maxima": "quality", "alta": "balanced", "rapida": "speed"}.get(quality, "balanced")
        qp = str(q["crf"] + 1)
        return ["-c:v", "h264_amf", "-quality", qual, "-rc", "cqp", "-qp_i", qp, "-qp_p", qp, "-qp_b", qp,
                "-pix_fmt", "yuv420p"]
    if enc == "h264_qsv":
        pre = {"maxima": "slower", "alta": "medium", "rapida": "veryfast"}.get(quality, "medium")
        return ["-c:v", "h264_qsv", "-preset", pre, "-global_quality", str(q["crf"] + 2), "-pix_fmt", "nv12"]
    return ["-c:v", "libx264", "-preset", q["preset"], "-crf", str(q["crf"]),
            "-pix_fmt", "yuv420p", "-profile:v", "high"]


def probe(path: str | Path) -> dict:
    out = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
    ).stdout
    data = json.loads(out or "{}")
    if not data.get("streams"):
        raise RuntimeError(f"Não deu pra ler o vídeo {Path(path).name} (arquivo vazio ou corrompido).")
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    return {
        "duration": float(data["format"].get("duration", 0) or 0),
        "width": int(v["width"]) if v else 0,
        "height": int(v["height"]) if v else 0,
        "vcodec": v["codec_name"] if v else None,
        "has_audio": a is not None,
    }

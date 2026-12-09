"""Descobre o que o PC aguenta e escolhe sozinho as configurações (Whisper, IA e qualidade do render).

Regra geral: no PC fraco, priorizar não travar; no PC forte, priorizar qualidade.
"""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
from functools import lru_cache

from . import config

WHISPER_LABEL = {"base": "Básico (mais rápido)", "small": "Bom (equilíbrio)", "medium": "Ótimo",
                 "large-v3-turbo": "Máximo (turbo)", "large-v3": "Máximo"}


def ram_gb() -> float:
    try:
        if sys.platform == "win32":
            import ctypes

            class MEM(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEM()
            m.dwLength = ctypes.sizeof(MEM)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.ullTotalPhys / 1024 ** 3, 1)
        if os.path.exists("/proc/meminfo"):
            kb = int(re.search(r"MemTotal:\s+(\d+)", open("/proc/meminfo").read())[1])
            return round(kb / 1024 ** 2, 1)
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout
            return round(int(out) / 1024 ** 3, 1)
    except Exception:
        pass
    return 0.0


def _run(cmd: list[str], timeout: int = 8) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def gpus() -> list[dict]:
    """[{name, vram_gb, vendor}] — VRAM só é exata na NVIDIA (nvidia-smi)."""
    out = []
    smi = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    for line in smi.strip().splitlines():
        name, _, mem = line.rpartition(",")
        if name.strip():
            out.append({"name": name.strip(), "vram_gb": round(float(mem) / 1024, 1) if mem.strip().replace(".", "").isdigit() else 0,
                        "vendor": "nvidia"})
    if out or sys.platform != "win32":
        return out
    ps = _run(["powershell", "-NoProfile", "-Command",
               "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json -Compress"], 15)
    try:
        items = json.loads(ps) if ps.strip() else []
        for it in items if isinstance(items, list) else [items]:
            name = (it.get("Name") or "").strip()
            if not name or "basic display" in name.lower() or "remote" in name.lower():
                continue
            vendor = "nvidia" if "nvidia" in name.lower() else "amd" if re.search(r"amd|radeon", name, re.I) else \
                "intel" if "intel" in name.lower() else "outra"
            vram = (it.get("AdapterRAM") or 0) / 1024 ** 3  # o Windows trava esse número em 4 GB
            out.append({"name": name, "vram_gb": round(vram, 1), "vendor": vendor})
    except Exception:
        pass
    return out


def cuda_ok() -> bool:
    """O Whisper consegue usar a placa NVIDIA? (precisa do driver; se falhar uma vez, o app lembra)."""
    if os.environ.get("CORTESPRO_FORCE_CPU") or config.load().get("whisper_gpu_falhou"):
        return False
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


@lru_cache(maxsize=1)
def detect() -> dict:
    g = gpus()
    best = max(g, key=lambda x: (x["vendor"] == "nvidia", x["vram_gb"]), default=None)
    return {"os": f"{platform.system()} {platform.release()}", "cpu": platform.processor() or platform.machine(),
            "cores": os.cpu_count() or 1, "ram_gb": ram_gb(), "gpus": g,
            "gpu": best["name"] if best else None, "vram_gb": best["vram_gb"] if best else 0,
            "nvidia": bool(best and best["vendor"] == "nvidia")}


def recommend(hw: dict | None = None, cuda: bool | None = None, encoder: str | None = None) -> dict:
    hw = hw or detect()
    cuda = cuda_ok() if cuda is None else cuda
    encoder = encoder or config.video_encoder()
    ram, cores, vram = hw["ram_gb"], hw["cores"], hw["vram_gb"]
    why = []
    # Whisper (qualidade da legenda e da leitura da live)
    if cuda and vram >= 6:
        whisper = "large-v3-turbo"
        why.append(f"Placa NVIDIA com {vram:g} GB: legendas no modelo mais preciso, rodando na placa.")
    elif cuda and vram >= 3:
        whisper = "medium"
        why.append("Placa NVIDIA: legendas num modelo mais preciso, rodando na placa.")
    elif ram >= 7.5 and cores >= 6:
        whisper = "small"
        why.append("Sem placa NVIDIA: legendas no modelo equilibrado, rodando no processador.")
    else:
        whisper = "base"
        why.append("PC mais simples: legendas no modelo rápido, pra não travar.")
    # IA local (Ollama) que escolhe os momentos e escreve as legendas das redes
    if (cuda and vram >= 10) or (not cuda and ram >= 31):
        ollama = "gemma3:12b"
    elif ram >= 7.5:  # "8 GB" aparece como 7,8 no Windows
        ollama = "gemma3:4b"
    else:
        ollama = None
        why.append("Pouca memória pra IA local: os cortes usam áudio, chat e fala (sem a IA lendo a live).")
    # render
    gpu_enc = encoder != "libx264"
    if gpu_enc:
        quality = "maxima"
        why.append(f"Render na {config.ENCODER_NAMES.get(encoder, 'GPU')}: qualidade máxima sem demorar.")
    elif cores >= 8:
        quality = "alta"
    else:
        quality = "rapida"
        why.append("Render no processador: qualidade rápida, que ainda fica boa no celular.")
    tier = "forte" if (cuda and vram >= 6) or (gpu_enc and ram >= 15) else "médio" if ram >= 7.5 else "básico"
    return {"whisper_model": whisper, "whisper_label": WHISPER_LABEL.get(whisper, whisper), "ollama_model": ollama,
            "quality": quality, "encoder": encoder, "encoder_name": config.ENCODER_NAMES.get(encoder, encoder),
            "tier": tier, "why": why}


def apply(rec: dict | None = None) -> dict:
    rec = rec or recommend()
    cfg = config.load()
    cfg.update({"whisper_model": rec["whisper_model"], "quality_default": rec["quality"], "hw_auto": True,
                "hw_aplicado": rec})
    config.save(cfg)
    return rec


def auto_first_run() -> None:
    """Na 1ª vez (ou se a pessoa nunca mexeu), aplica o recomendado sozinho. Roda em segundo plano."""
    cfg = config.load()
    saved = json.loads(config.CONFIG_FILE.read_text(encoding="utf-8")) if config.CONFIG_FILE.exists() else {}
    if "hw_aplicado" in saved:
        return
    if "whisper_model" in saved and saved["whisper_model"] != config.DEFAULTS["whisper_model"]:
        cfg["hw_aplicado"] = {"manual": True}  # já escolheu na mão: respeita
        config.save(cfg)
        return
    apply()


def gpu_failed() -> None:
    """O Whisper caiu pra CPU (faltam bibliotecas CUDA): lembra e, se for automático, troca pro modelo de CPU."""
    cfg = config.load()
    cfg["whisper_gpu_falhou"] = True
    if cfg.get("hw_auto"):
        rec = recommend(cuda=False)
        cfg["whisper_model"] = rec["whisper_model"]
    config.save(cfg)


def summary() -> dict:
    hw = detect()
    rec = recommend(hw)
    cfg = config.load()
    return {"hw": hw, "rec": rec, "current": {"whisper_model": cfg["whisper_model"],
                                              "quality": cfg.get("quality_default", "alta")},
            "auto": bool(cfg.get("hw_auto"))}

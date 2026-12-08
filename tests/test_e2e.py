"""Teste ponta a ponta: gera uma "live" falsa com 3 momentos de hype e uma webcam,
roda análise + render pela API e confere o resultado.  Uso:  python tests/test_e2e.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")

from core import config, downloader  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_test_"))
cfg_backup = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})


def ff(*args):
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", *args], check=True)


def ok(cond, msg):
    print(("  ✅ " if cond else "  ❌ ") + msg)
    if not cond:
        raise SystemExit(1)


try:
    print("1) Gerando live de teste (2 min, hype em 30s, 70s e 100s)…")
    live = config.downloads_dir() / "live_teste.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=120",
       "-f", "lavfi", "-i", "anoisesrc=a=0.02:d=120",
       "-f", "lavfi", "-i", "sine=f=440:d=120",
       "-filter_complex",
       "[2:a]volume='if(between(t,30,35)+between(t,70,74)+between(t,100,106),0.9,0)':eval=frame[s];"
       "[1:a][s]amix=inputs=2:normalize=0[a]",
       "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(live))

    from fastapi.testclient import TestClient
    import app as webapp
    c = TestClient(webapp.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))

    def wait(jid, timeout=300):
        t = time.time()
        while time.time() - t < timeout:
            j = c.get(f"/api/jobs/{jid}").json()
            if j["status"] in ("concluído", "erro"):
                return j
            time.sleep(0.3)
        raise TimeoutError(jid)

    print("2) Interface e status")
    ok(c.get("/").status_code == 200 and "CortesPro" in c.get("/").text, "página abre")
    ok(c.get("/api/status").json()["free_gb"] > 0, "status/disco ok")
    ok(any(f["name"] == "live_teste.mp4" for f in c.get("/api/files").json()["downloads"]), "vídeo aparece na lista")
    ok(c.get("/media", params={"path": "/etc/passwd"}).status_code == 403, "bloqueia arquivos fora da pasta")

    print("3) Análise de melhores momentos")
    j = wait(c.post("/api/analyze", json={"path": str(live), "count": 3, "clip_len": 15}).json()["job"])
    ok(j["status"] == "concluído", f"análise rodou ({j.get('error')})")
    clips = j["result"]
    for hype in (30, 70, 100):
        ok(any(cl["start"] <= hype + 2 and cl["end"] >= hype + 2 for cl in clips), f"achou o hype de {hype}s")

    print("4) Render dos cortes (3 layouts, legenda desligada pois o modelo é baixado no 1º uso)")
    for layout in ("dividida", "desfocado", "vertical"):
        r = c.post("/api/render", json={"path": str(live), "clips": [{**clips[0], "title": "Teste título"}],
                                       "layout": layout, "cam_corner": "cima-dir", "quality": "rapida",
                                       "captions": False, "handle": "@teste"}).json()
        j = wait(r["jobs"][0])
        ok(j["status"] == "concluído", f"layout {layout} ({j.get('error')})")
        info = config.probe(j["result"])
        ok(info["width"] == 1080 and info["height"] == 1920 and info["vcodec"] == "h264"
           and abs(info["duration"] - (clips[0]["end"] - clips[0]["start"])) < 0.6,
           f"  saída 1080x1920 H.264, {info['duration']:.1f}s")

    print("5) Download: limpeza de metadados + conversão VP9 → H.264")
    vp9 = config.work_dir() / "x.webm"
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:d=3", "-f", "lavfi", "-i", "sine=d=3",
       "-c:v", "libvpx-vp9", "-deadline", "realtime", "-c:a", "libopus",
       "-metadata", "title=SEGREDO", "-metadata", "comment=rastreio", str(vp9))
    out = downloader.finalize(vp9, "baixado", "video", lambda p, m: None)
    tags = subprocess.run([config.ffprobe_bin(), "-v", "error", "-show_entries", "format_tags",
                           "-of", "compact", str(out)], capture_output=True, text=True).stdout
    ok(config.probe(out)["vcodec"] == "h264", "convertido pra H.264")
    ok("SEGREDO" not in tags and "rastreio" not in tags, "metadados removidos")

    print("\nTUDO OK ✅")
finally:
    if cfg_backup is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(cfg_backup)
    shutil.rmtree(tmp, ignore_errors=True)

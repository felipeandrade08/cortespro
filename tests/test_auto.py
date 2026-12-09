"""'Gerar tudo com 1 toque', feed de cortes (aprovar/descartar) e painel. Uso: python tests/test_auto.py"""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
os.environ["CORTESPRO_NO_BROWSER"] = "1"
from core import config, transcribe  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_auto_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


transcribe.words_for = lambda s, a, b: [{"w": w, "s": 0.4 + i * 0.5, "e": 0.8 + i * 0.5} for i, w in enumerate("kkkkk que jogada absurda mano".split())]
try:
    from fastapi.testclient import TestClient
    import app as webapp
    c = TestClient(webapp.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 5000))
    v = config.downloads_dir() / "GTA 6 live.mp4"
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=90",
                    "-f", "lavfi", "-i", "sine=f=300:d=90", "-filter_complex",
                    "[1:a]volume='if(between(t,20,22)+between(t,60,62),1.0,0.15)':eval=frame[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(v)], check=True)
    (v.with_name(v.stem + ".meta.json")).write_text('{"creator": "Erikon\'s Quest"}')

    print("1) Gerar tudo com 1 toque")
    jid = c.post("/api/auto", json={"path": str(v), "count": 2, "clip_len": 12, "mode": "rapido", "layout": "desfocado",
                                    "quality": "rapida", "send_telegram": False}).json()["job"]
    for _ in range(300):
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("concluído", "erro"):
            break
        time.sleep(0.5)
    ok(j["status"] == "concluído" and len(j["result"]) == 2, f"2 cortes prontos numa tarefa só ({j.get('error')})")
    clips = c.get("/api/clips").json()
    ok(len(clips) == 2 and all(x["social"].get("tiktok") for x in clips), "cada corte já vem com legendas das redes")
    ok(all("Erikon's Quest" in x["social"]["reels"]["caption"] for x in clips), "crédito do criador (lido do download)")
    from core import render as _r
    def _hook_ok(x):
        rec = _r.recipe(Path(x["path"])) or {}
        if x["duration"] > 12:
            return True  # ganhou o gancho no começo
        z = rec.get("zoom_at") or []
        return len(rec.get("segments") or []) == 1 and z and z[0] < 5.7  # gancho começaria nos 4 s iniciais: já está lá
    ok(all(_hook_ok(x) for x in clips), "gancho: momento alto nos 3 primeiros segundos "
       f"({[(round(x['duration'], 1), (_r.recipe(Path(x['path'])) or {}).get('segments'), (_r.recipe(Path(x['path'])) or {}).get('zoom_at'), (_r.recipe(Path(x['path'])) or {}).get('start')) for x in clips]})")

    print("2) Feed: aprovar e descartar")
    c.post("/api/clip/status", json={"path": clips[0]["path"], "status": "aprovado"})
    c.post("/api/clip/status", json={"path": clips[1]["path"], "status": "descartado"})
    ok([x["status"] for x in c.get("/api/clips?status=aprovado").json()] == ["aprovado"], "filtro por status")

    print("3) Painel")
    p = c.get("/api/painel").json()
    ok(p["total"] == 2 and p["week"] == 2 and p["approved"] == 1 and p["discarded"] == 1, "contagens certas")
    ok(p["by_creator"][0][0] == "Erikon's Quest" and len(p["per_day"]) == 14, "por criador e por dia")
    print("\nAUTO OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

"""Edição automática: gancho, cortar silêncios, zoom de impacto e emojis. Uso: python tests/test_edicao.py"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
from core import config, edicao, render, transcribe  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_ed_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


FALA = "olha isso kkkkk mano que jogada absurdo demais não acredito".split()
transcribe.words_for = lambda s, a, b: [{"w": w, "s": 0.5 + i * 1.05 - a, "e": 0.9 + i * 1.05 - a}
                                        for i, w in enumerate(FALA) if a <= 0.5 + i * 1.05 < b]
try:
    v = tmp / "v.mp4"
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=12",
                    "-f", "lavfi", "-i", "sine=f=300:d=12", "-filter_complex",
                    "[1:a]volume='if(between(t,4,5.6),0,if(between(t,8.8,9.4),6.0,1.0))':eval=frame[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(v)], check=True)

    print("1) Peças")
    sil = edicao.silences(v, 0, 12)
    ok(len(sil) == 1 and abs(sil[0][0] - 4) < 0.15 and abs(sil[0][1] - 5.6) < 0.15, f"achou a pausa de 4,0–5,6 s {sil}")
    p = edicao.peak_in(v, 0, 12)
    ok(p is not None and 8.7 <= p <= 9.5, f"achou o grito em {p}s")
    segs = edicao.plan(v, 0, 12, hook=(7.5, 10.5), cut_silence=True)
    ok(segs[0] == (7.5, 10.5) and len(segs) == 3 and segs[1][1] < 4.4 and segs[2][0] > 5.2, f"lista de edição {segs}")
    ok(edicao.plan(v, 0, 12, hook=(1, 3)) == [(0.0, 12.0)], "gancho no começo do corte é ignorado (já está lá)")
    ev = edicao.emoji_events([{"w": "KKKKK", "s": 1, "e": 1.3}, {"w": "absurdo", "s": 2, "e": 2.4}, {"w": "absurdo", "s": 4, "e": 4.4},
                              {"w": "meu", "s": 8, "e": 8.2}, {"w": "deus", "s": 8.2, "e": 8.5}, {"w": "deus", "s": 12, "e": 12.3}])
    ok([c for _, c in ev] == ["1f602", "1f525", "1f631"], f"emojis certos e espaçados {ev}")

    print("2) Corte completo")
    out = render.render_clip(v, 0, 12, layout="vertical", quality="rapida", title="T", hook=True, cut_silence=True,
                             zoom=True, emojis=True)
    r = render.recipe(out)
    d = config.probe(out)["duration"]
    ok(abs(d - edicao.duration(r["segments"])) < 0.15 and d < 15, f"duração {d:.2f}s = gancho + corte sem a pausa")
    ok(r["zoom_at"] and abs(r["zoom_at"][0] - 1.6) < 0.4, f"zoom no grito (no gancho e no corte): {r['zoom_at']}")
    ok(len(r["emoji_events"]) >= 2, f"{len(r['emoji_events'])} emojis no corte")
    out2 = render.render_clip(v, 0, 12, layout="desfocado", quality="rapida")
    ok(abs(config.probe(out2)["duration"] - 12) < 0.15, "sem as opções: corte normal (nada muda)")
    print("3) Live em 60 fps com zoom não fica em câmera lenta")
    v60 = tmp / "v60.mp4"
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=red:s=1280x720:r=60:d=10,drawbox=enable='gte(t,5)':c=blue:t=fill", "-f", "lavfi", "-i", "sine=f=300:d=10",
                    "-filter_complex", "[1:a]volume='if(between(t,4,4.4),1,0.1)':eval=frame[a]", "-map", "0:v", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(v60)], check=True)
    o60 = render.render_clip(v60, 0, 10, layout="vertical", quality="rapida", zoom=True, captions=False)
    ok(render.recipe(o60)["zoom_at"], "teve zoom")
    px = subprocess.run([config.ffmpeg_bin(), "-v", "error", "-ss", "8", "-i", str(o60), "-frames:v", "1", "-vf",
                         "crop=20:20:iw/2:ih/2,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    ok(px and px[2] > 200 and px[0] < 60, f"aos 8 s já mostra o azul do vídeo (sincronizado) {list(px)}")
    print("\nEDIÇÃO OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

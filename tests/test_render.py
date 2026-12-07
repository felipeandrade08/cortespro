"""Render: estilos de legenda, fontes, logo PNG, volume -14 LUFS e receita do corte. Uso: python tests/test_render.py"""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
from core import config, render, subtitles, transcribe  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_rend_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})
OUT = Path(os.environ.get("CORTESPRO_TEST_FRAMES", tmp / "frames")); OUT.mkdir(parents=True, exist_ok=True)


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


def ff(*a):
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", *a], check=True)


def lufs(p):
    r = subprocess.run([config.ffmpeg_bin(), "-hide_banner", "-nostats", "-i", str(p), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])


FALA = "olha isso aqui mano que jogada absurda foi essa não acredito"
transcribe.words_for = lambda src, a, b: [{"w": w, "s": 0.3 + i * 0.45, "e": 0.3 + i * 0.45 + 0.4} for i, w in enumerate(FALA.split())]

try:
    src = tmp / "live.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=12", "-f", "lavfi", "-i", "sine=f=300:d=12",
       "-filter_complex", "[1:a]volume=0.03[a]", "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src))
    logo = tmp / "logo.png"
    ff("-f", "lavfi", "-i", "color=c=0xF2E34B:s=300x300:d=1", "-frames:v", "1", str(logo))

    print("1) Volume padrão das redes")
    a = lufs(src)
    out = render.render_clip(src, 0, 8, layout="desfocado", quality="rapida", title="Teste", handle="@canal",
                             style={"font": "bangers"}, logo={"path": str(logo), "pos": "cima-dir", "size": 0.15})
    b = lufs(out)
    ok(abs(b + 14) <= 1.0, f"áudio foi de {a:.1f} para {b:.1f} LUFS (alvo -14)")
    rec = render.recipe(out)
    ok(rec and rec["start"] == 0 and rec["style"]["font"] == "bangers" and rec["logo"]["path"], "receita do corte salva (pra regerar)")
    ff("-ss", "2.5", "-i", str(out), "-frames:v", "1", "-vf", "scale=360:640", str(OUT / "f_bangers_logo.png"))
    px = subprocess.run([config.ffmpeg_bin(), "-v", "error", "-ss", "2.5", "-i", str(out), "-frames:v", "1",
                         "-vf", "crop=10:10:1080-40-162+60:100,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                        capture_output=True).stdout
    ok(px[0] > 200 and px[1] > 190 and px[2] < 120, f"logo amarelo no canto superior direito (rgb {tuple(px)})")

    print("2) Estilos e fontes")
    for i, f in enumerate(subtitles.fonts()):
        mode = ["destaque", "classico", "palavra"][i % 3]
        o = render.render_clip(src, 0, 6, layout="vertical", quality="rapida", normalize=False,
                               style={"font": f["id"], "mode": mode, "color": "#FFFFFF", "highlight": "#FF5A5A",
                                      "position": "meio", "size": 96})
        ff("-ss", "2.5", "-i", str(o), "-frames:v", "1", "-vf", "crop=1080:500:0:710,scale=540:250", str(OUT / f"f_{i}_{f['id']}_{mode}.png"))
    ok(True, f"{len(subtitles.fonts())} fontes renderizadas (ver imagens)")

    print("3) Substituir corte (tela de revisão)")
    o2 = render.render_clip(src, 1, 7, layout="vertical", quality="rapida", replace=out,
                            words=[{"w": "LEGENDA", "s": 0.2, "e": 1}, {"w": "EDITADA", "s": 1, "e": 2}])
    ok(o2 == out and abs(config.probe(out)["duration"] - 6) < 0.3 and render.recipe(out)["start"] == 1,
       "mesmo arquivo, novo tempo e nova receita")
    ok(not list(out.parent.glob("*.renderizando.mp4")), "sem arquivo temporário sobrando")
    print("\nRENDER OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

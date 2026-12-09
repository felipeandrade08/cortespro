"""Layouts inteligentes: React (segue o rosto por cena) e Podcast (close em quem fala). Uso: python tests/test_layouts.py"""
import os, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
from core import config, facecam, reframe, render  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_lay_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


def ff(*a):
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", *a], check=True)


try:
    face = Path(os.environ.get("CORTESPRO_TEST_FACE", tmp / "face.jpg"))
    if not face.exists():
        urllib.request.urlretrieve("https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/lena.jpg", face)
    ok(facecam.YUNET_MODEL.exists(), "modelo de rosto (YuNet) incluído no app")

    print("1) React: rosto troca de lado quando a cena muda")
    v = tmp / "react.mp4"
    ff("-f", "lavfi", "-i", "color=c=0x334455:s=1920x1080:d=5", "-f", "lavfi", "-i", "color=c=0x553322:s=1920x1080:d=5",
       "-loop", "1", "-i", str(face), "-filter_complex",
       "[2:v]scale=300:300,split[f1][f2];[0:v][f1]overlay=200:300:shortest=1[a];[1:v][f2]overlay=1400:300:shortest=1[b];[a][b]concat=n=2:v=1[v]",
       "-map", "[v]", "-r", "30", "-c:v", "libx264", "-preset", "ultrafast", str(v))
    plan = reframe.react_plan(v, 0, 10, 1920, 1080)
    ok(len(plan) == 2 and abs(plan[0][0 + 1] - 5) < 0.5, f"troca de cena detectada em {plan[0][1]:.1f}s")
    ok(250 < plan[0][2] < 470 and 1450 < plan[1][2] < 1670, f"centro do rosto: cena 1 x={plan[0][2]:.0f}, cena 2 x={plan[1][2]:.0f}")
    out = render.render_clip(v, 0, 10, layout="react", quality="rapida", captions=False)
    i = config.probe(out)
    ok(i["width"] == 1080 and i["height"] == 1920, "corte React 1080x1920")

    print("2) Podcast: close em quem está falando")
    v = tmp / "podcast.mp4"
    ff("-f", "lavfi", "-i", "color=c=0x223344:s=1920x1080:d=10", "-loop", "1", "-i", str(face), "-filter_complex",
       "[1:v]scale=320:320,split[f1][f2];[0:v][f1]overlay=300:350:shortest=1[a];[a][f2]overlay=1300:350:shortest=1[b];"
       "[b]drawbox=x=400:y=560:w=120:h=50:c=black@1:t=fill:enable='lt(t,5)*lt(mod(t,0.4),0.2)',"
       "drawbox=x=1400:y=560:w=120:h=50:c=black@1:t=fill:enable='gte(t,5)*lt(mod(t,0.4),0.2)'[v]",
       "-map", "[v]", "-r", "30", "-c:v", "libx264", "-preset", "ultrafast", str(v))
    people, segs = reframe.podcast_plan(v, 0, 10, 1920, 1080)
    ok(len(people) == 2, "duas pessoas encontradas")
    left = min(range(2), key=lambda k: people[k]["cx"])
    ok(segs[0][2] == left and segs[-1][2] != left and abs(segs[-1][0] - 5) < 1.2,
       f"fala: {[(round(a, 1), round(b, 1), 'esq' if p == left else 'dir') for a, b, p in segs]}")
    out = render.render_clip(v, 0, 10, layout="podcast", quality="rapida", captions=False)
    ok(config.probe(out)["height"] == 1920, "corte Podcast 1080x1920")

    print("3) Sem rosto: Podcast cai pro fundo desfocado sem erro")
    v = tmp / "semrosto.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:d=4", "-c:v", "libx264", "-preset", "ultrafast", str(v))
    out = render.render_clip(v, 0, 4, layout="podcast", quality="rapida", captions=False)
    ok(config.probe(out)["height"] == 1920, "renderizou mesmo assim")
    print("4) Streamer troca pra câmera em tela cheia no meio do corte")
    import cv2
    v = tmp / "fullcam.mp4"
    ff("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=14", "-loop", "1", "-i", str(face), "-f", "lavfi", "-i", "sine=d=14",
       "-filter_complex", "[1:v]scale=480:480,split[s][b];[b]scale=1920:-2,crop=1920:1080:0:300,setsar=1[big];"
       "[0:v][s]overlay=40:40[g];[g][big]overlay=0:0:enable='between(t,6,10)'[v]",
       "-map", "[v]", "-map", "2:a", "-t", "14", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(v))
    cam = facecam.detect_webcam(v, 0, 14)
    ok(cam is not None and cam[0] < 400 and cam[1] < 400, f"webcam pequena achada no canto {cam}")
    full = reframe.fullcam_scenes(v, 0, 14, 1920, 1080, cam)
    ok(len(full) == 1 and abs(full[0][0] - 6) < 0.5 and abs(full[0][1] - 10) < 0.5, f"trecho de câmera cheia {full}")
    out = render.render_clip(v, 0, 14, layout="dividida", quality="rapida", captions=False)
    def faces_at(t):
        png = tmp / f"fc{t}.png"
        ff("-ss", str(t), "-i", str(out), "-frames:v", "1", str(png))
        return facecam.detect_faces(cv2.resize(cv2.imread(str(png)), (540, 960)))
    f3, f8 = faces_at(3), faces_at(8)
    ok(f3 and f3[0][1] < 200, "no jogo: webcam em cima")
    ok(f8 and f8[0][2] > 300, "na câmera cheia: close grande no rosto (não a parede)")
    print("\nLAYOUTS OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

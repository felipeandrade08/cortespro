"""Editor de vídeo: projetos, segurança dos arquivos e exportação. Uso: python tests/test_editor.py"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
from core import config, projeto, render  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_ed_"))
bk = config.CONFIG_FILE.read_text(encoding="utf-8") if config.CONFIG_FILE.exists() else None
cfg = config.load()
cfg["base_dir"] = str(tmp / "base")
config.save(cfg)
FF = config.ffmpeg_bin()


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


def ff(*a):
    subprocess.run([FF, "-v", "error", "-y", *a], check=True)


def pixel(video, t, x=0.5, y=0.5):
    raw = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf",
                          f"crop=8:8:iw*{x}-4:ih*{y}-4,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    return list(raw)


try:
    from fastapi.testclient import TestClient
    import app as appmod
    c = TestClient(appmod.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))

    # vídeo: vermelho 0–4 s, azul 4–8 s (60 fps, como live) + música
    red_blue = tmp / "rb.mp4"
    ff("-f", "lavfi", "-i", "color=c=red:s=1280x720:r=60:d=8,drawbox=enable='gte(t,4)':c=blue:t=fill",
       "-f", "lavfi", "-i", "sine=f=440:d=8", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(red_blue))
    song = tmp / "musica.mp3"
    ff("-f", "lavfi", "-i", "sine=f=220:d=20", str(song))
    logo = tmp / "logo.png"
    ff("-f", "lavfi", "-i", "color=c=green:s=200x200", "-frames:v", "1", str(logo))

    print("projetos")
    p = c.post("/api/projetos", json={"name": "Meu teste", "format": "9:16"}).json()
    pid = p["id"]
    ok(p["format"] == "9:16" and p["tracks"]["main"] == [], "cria projeto vazio")
    lst = c.get("/api/projetos").json()
    ok(any(x["id"] == pid for x in lst["projects"]), "aparece na lista")
    c.post("/api/projetos/colecoes", json={"names": ["Montagem"]})
    c.post(f"/api/projetos/{pid}/meta", json={"collection": "Montagem", "fav": True})
    x = next(x for x in c.get("/api/projetos").json()["projects"] if x["id"] == pid)
    ok(x["collection"] == "Montagem" and x["fav"], "coleção e favorito")
    ok(c.get("/api/projetos/../../etc").status_code in (404, 400), "id inválido não abre nada")

    print("mídia")
    ids = {}
    for f in (red_blue, song, logo):
        with f.open("rb") as fh:
            r = c.post(f"/api/projetos/{pid}/upload", files={"file": (f.name, fh)})
        ok(r.status_code == 200, f"importa {f.name}")
        ids[f.suffix] = r.json()["media"]
    ok(ids[".mp4"]["kind"] == "video" and ids[".mp3"]["kind"] == "audio" and ids[".png"]["kind"] == "image", "reconhece vídeo, áudio e imagem")
    with (tmp / "x.exe").open("wb") as fh:
        fh.write(b"MZ")
    with (tmp / "x.exe").open("rb") as fh:
        ok(c.post(f"/api/projetos/{pid}/upload", files={"file": ("x.exe", fh)}).status_code == 400, "recusa arquivo que não é mídia")
    ok(c.get(f"/api/projetos/{pid}/m/{ids['.mp4']['id']}").status_code == 200, "serve a mídia do projeto")
    ok(c.get(f"/api/projetos/{pid}/thumb/{ids['.mp4']['id']}?t=5").status_code == 200, "miniatura")
    wv = c.get(f"/api/projetos/{pid}/onda/{ids['.mp3']['id']}").json()
    ok(wv["per_sec"] == 20 and len(wv["peaks"]) > 300, "forma de onda do áudio")

    print("edição")
    proj = c.get(f"/api/projetos/{pid}").json()
    v, a, im = ids[".mp4"], ids[".mp3"], ids[".png"]
    proj["media"] = [{"id": v["id"], "words": [{"w": "começo", "s": 1.0, "e": 1.6}, {"w": "azul", "s": 5.0, "e": 5.6}]}]
    c1 = projeto.clip_for(v)
    c1["out"] = 2.0                                   # 2 s de vermelho
    c2 = projeto.clip_for(v)
    c2.update({"in": 4.0, "out": 8.0, "speed": 2.0})  # 4 s de azul em 2x = 2 s
    c2["color"]["saturation"] = 1.2
    ov = projeto.clip_for(im, start=0.5)
    ov.update({"out": 1.0, "fit": "contain"})
    ov["transform"].update({"scale": 0.2, "x": 0.3, "y": -0.35})
    mu = projeto.clip_for(a, start=0.0)
    mu.update({"out": 4.0, "volume": 0.3})
    proj["tracks"] = {"main": [c1, c2], "overlay": [ov], "audio": [mu],
                      "titles": [{"id": "t1", "text": "Título", "start": 0, "dur": 1.5, "font": "anton", "size": 90,
                                  "color": "#FFFFFF", "bg": "#000000", "upper": True, "x": 0, "y": -0.3, "anim": "pop"}]}
    r = c.put(f"/api/projetos/{pid}", json=proj)
    ok(r.status_code == 200 and abs(r.json()["duration"] - 4.0) < 0.05, f"salva e calcula a duração ({r.json().get('duration')})")
    bad = json.loads(json.dumps(proj))
    bad["tracks"]["main"][0]["media"] = "naoexiste"
    ok(c.put(f"/api/projetos/{pid}", json=bad).status_code == 400, "não aceita clipe de arquivo que não está no projeto")
    sneaky = json.loads(json.dumps(proj))
    sneaky["media"] = [{"id": v["id"], "path": "/etc/passwd"}]
    c.put(f"/api/projetos/{pid}", json=sneaky)
    ok(projeto.load(pid)["media"][0]["path"] != "/etc/passwd", "o editor não consegue trocar o caminho de um arquivo")
    pr = projeto.load(pid)
    ws = projeto.caption_words(pr)
    ok([w["w"] for w in ws] == ["começo", "azul"] and abs(ws[1]["s"] - 2.5) < 0.01, f"legenda acompanha corte e velocidade {ws}")

    print("exportação")
    r = c.post(f"/api/projetos/{pid}/exportar", json={"quality": "rapida", "name": "Exportado teste"}).json()
    import time
    for _ in range(300):
        j = c.get(f"/api/jobs/{r['job']}").json()
        if j["status"] in ("concluído", "erro"):
            break
        time.sleep(0.5)
    ok(j["status"] == "concluído", f"exportou ({j.get('error') or j['message']})")
    out = Path(j["result"])
    info = config.probe(out)
    ok(info["width"] == 1080 and info["height"] == 1920 and abs(info["duration"] - 4.0) < 0.15 and info["has_audio"],
       f"9:16 com 4 s e som ({info})")
    px = pixel(out, 1.0, 0.5, 0.75)
    ok(px[0] > 180 and px[2] < 80, f"começa no vermelho {px}")
    px = pixel(out, 3.0, 0.5, 0.75)
    ok(px[2] > 180 and px[0] < 80, f"depois o azul (2x, sem câmera lenta) {px}")
    px = pixel(out, 1.0, 0.8, 0.15)
    ok(px[1] > 100 and px[0] < 60, f"logo verde na camada, no canto {px}")
    rec = render.recipe(out)
    ok(rec and rec.get("projeto") == pid and rec.get("social"), "vai pra Meus Cortes com as legendas das redes")
    ok(projeto.load(pid)["exports"], "projeto lembra da exportação")

    print("outros formatos")
    proj2 = projeto.load(pid)
    proj2["format"] = "16:9"
    projeto.save(proj2)
    out2 = projeto.export(projeto.load(pid), "rapida", "largo")
    i2 = config.probe(out2)
    ok(i2["width"] == 1920 and i2["height"] == 1080, "16:9")

    print("abrir um corte no editor")
    clip = render.render_clip(red_blue, 1, 7, layout="vertical", quality="rapida", captions=False, title="Meu título",
                              handle="@canal")
    pj = projeto.from_clip(clip)
    ok(pj["tracks"]["main"] and pj["media"][0]["path"] != str(clip), "gera uma base limpa (sem legenda/título gravados)")
    ok([t["text"] for t in pj["tracks"]["titles"]] == ["Meu título", "@canal"], "título e @ viram textos editáveis")
    ok(abs(pj["media"][0]["dur"] - 6) < 0.2, "mesma duração do corte")

    print("duplicar e apagar")
    d = c.post(f"/api/projetos/{pid}/duplicar").json()
    ok(d["id"] != pid and "(cópia)" in d["name"], "duplica")
    ok(c.delete(f"/api/projetos/{d['id']}").status_code == 200 and c.get(f"/api/projetos/{d['id']}").status_code == 404, "apaga")
    ok(c.get("/editor").status_code == 200 and "Editor" in c.get("/editor").text, "página do editor abre")
    print("EDITOR OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk, encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)

"""Vídeo com música (letra animada). Uso: python tests/test_musica.py"""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
from core import config, musica, projeto, subtitles  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_mu_"))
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


try:
    # música de teste: batida a cada 0,5 s (120 bpm), com a parte dos 30–45 s bem mais alta ("refrão")
    song = tmp / "musica.mp3"
    ff("-f", "lavfi", "-i", "sine=f=55:d=60,volume='if(lt(mod(t,0.5),0.08),1,0.05)*if(between(t,30,45),1,0.3)':eval=frame",
       "-f", "lavfi", "-i", "sine=f=660:d=60,volume='0.12*if(between(t,30,45),1,0.3)':eval=frame",
       "-filter_complex", "[0][1]amix=inputs=2,volume=2", str(song))
    bg1, bg2 = tmp / "cidade.mp4", tmp / "ponte.jpg"
    ff("-f", "lavfi", "-i", "color=c=orange:s=1280x720:d=12,format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast", str(bg1))
    ff("-f", "lavfi", "-i", "color=c=0x3050A0:s=1280x720", "-frames:v", "1", str(bg2))

    print("áudio")
    bt = musica.beats(song, 10, 6)
    gaps = [round(b - a, 2) for a, b in zip(bt, bt[1:])]
    ok(len(bt) >= 10 and all(abs(g - 0.5) < 0.08 for g in gaps), f"acha as batidas (a cada 0,5 s) {bt[:6]}")
    st = musica.best_section(song, 12, 60)
    ok(28 <= st <= 34, f"melhor trecho = o refrão ({st} s)")
    cuts = musica.scene_cuts(song, 10, 16, "medio")
    ok(cuts[0] == 0 and cuts[-1] == 16 and all(abs((c * 2) - round(c * 2)) < 0.12 for c in cuts[1:-1]),
       f"cenas trocam em cima da batida {cuts}")

    print("letra")
    heard = [{"w": "ai", "s": 1.0, "e": 1.3}, {"w": "amô", "s": 1.5, "e": 2.0}, {"w": "te", "s": 2.2, "e": 2.4},
             {"w": "amei", "s": 2.5, "e": 3.0}, {"w": "como", "s": 5.0, "e": 5.3}, {"w": "ninguem", "s": 5.4, "e": 6.0}]
    w = musica.align_lyrics("Ai, amor! Te amei como ninguém", heard, 0, 8)
    ok([x["w"] for x in w] == ["Ai,", "amor!", "Te", "amei", "como", "ninguém"], "usa o texto colado")
    ok(w[0]["s"] == 1.0 and w[3]["s"] == 2.5 and w[5]["s"] == 5.4, "palavras que batem usam o tempo ouvido")
    ok(1.3 <= w[1]["s"] <= 2.2, f"palavra que a IA errou ganha tempo entre as vizinhas ({w[1]['s']})")
    w2 = musica.align_lyrics("uma duas três quatro", [], 10, 14)
    ok(len(w2) == 4 and w2[0]["s"] == 10 and w2[-1]["e"] <= 14, "sem nada ouvido: espalha no trecho")
    ass = subtitles.build_ass([{"w": "amor", "s": 0.5, "e": 1.0}], 3, "", "", 960,
                              style=subtitles.style_from(musica.LETRA_STYLE))
    ok(r"\fscx132" in ass and r"\fscx250" in ass and "AMOR" in ass and "\x08" not in ass, "estilo 'letra' com efeito fantasma")

    print("montar e exportar")
    p = projeto.create("Clipe", "9:16")
    s = projeto.add_media(p, song)
    a = projeto.add_media(p, bg1)
    b = projeto.add_media(p, bg2)
    projeto.save(p)
    p = musica.build(p["id"], s["id"], [a["id"], b["id"]], start=None, length=12, pace="medio", look="noite",
                     lyrics="ai amor te amei como ninguém mandou")
    au = p["tracks"]["audio"][0]
    ok(28 <= au["in"] <= 34 and abs(au["out"] - au["in"] - 12) < 0.01, f"música no melhor trecho ({au['in']}–{au['out']})")
    ok(abs(projeto.duration(p) - 12) < 0.05, "vídeo do tamanho do trecho")
    main = p["tracks"]["main"]
    ok(len(main) >= 2 and {c["media"] for c in main} == {a["id"], b["id"]}, f"{len(main)} cenas alternando os fundos")
    ok(all(c["mute"] and c["move"] in projeto.MOVES and c["effect"] == "frio" for c in main), "cenas sem som, com movimento e cor")
    words = projeto.caption_words(p)
    ok([x["w"] for x in words][:3] == ["ai", "amor", "te"] and words[0]["s"] < 12, "letra vem da música, no tempo do vídeo")
    ok(p["captions"]["style"]["mode"] == "letra", "legenda no estilo letra")
    t0 = time.time()
    out = projeto.export(projeto.load(p["id"]), "rapida", "clipe")
    info = config.probe(out)
    ok(abs(info["duration"] - 12) < 0.2 and info["has_audio"] and info["height"] == 1920, f"exportou 12 s com som ({time.time() - t0:.0f} s)")
    f1 = subprocess.run([FF, "-v", "error", "-ss", "0.5", "-i", str(out), "-frames:v", "1", "-vf", "scale=54:96",
                         "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    f2 = subprocess.run([FF, "-v", "error", "-ss", "3.0", "-i", str(out), "-frames:v", "1", "-vf", "scale=54:96",
                         "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    ok(len(f1) == len(f2) == 54 * 96, "quadros legíveis")

    print("API")
    from fastapi.testclient import TestClient
    import app as appmod
    c = TestClient(appmod.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))
    ok(c.post(f"/api/projetos/{p['id']}/musica", json={"backgrounds": [a["id"]]}).status_code == 400, "pede a música")
    ok(c.post(f"/api/projetos/{p['id']}/musica", json={"song_media": s["id"], "backgrounds": []}).status_code == 400, "pede os fundos")
    r = c.post(f"/api/projetos/{p['id']}/letra", json={"media": s["id"], "text": "outra letra completamente nova aqui"}).json()
    ok([x["w"] for x in r["words"]] == ["outra", "letra", "completamente", "nova", "aqui"], "sincroniza a letra colada no editor")
    r = c.post(f"/api/projetos/{p['id']}/musica", json={"song_media": s["id"], "backgrounds": [a["id"]], "length": 8, "start": 5,
                                                          "pace": "rapido", "look": "cinema"}).json()
    for _ in range(240):
        j = c.get(f"/api/jobs/{r['job']}").json()
        if j["status"] in ("concluído", "erro"):
            break
        time.sleep(0.5)
    ok(j["status"] == "concluído" and j["result"] == p["id"], f"monta pelo app ({j.get('error') or 'ok'})")
    pr = projeto.load(p["id"])
    ok(pr["tracks"]["audio"][0]["in"] == 5 and len(pr["tracks"]["main"]) >= 3, "começa onde a pessoa escolheu, trocas rápidas")
    print("MÚSICA OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk, encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)

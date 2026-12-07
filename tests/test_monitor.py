"""Teste do Monitor 24/7 com uma live simulada (HLS local, igual Twitch/Kick/YouTube entregam).

Cenário A: live de 100 s → grava em blocos de 30 s, corta cada bloco, detecta o fim sozinho
           e NÃO grava o final repetido (playlist "fantasma").
Cenário B: botão "parar gravação" no meio da live → fecha o bloco atual e corta.
Uso:  python tests/test_monitor.py     (~4 min)
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")

from core import chat, config, jobs, monitor  # noqa: E402
import threading  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_mon_"))
cfg_backup = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp / "base")})
procs = []


def ok(cond, msg):
    print(("  ✅ " if cond else "  ❌ ") + msg)
    if not cond:
        raise SystemExit(1)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def fake_live(name: str, seconds: int) -> str:
    d = tmp / name
    d.mkdir()
    port = free_port()
    procs.append(subprocess.Popen(
        [config.ffmpeg_bin(), "-v", "error", "-re", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={seconds}",
         "-f", "lavfi", "-i", f"anoisesrc=a=0.02:d={seconds}", "-f", "lavfi", "-i", f"sine=f=440:d={seconds}",
         "-filter_complex", "[2:a]volume='if(lt(mod(t,25),4),0.9,0)':eval=frame[s];[1:a][s]amix=inputs=2:normalize=0[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-c:a", "aac",
         "-f", "hls", "-hls_time", "2", "-hls_list_size", "6", "-hls_flags", "delete_segments", str(d / "live.m3u8")]))
    procs.append(subprocess.Popen([sys.executable, "-m", "http.server", str(port)], cwd=d,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    for _ in range(40):
        if (d / "live.m3u8").exists():
            break
        time.sleep(0.5)
    time.sleep(2)
    return f"http://127.0.0.1:{port}/live.m3u8"


def idle(cid):
    s = monitor.snapshot()
    live = any(c["live"] for c in s["creators"] if c["id"] == cid)
    busy = any(j["status"] in ("rodando", "na fila") for j in jobs.listing())
    return not live and not busy


SETTINGS = dict(block_min=0.5, cuts_per_block=1, clip_len=10, quality="rapida", captions=False, layout="desfocado")

try:
    monitor.start()

    print("A) Live que termina sozinha")
    url = fake_live("a", 100)
    a = monitor.add_or_update({"channel": url, "name": "LiveA", **SETTINGS})
    monitor.set_enabled(True, 15)
    t = time.time()
    while time.time() - t < 240 and not (time.time() - t > 30 and idle(a["id"])):
        time.sleep(3)
    cuts = sorted((config.cuts_dir() / "LiveA").glob("*.mp4"))
    ok(len(cuts) in (3, 4), f"{len(cuts)} cortes (live de 100s em blocos de 30s → 3 ou 4)")
    ok(not any("p02" in c.name for c in cuts), "não regravou o final repetido")
    ok(all(config.probe(c)["height"] == 1920 for c in cuts), "cortes em 1080x1920")
    ok(not list((tmp / "base" / "Lives").rglob("*.ts")), "blocos brutos apagados (modo só cortes)")
    ok(any("encerrada" in line for line in monitor.LOG), "detectou o fim da live")
    monitor.remove(a["id"])

    print("B) Parar gravação manualmente")
    url = fake_live("b", 200)
    b = monitor.add_or_update({"channel": url, "name": "LiveB", **SETTINGS, "keep_raw": True})
    monitor.check_now()
    t = time.time()
    while not any(c["live"] for c in monitor.snapshot()["creators"]) and time.time() - t < 30:
        time.sleep(1)
    ok(any(c["live"] for c in monitor.snapshot()["creators"]), "começou a gravar")
    time.sleep(45)
    monitor.stop_recording(b["id"])
    t = time.time()
    while time.time() - t < 90 and not idle(b["id"]):
        time.sleep(2)
    cuts = list((config.cuts_dir() / "LiveB").glob("*.mp4"))
    raws = list((tmp / "base" / "Lives" / "LiveB").rglob("*.ts"))
    ok(len(cuts) == 2, f"{len(cuts)} cortes (bloco completo + bloco parcial fechado no stop)")
    ok(len(raws) == 2, "brutos mantidos (opção manter gravação)")
    ok(time.time() - t < 60, "parou rápido")

    monitor.remove(b["id"])

    print("C) Chat gravado junto e dividido por bloco")
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    chat.LiveChat.TWITCH_HOST = srv.getsockname()

    def irc():
        c, _ = srv.accept()
        c.recv(1024)
        t0 = time.time()
        i = 0
        while time.time() - t0 < 80:
            burst = 40 < time.time() - t0 < 48
            c.sendall(f":u{i % 400}!x@x PRIVMSG #canal :{'KKKKKKK' if burst else 'oi'}\r\n".encode())
            i += 1
            time.sleep(0.02 if burst else 0.4)
        c.close()

    threading.Thread(target=irc, daemon=True).start()
    real_sup = monitor._chat_supported
    monitor._chat_supported = lambda c: True
    url = fake_live("c", 70)
    cc = monitor.add_or_update({"channel": url, "name": "LiveC", **SETTINGS, "keep_raw": True})
    monitor.check_now()
    t = time.time()
    time.sleep(10)
    while time.time() - t < 200 and not idle(cc["id"]):
        time.sleep(3)
    monitor._chat_supported = real_sup
    side = sorted((tmp / "base" / "Lives" / "LiveC").rglob("*.chat.jsonl"))
    counts = [len(chat.load(str(p).replace(".chat.jsonl", ".ts"))) for p in side]
    ok(len(side) >= 2 and all(n > 0 for n in counts), f"chat salvo por bloco: {counts}")
    ok(max(counts) == counts[1], "a explosão de KKKK caiu no 2º bloco (30–60s), como esperado")
    jb = [j for j in jobs.listing() if j["label"].startswith("LiveC")]
    ok(all(j["status"] == "concluído" for j in jb), "cortes gerados usando o chat")

    print("\nMONITOR OK ✅")
finally:
    monitor.set_enabled(False)
    monitor.shutdown()
    for p in procs:
        p.kill()
    if cfg_backup is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(cfg_backup)
    shutil.rmtree(tmp, ignore_errors=True)

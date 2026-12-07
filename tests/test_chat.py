"""Testes do chat: parsers, gravação ao vivo (servidor IRC falso) e se o chat muda a escolha dos picos.
Uso:  python tests/test_chat.py
"""
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")

from core import chat, config, highlights  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_chat_"))


def ok(cond, msg):
    print(("  ✅ " if cond else "  ❌ ") + msg)
    if not cond:
        raise SystemExit(1)


def ff(*a):
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", *a], check=True)


def fake_chat(video, base_rate, bursts, seconds):
    """Chat normal (base_rate msg/s) + explosões de KKKK em `bursts` (segundos)."""
    random.seed(1)
    msgs, normal = [], ["boa tarde", "qual o jogo?", "salve", "first", "manda salve", "lag?", "kd o som"]
    t = 0.0
    while t < seconds:
        t += random.expovariate(base_rate)
        msgs.append({"t": t, "u": f"user{random.randint(1, 300)}", "m": random.choice(normal)})
    for b in bursts:
        for _ in range(140):
            msgs.append({"t": b + 3 + random.uniform(0, 8), "u": f"fan{random.randint(1, 2000)}",
                         "m": random.choice(["KKKKKKKKK", "KEKW", "CLIPA ISSO", "😂😂😂", "MDS KKKK", "pog"])})
    msgs.sort(key=lambda m: m["t"])
    chat.save(video, msgs)


try:
    print("1) Leitura das mensagens")
    ok(chat.parse_twitch("@badge-info=;color=#FF0000 :fulano!fulano@fulano.tmi.twitch.tv PRIVMSG #gaules :KKKKKK")
       == ("fulano", "KKKKKK"), "Twitch IRC (com tags)")
    ok(chat.parse_twitch(":tmi.twitch.tv 001 justinfan1 :Welcome") is None, "ignora mensagens do servidor")
    kick = json.dumps({"event": "App\\Events\\ChatMessageEvent", "data": json.dumps(
        {"content": "boa [emote:37226:KEKW]", "sender": {"username": "ciclano"}})})
    ok(chat.parse_kick(kick) == ("ciclano", "boa KEKW"), "Kick (com emote)")
    ok(chat.hype_weight("KKKKKKKK")[1] == "KKKK" and chat.hype_weight("clipa isso")[1] == "CLIPA"
       and chat.hype_weight("boa tarde")[0] == 0, "reconhece KKKK / CLIPA / mensagem normal")

    print("2) Gravação ao vivo (servidor de chat Twitch simulado)")
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    chat.LiveChat.TWITCH_HOST = srv.getsockname()

    def irc():
        c, _ = srv.accept()
        c.recv(1024)
        c.sendall(b":tmi.twitch.tv 001 justinfan :Welcome\r\nPING :tmi.twitch.tv\r\n")
        for i in range(50):
            c.sendall(f":u{i}!u{i}@x PRIVMSG #canal :KKKK {i}\r\n".encode())
            time.sleep(0.01)
        time.sleep(1.5)
        c.close()

    threading.Thread(target=irc, daemon=True).start()
    live_file = tmp / "live.chatlive.jsonl"
    t0 = time.time()
    lc = chat.LiveChat("twitch", "Canal", "", live_file, log=lambda m: None)
    time.sleep(1.5)
    lc.stop()
    ok(lc.count == 50, f"gravou {lc.count}/50 mensagens")
    sl = chat.slice_live(live_file, t0, time.time())
    ok(len(sl) == 50 and all(0 <= m["t"] < 5 for m in sl), "recorte por bloco com tempo relativo")

    print("3) Chat decide entre picos de áudio iguais")
    v = tmp / "live.mp4"
    ff("-f", "lavfi", "-i", "color=gray:s=640x360:r=15:d=150",
       "-f", "lavfi", "-i", "anoisesrc=a=0.02:d=150", "-f", "lavfi", "-i", "sine=f=440:d=150",
       "-filter_complex", "[2:a]volume='if(between(t,30,34)+between(t,70,74)+between(t,110,114),0.9,0)':eval=frame[s];"
       "[1:a][s]amix=inputs=2:normalize=0[a]", "-map", "0:v", "-map", "[a]",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(v))
    p_audio = highlights.find_highlights(v, 3, 20, use_chat=False)
    fake_chat(v, 1.5, [70], 150)
    p = highlights.find_highlights(v, 3, 20)
    best = min(p, key=lambda x: x["rank"])
    ok(best["start"] <= 72 <= best["end"], f"momento #1 = hype de 70s ({best['why']})")
    ok("KKKK" in best["why"] or "KEKW" in best["why"] or "CLIPA" in best["why"], "explica o motivo com as reações")
    ok(len(p_audio) == 3, "sem chat continua funcionando só com áudio")

    print("4) Áudio sem picos, só o chat explode")
    v2 = tmp / "conversa.mp4"
    ff("-f", "lavfi", "-i", "color=gray:s=640x360:r=15:d=150", "-f", "lavfi", "-i", "anoisesrc=a=0.05:d=150",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(v2))
    fake_chat(v2, 1.0, [95], 150)
    best = min(highlights.find_highlights(v2, 2, 20), key=lambda x: x["rank"])
    ok(best["start"] <= 97 <= best["end"], f"achou o momento do chat em 95s ({best['start']:.0f}–{best['end']:.0f}s)")

    print("\nCHAT OK ✅")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

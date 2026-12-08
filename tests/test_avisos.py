"""Avisos no celular por ntfy e Discord (servidores falsos locais). Uso: python tests/test_avisos.py"""
import json, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config, notify  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_av_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})
for k in ("ntfy", "discord", "telegram", "avisos"):
    notify.disconnect(k)
got = []


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/webhooks/1/bom"):
            return self._send({"name": "cortes-prontos"})
        self._send({"message": "Unknown Webhook"}, 404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        got.append((self.path, self.headers.get("Content-Type", ""), self.headers.get("User-Agent", ""), body))
        self._send({"id": "1"})


srv = HTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}"

try:
    print("ntfy")
    for bad in ("tem espaço", "abc"):
        try:
            notify.ntfy_connect(bad, BASE); ok(False, f"aceitou canal inválido {bad!r}")
        except ValueError:
            pass
    ok(True, "recusa nome de canal inválido")
    sug = notify.status_all()["ntfy"]["suggested"]
    ok(sug.startswith("cortespro-") and len(sug) >= 20 and notify.status_all()["ntfy"]["suggested"] == sug, f"sugere canal secreto e fixo ({sug})")
    st = notify.ntfy_connect(f"https://ntfy.sh/{sug}", BASE)  # aceita colar o link inteiro
    ok(st["ntfy"]["connected"] and st["ntfy"]["topic"] == sug, "conecta e guarda o canal")
    msg = json.loads(got[-1][3])
    ok(got[-1][1] == "application/json" and msg["topic"] == sug and "conectado" in msg["title"], "manda boas-vindas em JSON (UTF-8 seguro)")

    clip = tmp / "Cortes" / "Ele fez nessa ção.mp4"
    clip.parent.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x568:d=1", "-c:v", "libx264", str(clip)], check=True)
    got.clear()
    ok(notify.clip_ready(clip), "clip_ready avisa")
    msg = json.loads(got[-1][3])
    ok("Ele fez nessa ção" in msg["title"] and msg["tags"] == ["scissors"], "aviso traz o nome do corte com acento")

    print("Discord")
    try:
        notify.discord_connect("https://exemplo.com/nada"); ok(False, "aceitou link que não é webhook")
    except ValueError:
        ok(True, "recusa link que não é webhook")
    try:
        notify.discord_connect(f"{BASE}/api/webhooks/1/ruim"); ok(False, "aceitou webhook apagado")
    except ValueError:
        ok(True, "avisa quando o webhook não existe mais")
    got.clear()
    st = notify.discord_connect(f"{BASE}/api/webhooks/1/bom")
    ok(st["discord"]["connected"] and st["discord"]["channel"] == "cortes-prontos", "conecta e mostra o nome do webhook")
    ok("wait=true" in got[-1][0] and got[-1][2].startswith("CortesPro"), "manda com wait=true e User-Agent próprio")

    got.clear()
    ok(notify.clip_ready(clip), "clip_ready manda nos dois canais")
    paths = [g[0] for g in got]
    ok(any(p == "/" for p in paths) and any("/api/webhooks/1/bom" in p for p in paths), "chegou no ntfy e no Discord")
    disc = [g for g in got if "webhooks" in g[0]][-1]
    ok(disc[1].startswith("multipart/form-data") and b'name="files[0]"' in disc[3] and b"payload_json" in disc[3], "Discord recebe o vídeo junto")

    notify.set_option("discord", send_video=False)
    got.clear(); notify.clip_ready(clip)
    disc = [g for g in got if "webhooks" in g[0]][-1]
    ok(disc[1] == "application/json", "sem vídeo quando desligado")

    notify.set_option("ntfy", enabled=False)
    got.clear(); notify.clip_ready(clip)
    ok(not any(g[0] == "/" for g in got), "ntfy pausado não recebe")

    notify.set_option("avisos", platform="shorts")
    ok(notify.status_all()["platform"] == "shorts", "troca a rede da legenda do aviso")

    print("API")
    from fastapi.testclient import TestClient
    import app as appmod
    c = TestClient(appmod.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))
    r = c.get("/api/avisos").json()
    ok(r["discord"]["connected"] and r["ntfy"]["connected"], "GET /api/avisos")
    r = c.post("/api/avisos", json={"channel": "ntfy", "topic": "x y"})
    ok(r.status_code == 400 and "inválido" in r.json()["detail"], "erro claro na API")
    got.clear()
    r = c.post("/api/avisos", json={"channel": "discord", "test": True})
    ok(r.status_code == 200 and b"Teste do CortesPro" in got[-1][3], "botão de teste")
    r = c.post("/api/avisos", json={"channel": "discord", "disconnect": True}).json()
    ok(not r["discord"]["connected"], "desconecta")

    # erro na rede nunca derruba o corte
    srv.shutdown(); srv.server_close()
    notify.set_option("ntfy", enabled=True)
    ok(notify.clip_ready(clip) is False, "servidor fora do ar não quebra nada")
    print("AVISOS OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

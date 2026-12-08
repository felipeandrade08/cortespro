"""Telegram: conectar o robô, achar o chat e mandar o corte com legenda. Uso: python tests/test_telegram.py"""
import json, re, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config, notify  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_tg_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})
TOKEN = "123456:ABC-teste"
got = []


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


class FakeTG(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self): self.do_POST()

    def do_POST(self):
        m = re.match(r"/bot([^/]+)/(\w+)", self.path)
        token, method = m.group(1), m.group(2)
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if token != TOKEN:
            return self._send({"ok": False, "description": "Unauthorized"})
        got.append((method, self.headers.get("Content-Type", ""), body))
        if method == "getMe":
            return self._send({"ok": True, "result": {"username": "MeuCortesBot"}})
        if method == "getUpdates":
            return self._send({"ok": True, "result": [{"update_id": 1, "message": {"chat": {"id": 987654}, "text": "/start cortespro"}}]})
        return self._send({"ok": True, "result": {}})


try:
    srv = HTTPServer(("127.0.0.1", 0), FakeTG)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    notify.API = f"http://127.0.0.1:{srv.server_port}"

    try:
        notify.connect("token-errado"); ok(False, "token errado devia falhar")
    except ValueError as e:
        ok("não aceito" in str(e), "token errado: mensagem clara")
    st = notify.connect(TOKEN)
    ok(st["bot"] == "MeuCortesBot" and st["link"].endswith("t.me/MeuCortesBot?start=cortespro"), "mostra o link pra tocar em Iniciar")
    ok(notify.find_chat() == 987654 and notify.status()["connected"], "achou o chat depois do /start")
    ok(any(m == "sendMessage" for m, _, _ in got), "mandou a mensagem de boas-vindas")

    clip = tmp / "corte.mp4"
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=320x568:d=2", "-c:v", "libx264", str(clip)], check=True)
    clip.with_suffix(".json").write_text(json.dumps({"social": {"tiktok": {"title": "T", "caption": "Ele caiu sozinho 😂\n\n#gta #fyp"}}}))
    got.clear()
    ok(notify.clip_ready(clip), "corte enviado")
    m, ctype, body = got[-1]
    ok(m == "sendVideo" and "multipart/form-data" in ctype and b"#gta #fyp" in body and clip.read_bytes()[:100] in body,
       "foi como vídeo, com a legenda e hashtags do TikTok")

    notify.configure(enabled=False)
    got.clear()
    ok(not notify.clip_ready(clip) and not got, "desligado: não manda nada")
    notify.API = "http://127.0.0.1:9"
    notify.configure(enabled=True)
    ok(notify.clip_ready(clip) is False, "Telegram fora do ar: não derruba o corte")
    print("\nTELEGRAM OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

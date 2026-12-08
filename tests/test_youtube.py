"""YouTube: conectar (OAuth), enviar em pedaços, agendar e estatísticas. Uso: python tests/test_youtube.py"""
import json, os, re, shutil, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config, youtube  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_yt_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})
G = {"meta": None, "bytes": b"", "chunks": 0}


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


class FakeGoogle(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _json(self, obj, code=200, headers=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/yt/channels"):
            return self._json({"items": [{"snippet": {"title": "Central Clips"}}]})
        if self.path.startswith("/yt/videos"):
            ids = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)["id"][0].split(",")
            return self._json({"items": [{"id": i, "statistics": {"viewCount": "1500", "likeCount": "120"}} for i in ids]})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/token":
            f = urllib.parse.parse_qs(body.decode())
            if f["grant_type"][0] == "authorization_code":
                return self._json({"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600})
            return self._json({"access_token": "AT2", "expires_in": 3600})
        if self.path.startswith("/upload"):
            G["meta"] = json.loads(body)
            G["size"] = int(self.headers["X-Upload-Content-Length"])
            return self._json({}, headers={"Location": f"http://127.0.0.1:{self.server.server_port}/session/1"})

    def do_PUT(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        G["bytes"] += data
        G["chunks"] += 1
        if len(G["bytes"]) < G["size"]:
            self.send_response(308); self.send_header("Range", f"bytes=0-{len(G['bytes']) - 1}")
            self.send_header("Content-Length", "0"); self.end_headers(); return
        return self._json({"id": "abc123XYZ"}, 201)


try:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeGoogle)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    youtube.AUTH_URL, youtube.TOKEN_URL, youtube.API, youtube.UPLOAD = base + "/auth", base + "/token", base + "/yt", base + "/upload"
    youtube.CHUNK = 256 * 1024

    try:
        youtube.set_client("errado", "x"); ok(False, "devia recusar")
    except ValueError:
        ok(True, "ID do cliente errado: mensagem clara")
    youtube.set_client("123-abc.apps.googleusercontent.com", "segredo")
    url = youtube.auth_url("http://127.0.0.1:8765/oauth/youtube")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    ok(q["access_type"] == ["offline"] and "youtube.upload" in q["scope"][0], "login pede permissão de envio (offline)")
    try:
        youtube.finish_auth("CODE", "estado-falso"); ok(False, "devia recusar")
    except ValueError:
        ok(True, "bloqueia retorno de login forjado (state)")
    st = youtube.finish_auth("CODE", q["state"][0])
    ok(st["connected"] and st["channel"] == "Central Clips", "conectado ao canal")

    v = tmp / "corte.mp4"
    v.write_bytes(os.urandom(700_000))
    steps = []
    res = youtube.upload(v, "Ele caiu sozinho 😂 #shorts", "legenda", ["#gta", "#shorts"], publish_at="2026-12-09T19:00",
                         progress=lambda p, m: steps.append(m))
    ok(G["bytes"] == v.read_bytes() and G["chunks"] == 3, f"vídeo enviado inteiro em {G['chunks']} pedaços (retomável)")
    s = G["meta"]["status"]
    ok(s["privacyStatus"] == "private" and s["publishAt"].endswith("Z"), f"agendado: {s['publishAt']}")
    ok(G["meta"]["snippet"]["tags"] == ["gta", "shorts"] and res["url"].endswith("/shorts/abc123XYZ"), "tags limpas e link do Short")
    youtube._access["exp"] = 0
    ok(youtube.stats(["abc123XYZ"])["abc123XYZ"]["viewCount"] == 1500, "lê visualizações (renova o acesso sozinho)")
    print("\nYOUTUBE OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

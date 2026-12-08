"""IA local: Ollama fechado / aberto sem modelo / baixar modelo pelo app. Uso: python tests/test_ollama.py"""
import json, os, shutil, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config, curation  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_oll_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})
installed = []


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        b = json.dumps({"models": [{"name": n} for n in installed]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200); self.end_headers()
        for ev in [{"status": "pulling manifest"}, {"status": "downloading", "total": 3_000_000_000, "completed": 1_500_000_000},
                   {"status": "downloading", "total": 3_000_000_000, "completed": 3_000_000_000}, {"status": "success"}]:
            self.wfile.write((json.dumps(ev) + "\n").encode())
        installed.append(req["model"])


try:
    curation.OLLAMA = "http://127.0.0.1:9"
    st = curation.ollama_status()
    ok(not st["running"], "Ollama fechado: detectado como desligado")

    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    curation.OLLAMA = f"http://127.0.0.1:{srv.server_port}"
    installed.append("nomic-embed-text:latest")
    st = curation.ollama_status()
    ok(st["running"] and st["models"] == [], "Ollama aberto sem modelo de texto (embedding é ignorado)")

    steps = []
    curation.pull_model("gemma3:4b", lambda p, m: steps.append((round(p), m)))
    ok(any("1.5 de 3.0 GB" in m for _, m in steps) and steps[-1][0] == 100, f"progresso do download: {steps[1][1]}")
    st = curation.ollama_status()
    ok(st["models"] == ["gemma3:4b"] and curation.pick_model(st["models"]) == "gemma3:4b", "modelo instalado e escolhido")
    ok(config.load().get("llm_model") == "gemma3:4b", "fica salvo como o modelo do app")
    print("\nOLLAMA OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

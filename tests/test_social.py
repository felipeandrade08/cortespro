"""Legendas e hashtags por rede. Uso: python tests/test_social.py"""
import json, shutil, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config, curation, social  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_soc_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp), "hashtags_fixas": "#centralclips"})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


FALA = "KKKKK mano ele caiu do penhasco sozinho no GTA não acredito que ele fez isso de novo pessoal"
try:
    print("1) Sem IA (modelo próprio)")
    curation.OLLAMA = "http://127.0.0.1:9"
    r = social.generate("", "", FALA, "Erikon's Quest", "GTA 6 - Esse resgate saiu do CONTROLE")
    ok(set(r) >= set(social.PLATFORMS), "textos pras 4 redes")
    ok(all("#centralclips" in r[p]["hashtags"] for p in social.PLATFORMS), "sua hashtag fixa em todas")
    ok("#gta" in r["tiktok"]["hashtags"], "detectou o assunto (GTA)")
    ok(all("Erikon's Quest" in r[p]["caption"] for p in social.PLATFORMS), "crédito ao criador da live")
    ok(r["shorts"]["title"].endswith("#shorts") and len(r["shorts"]["title"]) <= 100, f"título do Shorts: {r['shorts']['title']}")
    ok(not social._plain(r["tiktok"]["title"]).endswith((" nao", " que", " de")), "gancho não termina pendurado")
    ok(len(r["tiktok"]["hashtags"]) <= 5 and len(r["shorts"]["hashtags"]) <= 3, "limite de hashtags por rede")

    print("2) Com IA local (Ollama simulado)")

    class Fake(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_GET(self):
            b = json.dumps({"models": [{"name": "gemma3:4b"}]}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            d = {p: {"titulo": "Ele caiu do penhasco SOZINHO 😂", "legenda": "Não acredito que ele fez isso de novo. Você faria? 👇",
                     "hashtags": ["#GTA6", "gtarp", "Humor"]} for p in social.PLATFORMS}
            b = json.dumps({"message": {"content": json.dumps(d)}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    curation.OLLAMA = f"http://127.0.0.1:{srv.server_port}"
    r = social.generate("", "", FALA, "Erikon's Quest", "GTA 6")
    ok(r.get("_ai") == "gemma3:4b" and r["tiktok"]["title"].startswith("Ele caiu"), "IA escreveu o título")
    ok("#gta6" in r["tiktok"]["hashtags"] and "#humor" in r["tiktok"]["hashtags"], "hashtags limpas (minúsculas, sem # duplo)")
    ok("#shorts" in r["shorts"]["hashtags"] and r["shorts"]["title"].endswith("#shorts"), "Shorts sempre com #shorts")
    ok("Erikon's Quest" in r["reels"]["caption"], "crédito mantido mesmo com IA")
    print("\nSOCIAL OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

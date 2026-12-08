"""Acesso pelo celular + proteções do servidor. Uso: python tests/test_celular.py"""
import os, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CORTESPRO_NO_BROWSER"] = "1"
from core import config, remoto  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_cel_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


try:
    from fastapi.testclient import TestClient
    import app as webapp
    remoto.start = lambda app: None  # não sobe servidor de verdade no teste
    remoto.stop = lambda: None
    pc = TestClient(webapp.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50001))
    cel = TestClient(webapp.app, base_url="http://192.168.0.50:8766", client=("192.168.0.77", 50002), follow_redirects=False)

    print("1) No PC")
    ok(pc.get("/").status_code == 200, "PC abre normalmente")
    ok(pc.get("/", headers={"host": "site-do-mal.com:8765"}).status_code == 403, "bloqueia DNS rebinding (Host estranho)")
    ok(pc.post("/api/brand", json={}, headers={"origin": "http://site-do-mal.com"}).status_code == 403,
       "bloqueia site malicioso mandando comandos (Origin estranho)")
    ok(pc.post("/api/brand", json={}, headers={"origin": "http://127.0.0.1:8765"}).status_code == 200, "a própria tela do app pode")
    r = pc.post("/api/remote", json={"enabled": True}).json()
    token = remoto.settings()["token"]
    ok(r["enabled"] and (r["url"] is None or token in r["url"]), f"ligou o acesso pelo celular ({r['url']})")
    ok(r["url"] is None or r["qr"].startswith("<?xml") or "<svg" in r["qr"], "gera o QR code")

    print("2) Celular sem o código")
    ok(cel.get("/").status_code == 401 and "QR code" in cel.get("/").text, "sem código: pede pra escanear o QR")
    ok(cel.get("/api/files").status_code == 401, "API protegida")
    ok(cel.get("/?t=errado").status_code == 401, "código errado não entra")

    print("3) Celular com o código do QR")
    r = cel.get(f"/?t={token}")
    ok(r.status_code == 303 and r.headers["location"] in ("/", "/m/") and "cp_t=" in r.headers.get("set-cookie", ""),
       "QR válido: guarda o cookie e limpa o endereço")
    cel.cookies.set("cp_t", token)
    ok(cel.get("/").status_code == 200 and cel.get("/api/files").status_code == 200, "com o cookie: usa o app")
    ok(cel.get("/api/status").json()["remote_client"] is True, "a tela sabe que está no celular")
    ok(cel.post("/api/quit").status_code == 403, "celular não fecha o app do PC")
    ok(cel.post("/api/open-folder").status_code == 403, "celular não abre pastas no PC")
    ok(cel.get("/api/remote").status_code == 403, "celular não mexe no acesso remoto")

    print("4) Desconectar celulares")
    pc.post("/api/remote", json={"new_token": True})
    ok(cel.get("/api/files").status_code == 401, "código novo: celular antigo perde o acesso")

    print("5) PWA")
    sw = pc.get("/sw.js")
    ok(sw.status_code == 200 and "javascript" in sw.headers["content-type"], "service worker na raiz")
    m = pc.get("/static/manifest.webmanifest").json()
    ok(m["display"] == "standalone" and any(i.get("purpose") == "maskable" for i in m["icons"]), "manifest com ícone pra Android")
    print("\nCELULAR OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

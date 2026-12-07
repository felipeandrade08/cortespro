"""Atualização assinada: aceita só manifesto assinado e instalador com o hash certo. Uso: python tests/test_update.py <chave_privada.pem>"""
import base64, hashlib, json, os, shutil, sys, tempfile, threading
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from core import __version__, config, update  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_upd_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp / "base")})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


try:
    key = serialization.load_pem_private_key(Path(sys.argv[1]).read_bytes(), None)
    www = tmp / "www"; www.mkdir()
    srv = HTTPServer(("127.0.0.1", 0), partial(Q, directory=str(www)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    exe = www / "CortesPro-Setup-9.9.9.exe"; exe.write_bytes(os.urandom(300_000))

    def publish(version, sha, signer=key):
        m = json.dumps({"version": version, "url": f"{base}/{exe.name}", "sha256": sha, "notes": "teste"}).encode()
        (www / "atualizacao.json").write_bytes(m)
        (www / "atualizacao.json.sig").write_text(base64.b64encode(signer.sign(m)).decode())

    cfg = config.load(); cfg["update_url"] = f"{base}/atualizacao.json"; config.save(cfg)
    good_sha = hashlib.sha256(exe.read_bytes()).hexdigest()

    publish("9.9.9", good_sha)
    st = update.check()
    ok(st["available"] and st["available"]["version"] == "9.9.9", f"achou a versão nova (atual {__version__})")
    path = update.download_and_install()
    ok(Path(path).read_bytes() == exe.read_bytes(), "baixou e conferiu o instalador")

    publish(__version__, good_sha)
    ok(update.check()["available"] is None, "mesma versão: nada a fazer")

    publish("9.9.9", good_sha, signer=Ed25519PrivateKey.generate())
    st = update.check()
    ok(st["available"] is None and "assinatura" in (st["error"] or ""), "assinatura de outra chave: rejeitada")

    publish("9.9.9", good_sha)
    m = (www / "atualizacao.json").read_bytes().replace(b"CortesPro-Setup", b"Virus-Setup")
    (www / "atualizacao.json").write_bytes(m)
    ok(update.check()["available"] is None, "manifesto adulterado depois de assinado: rejeitado")

    publish("9.9.9", "0" * 64)
    update.check()
    try:
        update.download_and_install(); ok(False, "hash errado devia falhar")
    except RuntimeError as e:
        ok("não confere" in str(e), "instalador com hash diferente: cancelado")
    print("\nATUALIZAÇÃO OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

"""Aba Apoie: Pix copia e cola (BR Code) e abertura rápida. Uso: python tests/test_apoio.py"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import apoio  # noqa: E402


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


ok(apoio.crc16("123456789") == "29B1", "CRC16-CCITT do padrão do Pix")
c = apoio.brcode("fulano@exemplo.com", "José da Silva Ção", "São Paulo", 10)
ok(c.startswith("000201") and "br.gov.bcb.pix" in c and "5405" + "10.00" in c, "campos do BR Code")
ok("JOSE DA SILVA CAO" in c and "SAO PAULO" in c, "nome e cidade sem acento, como o Pix exige")
ok(c[-8:-4] == "6304" and apoio.crc16(c[:-4]) == c[-4:], "CRC confere")
ok("54" + "05" not in apoio.brcode("x@y.com", "A", "B"), "sem valor: quem paga digita")

orig = apoio.ARQ.read_text(encoding="utf-8")
try:
    d = json.loads(orig)
    d.update(pix_chave="", pix_nome="", pix_cidade="")
    apoio.ARQ.write_text(json.dumps(d), encoding="utf-8")
    from fastapi.testclient import TestClient
    import app as appmod
    tc = TestClient(appmod.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))
    r = tc.get("/api/apoio").json()
    ok(r["configured"] is False and r["repo"].startswith("https://github.com/"), "sem chave: aba mostra 'em breve'")
    ok(tc.get("/api/apoio/pix").status_code == 400, "sem chave: não gera Pix")
    d.update(pix_chave="fulano@exemplo.com", pix_nome="Fulano", pix_cidade="Recife")
    apoio.ARQ.write_text(json.dumps(d), encoding="utf-8")
    r = tc.get("/api/apoio/pix?valor=25").json()
    ok("540525.00" in r["payload"] and r["qr"].startswith("data:image/svg+xml;base64,"), "gera Pix de R$ 25 com QR")
    ok(tc.get("/api/apoio/pix?valor=-3").status_code == 400, "recusa valor inválido")
    html = (ROOT / "static" / "splash.html").read_text(encoding="utf-8")
    ok("?abertura=1" in html and "porta" in html, "tela de abertura entra no app sozinha")
finally:
    apoio.ARQ.write_text(orig, encoding="utf-8")
print("APOIO OK ✅")

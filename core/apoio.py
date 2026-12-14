"""Aba "Apoie o CortesPro": o app é grátis e quem quiser pode contribuir pelo Pix.

Os dados de quem recebe ficam em core/apoio.json (vêm com o app; quem publica as versões preenche).
O QR do Pix é o "Pix copia e cola" padrão do Banco Central (BR Code estático), feito aqui mesmo, sem
mandar nada pra lugar nenhum.
"""
from __future__ import annotations

import base64
import io
import json
import re
import unicodedata
from pathlib import Path

ARQ = Path(__file__).resolve().parent / "apoio.json"
REPO = "https://github.com/felipeandrade08/cortespro"


def dados() -> dict:
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    chave = str(d.get("pix_chave") or "").strip()
    return {"configured": bool(chave and d.get("pix_nome") and d.get("pix_cidade")), "chave": chave,
            "nome": str(d.get("pix_nome") or "").strip(), "cidade": str(d.get("pix_cidade") or "").strip(),
            "valores": [v for v in d.get("valores") or [5, 10, 25, 50] if isinstance(v, (int, float)) and v > 0][:6],
            "links": [l for l in d.get("links") or [] if isinstance(l, dict) and str(l.get("url", "")).startswith("https://")][:6],
            "repo": REPO}


def _ascii(s: str, n: int) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9 .\-@]", "", s).strip().upper()[:n]


def _f(tag: str, val: str) -> str:
    return f"{tag}{len(val):02d}{val}"


def crc16(payload: str) -> str:
    crc = 0xFFFF
    for ch in payload.encode("utf-8"):
        crc ^= ch << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


def brcode(chave: str, nome: str, cidade: str, valor: float | None = None, txid: str = "CORTESPRO",
           mensagem: str = "Apoio ao CortesPro") -> str:
    """Pix copia e cola (estático). Valor opcional: sem valor, quem paga digita."""
    conta = _f("00", "br.gov.bcb.pix") + _f("01", chave.strip())
    if mensagem:
        conta += _f("02", mensagem[:40])
    p = _f("00", "01") + _f("26", conta) + _f("52", "0000") + _f("53", "986")
    if valor:
        p += _f("54", f"{float(valor):.2f}")
    p += _f("58", "BR") + _f("59", _ascii(nome, 25) or "CORTESPRO") + _f("60", _ascii(cidade, 15) or "BRASIL")
    p += _f("62", _f("05", re.sub(r"[^A-Za-z0-9]", "", txid)[:25] or "***"))
    p += "6304"
    return p + crc16(p)


def pix(valor: float | None = None) -> dict:
    d = dados()
    if not d["configured"]:
        raise ValueError("O Pix ainda não foi configurado.")
    if valor is not None and not (0 < float(valor) <= 10000):
        raise ValueError("Valor inválido.")
    code = brcode(d["chave"], d["nome"], d["cidade"], valor)
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(code, image_factory=qrcode.image.svg.SvgPathFillImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return {"payload": code, "qr": "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode(),
            "valor": valor, "nome": d["nome"]}

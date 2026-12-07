"""Gera os arquivos de atualização assinados pra publicar no seu site.

Uso:
  python ferramentas/publicar_atualizacao.py CortesPro-Setup-1.1.0.exe https://seusite.com/downloads/CortesPro-Setup-1.1.0.exe \
         --chave caminho/cortespro-chave-privada-atualizacao.pem --notas "Correções e melhorias"

Saída (na mesma pasta do instalador): atualizacao.json e atualizacao.json.sig
Suba os dois no endereço configurado em update_url (o app procura <update_url> e <update_url>.sig).

IMPORTANTE: a chave privada é o que garante que só VOCÊ publica atualizações. Não suba ela pro site,
não mande pra ninguém e guarde um backup. Se perder, os apps já instalados não aceitam mais atualizações.
"""
import argparse
import base64
import hashlib
import json
import re
from pathlib import Path

from cryptography.hazmat.primitives import serialization

ap = argparse.ArgumentParser()
ap.add_argument("instalador")
ap.add_argument("url", help="endereço público onde o .exe vai ficar")
ap.add_argument("--chave", required=True)
ap.add_argument("--notas", default="")
a = ap.parse_args()

exe = Path(a.instalador)
m = re.search(r"(\d+\.\d+\.\d+)", exe.name)
if not m:
    raise SystemExit("Não achei a versão no nome do instalador (ex: CortesPro-Setup-1.1.0.exe)")
h = hashlib.sha256()
with exe.open("rb") as f:
    while chunk := f.read(1 << 20):
        h.update(chunk)
manifest = json.dumps({"version": m.group(1), "url": a.url, "sha256": h.hexdigest(), "notes": a.notas},
                      ensure_ascii=False, indent=1).encode()
key = serialization.load_pem_private_key(Path(a.chave).read_bytes(), password=None)
sig = base64.b64encode(key.sign(manifest)).decode()
(exe.parent / "atualizacao.json").write_bytes(manifest)
(exe.parent / "atualizacao.json.sig").write_text(sig)
print(f"OK: versão {m.group(1)} assinada. Suba atualizacao.json e atualizacao.json.sig junto do instalador.")

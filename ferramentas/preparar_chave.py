"""Usado pelo robô "Publicar versão": lê a chave do segredo CORTESPRO_CHAVE_PRIVADA, conserta o formato
(quebras de linha perdidas ao colar, espaços, \\r do Windows, aspas) e confere se é a MESMA chave do app.
Uso: CHAVE=... python ferramentas/preparar_chave.py saida.pem
"""
import base64
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

raw = os.environ.get("CHAVE", "")
if not raw.strip():
    sys.exit("ERRO: o segredo CORTESPRO_CHAVE_PRIVADA está vazio ou não existe "
             "(Settings > Secrets and variables > Actions > New repository secret).")
if "PUBLIC KEY" in raw:
    sys.exit("ERRO: o segredo tem uma chave PÚBLICA. Cole o conteúdo do arquivo cortespro-chave-privada-atualizacao.pem.")

# pega só o miolo base64, venha como vier (uma linha, com espaços, com \r, com ou sem BEGIN/END)
body = re.sub(r"-----(BEGIN|END)[A-Z ]*-----", " ", raw)
body = re.sub(r"[^A-Za-z0-9+/=]", "", body)
try:
    der = base64.b64decode(body, validate=True)
except Exception:
    sys.exit("ERRO: o conteúdo do segredo não parece uma chave. Abra o .pem no Bloco de Notas, copie TUDO e cole de novo.")
pem = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(base64.b64encode(der).decode()[i:i + 64]
                                               for i in range(0, len(base64.b64encode(der)), 64)) + "\n-----END PRIVATE KEY-----\n"

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

try:
    key = serialization.load_pem_private_key(pem.encode(), password=None)
except Exception as e:
    sys.exit(f"ERRO: não consegui ler a chave ({type(e).__name__}). Copie de novo o conteúdo inteiro do .pem.")
if not isinstance(key, Ed25519PrivateKey):
    sys.exit("ERRO: essa não é a chave de atualização do CortesPro (tipo de chave diferente).")

from core import update  # noqa: E402

msg = b"teste-cortespro"
if not update.verify(msg, base64.b64encode(key.sign(msg)).decode()):
    sys.exit("ERRO: essa chave não é a mesma que vai dentro do app (core/update_pubkey.txt). "
             "Use o arquivo cortespro-chave-privada-atualizacao.pem original.")
Path(sys.argv[1]).write_text(pem)
os.chmod(sys.argv[1], 0o600)
print("Chave OK: confere com a chave pública do app.")

"""Roda os testes do CortesPro um por um e mostra um resumo. Uso: python ferramentas/rodar_testes.py [nomes...]

Cada teste usa um config.json próprio (não mexe no seu) e tem tempo máximo.
Sai com erro se algum falhar (é o que trava a publicação no GitHub Actions).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Ordem: rápidos primeiro. Os que precisam de chave/Ollama/navegador ficam de fora por padrão.
PADRAO = ["test_acentos", "test_suporte", "test_edicao", "test_social", "test_avisos", "test_telegram",
          "test_youtube", "test_render", "test_layouts", "test_celular", "test_auto", "test_curation",
          "test_e2e", "test_whisper_audio"]


def main(names: list[str]) -> int:
    names = names or PADRAO
    tmp = Path(tempfile.mkdtemp(prefix="cortespro_ci_"))
    res = []
    for n in names:
        env = {**os.environ, "CORTESPRO_CONFIG": str(tmp / f"{n}.json"), "CORTESPRO_FORCE_CPU": "1",
               "CORTESPRO_NO_BROWSER": "1", "PYTHONIOENCODING": "utf-8"}
        print(f"\n===== {n} =====", flush=True)
        t0 = time.time()
        try:
            r = subprocess.run([sys.executable, str(ROOT / "tests" / f"{n}.py")], cwd=ROOT, env=env, timeout=1500)
            code = r.returncode
        except subprocess.TimeoutExpired:
            code = "tempo esgotado"
        res.append((n, code, time.time() - t0))
    print("\n===== RESUMO =====")
    for n, code, dt in res:
        print(f"{'OK  ' if code == 0 else 'FALHOU'}  {n:<22} {dt:6.0f}s" + ("" if code == 0 else f"  ({code})"))
    bad = [n for n, c, _ in res if c != 0]
    print(f"\n{len(res) - len(bad)}/{len(res)} passaram" + (f"; falharam: {', '.join(bad)}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

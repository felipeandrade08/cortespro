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
          "test_e2e", "test_whisper_audio", "test_editor", "test_apoio", "test_janela", "test_musica"]


SO_LINUX = {"test_janela"}  # usa um navegador falso em shell script
LIMITE = int(os.environ.get("CORTESPRO_TESTE_LIMITE", "600"))  # segundos por teste


def main(names: list[str]) -> int:
    names = names or [n for n in PADRAO if not (sys.platform == "win32" and n in SO_LINUX)]
    tmp = Path(tempfile.mkdtemp(prefix="cortespro_ci_"))
    res = []
    for n in names:
        env = {**os.environ, "CORTESPRO_CONFIG": str(tmp / f"{n}.json"), "CORTESPRO_FORCE_CPU": "1",
               "CORTESPRO_NO_BROWSER": "1", "PYTHONIOENCODING": "utf-8",
               "PYTHONUNBUFFERED": "1"}
        print(f"\n===== {n} =====", flush=True)
        t0 = time.time()
        try:
            # se travar, o faulthandler mostra ONDE travou (pilha de cada thread) antes de matar o teste
            boot = ("import faulthandler,sys,runpy;faulthandler.dump_traceback_later(%d,exit=True);"
                    "sys.argv=[sys.argv[1]];runpy.run_path(sys.argv[0],run_name='__main__')" % LIMITE)
            r = subprocess.run([sys.executable, "-u", "-c", boot, str(ROOT / "tests" / f"{n}.py")], cwd=ROOT, env=env,
                               timeout=LIMITE + 60)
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

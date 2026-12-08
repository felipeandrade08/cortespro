"""Janela própria do app (Edge/Chrome em modo app) e opção navegador. Uso: python tests/test_janela.py"""
import os, shutil, stat, sys, tempfile, time, webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import config, janela  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_jan_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp / "base")})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


try:
    log = tmp / "args.txt"
    fake = tmp / "msedge"
    fake.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {log}\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    opened = []
    webbrowser.open = lambda u: opened.append(u) or True

    print("1) Janela própria")
    os.environ["CORTESPRO_BROWSER"] = str(fake)
    ok(janela.mode() == "janela", "padrão é abrir em janela")
    ok(janela.open_ui("http://127.0.0.1:8765") == "janela", "abriu em modo app")
    for _ in range(30):
        if log.exists(): break
        time.sleep(0.1)
    args = log.read_text().split("\n")
    ok("--app=http://127.0.0.1:8765" in args, "sem barra de endereço (--app)")
    ok(any(a.startswith("--user-data-dir=") and a.endswith("janela") for a in args), "perfil separado do navegador da pessoa")
    ok(not opened, "não abriu o navegador comum")

    print("2) Preferência navegador")
    config.save({**config.load(), "open_in": "navegador"})
    log.unlink()
    ok(janela.open_ui("http://127.0.0.1:8765") == "navegador" and opened, "abriu no navegador padrão")
    ok(not log.exists(), "não abriu a janela de app")

    print("3) PC sem Edge nem Chrome")
    config.save({**config.load(), "open_in": "janela"})
    os.environ["CORTESPRO_BROWSER"] = str(tmp / "nao-existe.exe")
    janela.shutil.which = lambda n: None
    opened.clear()
    ok(janela.open_ui("http://127.0.0.1:8765") == "navegador" and opened, "cai pro navegador sem erro")
    print("\nJANELA OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

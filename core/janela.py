"""Abre o CortesPro numa janela própria de aplicativo, sem barra de endereço nem abas.

Usa o "modo app" do Microsoft Edge (vem em todo Windows 10/11) ou do Google Chrome, com um perfil
separado: a janela tem o ícone e o nome do CortesPro, não mistura com o navegador da pessoa e lembra
tamanho e posição. Se nenhum dos dois for encontrado, ou se a pessoa preferir, abre no navegador padrão.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

from . import config

MODES = ("janela", "navegador")


def mode() -> str:
    m = config.load().get("open_in", "janela")
    return m if m in MODES else "janela"


def _candidates() -> list[str]:
    out: list[str] = []
    if sys.platform == "win32":
        for base in filter(None, (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                                  os.environ.get("LOCALAPPDATA"))):
            out += [str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
                    str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")]
        try:  # caminho registrado no Windows (pega instalações fora do lugar padrão)
            import winreg
            for exe in ("msedge.exe", "chrome.exe"):
                for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                    try:
                        with winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                            out.append(winreg.QueryValue(k, None))
                    except OSError:
                        pass
        except ImportError:
            pass
    elif sys.platform == "darwin":
        out += ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        w = shutil.which(name)
        if w:
            out.append(w)
    extra = os.environ.get("CORTESPRO_BROWSER")  # força um executável (testes / casos especiais)
    if extra:
        out.insert(0, extra)
    return out


def find_browser() -> str | None:
    for c in _candidates():
        if c and Path(c).exists():
            return c
    return None


def app_command(exe: str, url: str) -> list[str]:
    profile = config.user_data_dir() / "janela"
    profile.mkdir(parents=True, exist_ok=True)
    return [exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1420,900",
            "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]


def open_ui(url: str, force: str | None = None) -> str:
    """Abre a interface. Retorna 'janela' ou 'navegador' (o que foi usado de fato)."""
    if (force or mode()) == "janela":
        exe = find_browser()
        if exe:
            try:
                subprocess.Popen(app_command(exe, url), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True)
                return "janela"
            except OSError:
                pass
    webbrowser.open(url)
    return "navegador"

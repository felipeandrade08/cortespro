#!/usr/bin/env bash
# Gera o CortesPro-Setup-<versão>.exe a partir do Linux (não precisa de Windows).
# Requisitos: makensis (apt install nsis), uv (pip install uv), pefile (pip install pefile), curl, unzip.
# Uso: bash instalador/gerar_instalador.sh
set -euo pipefail
cd "$(dirname "$0")/.."
RAIZ=$PWD
VERSAO=$(python3 -c "import re;print(re.search(r'\"(.+)\"',open('core/__init__.py').read())[1])")
B=$RAIZ/instalador/build; P=$B/CortesPro
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20250604/cpython-3.12.11+20250604-x86_64-pc-windows-msvc-install_only.tar.gz"
FF_URL="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl-shared.zip"

echo "== CortesPro $VERSAO =="
rm -rf "$P"; mkdir -p "$B/dl" "$P/runtime" "$P/ffmpeg/bin" "$P/app" "$RAIZ/instalador/saida"

echo "-> Python portátil 64 bits"
[ -f "$B/dl/py.tar.gz" ] || curl -fL -o "$B/dl/py.tar.gz" "$PY_URL"
tar xzf "$B/dl/py.tar.gz" -C "$P/runtime"
( cd "$P/runtime/python" && find . -name "*.pdb" -delete && rm -rf include libs Lib/test Lib/idlelib Lib/tkinter/test Lib/turtledemo Lib/ensurepip Lib/lib2to3 tcl/tix* tcl/dde* tcl/reg* )  # mantém o tkinter: é a tela de abertura

echo "-> bibliotecas (versões Windows)"
SP="$P/runtime/python/Lib/site-packages"
rm -rf "$SP"; mkdir -p "$SP"   # tira o pip que vem no Python portátil (o cliente não precisa)
{ cat requirements.txt; printf 'pystray>=0.19\npillow>=10\nmsvc-runtime>=14.40\n'; } > "$B/req-win.txt"
uv pip install --python-platform x86_64-pc-windows-msvc --python-version 3.12 --target "$SP" -r "$B/req-win.txt"
cp "$SP"/msvcp140*.dll "$SP"/concrt140.dll "$SP"/vcomp140.dll "$SP"/vccorlib140.dll "$SP"/vcruntime140_threads.dll "$P/runtime/python/"
find "$SP" -name __pycache__ -prune -exec rm -rf {} +

echo "-> ffmpeg"
[ -f "$B/dl/ff.zip" ] || curl -fL -o "$B/dl/ff.zip" "$FF_URL"
rm -rf "$B/dl/ffx"; unzip -q "$B/dl/ff.zip" -d "$B/dl/ffx"
FB=$(dirname "$(find "$B/dl/ffx" -name ffmpeg.exe)")
cp "$FB"/ffmpeg.exe "$FB"/ffprobe.exe "$FB"/*.dll "$P/ffmpeg/bin/"

echo "-> app"
cp -r app.py core static "$P/app/"
find "$P/app" -name __pycache__ -prune -exec rm -rf {} +

echo "-> conferindo DLLs"
python3 instalador/checar_dlls.py "$P" | tail -1 | grep -q "OK" || { python3 instalador/checar_dlls.py "$P"; exit 1; }

echo "-> gerando instalador (leva ~7 min)"
mkdir -p "$B/nsis" "$B/saida"
cp instalador/CortesPro.nsi instalador/lateral.bmp instalador/cabecalho.bmp instalador/icone-app.ico "$B/nsis/"
( cd "$B/nsis" && makensis -V2 -DVERSION="$VERSAO" CortesPro.nsi )
mv "$B/saida/CortesPro-Setup-$VERSAO.exe" "$RAIZ/instalador/saida/"
echo "PRONTO: instalador/saida/CortesPro-Setup-$VERSAO.exe"

"""Confere se toda DLL importada por cada .exe/.dll/.pyd do pacote existe no pacote ou no Windows."""
import os, sys, pefile
from pathlib import Path
root = Path(sys.argv[1])
SYS = {x.lower() for x in """kernel32.dll user32.dll gdi32.dll advapi32.dll shell32.dll ole32.dll oleaut32.dll ws2_32.dll
ucrtbase.dll ntdll.dll comdlg32.dll comctl32.dll shlwapi.dll crypt32.dll bcrypt.dll secur32.dll winmm.dll version.dll
iphlpapi.dll setupapi.dll dbghelp.dll psapi.dll userenv.dll rpcrt4.dll imm32.dll mfplat.dll mf.dll mfreadwrite.dll
mfuuid.dll strmiids.dll d3d11.dll dxgi.dll d3d9.dll dxva2.dll evr.dll avicap32.dll msvfw32.dll ncrypt.dll
cfgmgr32.dll powrprof.dll winhttp.dll wininet.dll dwmapi.dll uxtheme.dll mswsock.dll dnsapi.dll normaliz.dll
netapi32.dll wldap32.dll ntdll.dll opengl32.dll glu32.dll d3d12.dll dxcore.dll directml.dll mfcore.dll
propsys.dll shcore.dll winspool.drv wtsapi32.dll api-ms-win-core-path-l1-1-0.dll cabinet.dll msi.dll
bcryptprimitives.dll combase.dll d3dcompiler_47.dll imagehlp.dll msimg32.dll msvcrt.dll pdh.dll usp10.dll wintrust.dll wsock32.dll d2d1.dll dwrite.dll windowscodecs.dll ksuser.dll avrt.dll mmdevapi.dll ole32.dll vfw32.dll""".split()}
# DLLs carregadas só com GPU NVIDIA instalada (opcional; app cai pra CPU sem elas)
OPTIONAL = ("cublas", "cudart", "cudnn", "nvcuda", "nvencodeapi", "nvcuvid", "cufft", "curand", "nvrtc", "nvjitlink", "cuda")
have = {}
for p in root.rglob("*"):
    if p.suffix.lower() in (".dll", ".pyd", ".exe"):
        have.setdefault(p.name.lower(), []).append(p)
missing = {}
checked = 0
for name, paths in have.items():
    for p in paths:
        try:
            pe = pefile.PE(str(p), fast_load=True)
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        except Exception:
            continue
        checked += 1
        if pe.FILE_HEADER.Machine != 0x8664:
            missing.setdefault("(NÃO É 64 bits)", []).append(str(p.relative_to(root)))
        for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
            d = e.dll.decode().lower()
            if d in SYS or d.startswith(("api-ms-win-", "ext-ms-")) or d in have:
                continue
            if any(o in d for o in OPTIONAL):
                continue
            missing.setdefault(d, []).append(str(p.relative_to(root)))
print(f"{checked} binários verificados")
for d, who in sorted(missing.items()):
    print(f"FALTANDO {d}  <- {who[:3]}{' ...' if len(who)>3 else ''}")
print("OK: nenhuma DLL faltando" if not missing else f"{len(missing)} problema(s)")

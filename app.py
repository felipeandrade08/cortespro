"""CortesPro — servidor local. Rode `python app.py` e abra http://127.0.0.1:8765"""
from __future__ import annotations

import sys

if sys.platform == "win32":
    # Roda via pythonw (sem janela). Sem isto, cada ffmpeg abriria uma janela preta piscando.
    import subprocess as _sp

    class _NoWindowPopen(_sp.Popen):
        def __init__(self, *a, **k):
            k["creationflags"] = k.get("creationflags", 0) | 0x08000000  # CREATE_NO_WINDOW
            super().__init__(*a, **k)

    _sp.Popen = _NoWindowPopen

import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core import __version__, chat, config, janela, remoto, curation, downloader, highlights, jobs, monitor, render, subtitles, transcribe, update

config.ensure_ffmpeg_on_path()

@asynccontextmanager
async def _lifespan(_app):
    monitor.start()
    update.check_in_background()
    if remoto.settings()["enabled"]:
        remoto.start(_app)
    yield
    monitor.shutdown()


app = FastAPI(title="CortesPro", lifespan=_lifespan)
LOOPBACK = {"127.0.0.1", "::1"}
MAIN_PORT = int(os.environ.get("CORTESPRO_PORT", 8765))


def _is_local(request) -> bool:
    return bool(request.client) and request.client.host in LOOPBACK


def _only_pc(request) -> None:
    if not _is_local(request):
        raise HTTPException(403, "Essa ação só pode ser feita no PC.")


@app.middleware("http")
async def _seguranca(request, call_next):
    """- No PC (127.0.0.1): só aceita o endereço do próprio app (bloqueia "DNS rebinding").
    - Pela rede (celular): exige o código do QR code; o celular guarda um cookie.
    - Pedidos que mudam algo só valem vindos da própria tela do app (bloqueia sites maliciosos)."""
    from fastapi.responses import HTMLResponse, RedirectResponse
    host = (request.headers.get("host") or "").lower()
    local = _is_local(request)
    if local and host.split(":")[0] not in ("127.0.0.1", "localhost") and not host.endswith(f":{remoto.PORT}"):
        return HTMLResponse("Endereço não permitido.", status_code=403)
    if not local:
        t = request.query_params.get("t")
        if remoto.token_ok(t):  # chegou pelo QR code: guarda o cookie e limpa o endereço
            resp = RedirectResponse(request.url.path or "/", status_code=303)
            resp.set_cookie("cp_t", t, max_age=400 * 24 * 3600, httponly=True, samesite="strict")
            return resp
        if not remoto.token_ok(request.cookies.get("cp_t")):
            return HTMLResponse(
                "<meta name=viewport content='width=device-width,initial-scale=1'>"
                "<body style='font-family:system-ui;background:#0E1A1B;color:#E9F2EF;padding:32px;text-align:center'>"
                "<h2>CortesPro</h2><p>Pra usar pelo celular, abra o CortesPro no PC, clique em "
                "<b>Usar no celular</b> e escaneie o QR code.</p></body>", status_code=401)
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
        if origin.split("://", 1)[-1].lower() != host:
            return HTMLResponse("Origem não permitida.", status_code=403)
    return await call_next(request)
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".flv", ".ts", ".m4v"}


def _check_inside(p: Path) -> Path:
    """Só deixa a interface servir/abrir arquivos dentro da pasta do CortesPro."""
    p = p.resolve()
    base = config.base_dir().resolve()
    if base not in p.parents and p != base:
        raise HTTPException(403, "Arquivo fora da pasta do CortesPro")
    return p


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/api/status")
def status(request: Request):
    base = config.base_dir()
    du = shutil.disk_usage(base)
    return {"version": __version__, "remote_client": not _is_local(request), "base_dir": str(base), "free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1),
            "encoder": config.video_encoder(), "whisper_model": config.load()["whisper_model"]}


class SettingsIn(BaseModel):
    base_dir: str | None = None
    whisper_model: str | None = None


@app.post("/api/settings")
def settings(request: Request, s: SettingsIn):
    _only_pc(request)
    cfg = config.load()
    if s.base_dir:
        Path(s.base_dir).mkdir(parents=True, exist_ok=True)
        cfg["base_dir"] = s.base_dir
    if s.whisper_model:
        cfg["whisper_model"] = s.whisper_model
    config.save(cfg)
    return status()


# ---------- arquivos ----------
def _list(folder: Path, exts: set[str], deep: bool = False):
    it = folder.rglob("*") if deep else folder.iterdir()
    items = [f for f in it if f.is_file() and f.suffix.lower() in exts]
    items.sort(key=lambda f: -f.stat().st_mtime)
    return [{"name": f.name, "path": str(f), "size_mb": round(f.stat().st_size / 1e6, 1),
             "chat": chat.sidecar(f).exists()} for f in items]


@app.get("/api/files")
def files():
    return {"downloads": _list(config.downloads_dir(), VIDEO_EXT | {".mp3"}),
            "cuts": _list(config.cuts_dir(), VIDEO_EXT, deep=True)[:200]}


@app.get("/media")
def media(path: str, download: bool = False):
    p = _check_inside(Path(path))
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, filename=p.name if download else None)


@app.post("/api/upload")
async def upload(file: UploadFile = File(...), chat_for: str | None = None):
    """Envia um vídeo, ou um chat (.jsonl/.json/.csv/.txt) pra um vídeo já existente (chat_for=caminho)."""
    if chat_for:
        video = _check_inside(Path(chat_for))
        raw = (await file.read()).decode("utf-8", "replace")
        n = chat.save(video, chat.parse_any(raw))
        return {"path": str(video), "chat_msgs": n}
    dst = config.downloads_dir() / Path(file.filename).name
    with dst.open("wb") as f:
        while chunk := await file.read(8 * 1024 * 1024):
            f.write(chunk)
    return {"path": str(dst)}


def _open_folder(which: str = "cuts") -> None:
    p = {"cuts": config.cuts_dir(), "downloads": config.downloads_dir(),
         "exports": config.base_dir() / "Exportados"}.get(which, config.cuts_dir())
    p.mkdir(exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(p)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p])


@app.post("/api/open-folder")
def open_folder(request: Request, which: str = "cuts"):
    _only_pc(request)
    _open_folder(which)
    return {"ok": True}


# ---------- tarefas ----------
class DownloadIn(BaseModel):
    url: str
    mode: str = "video"
    max_height: int | None = None
    with_chat: bool = True


@app.post("/api/download")
def api_download(d: DownloadIn):
    jid = jobs.submit("download", d.url, lambda progress: str(
        downloader.download(d.url, d.mode, d.max_height, progress, d.with_chat)))
    return {"job": jid}


class AnalyzeIn(BaseModel):
    path: str
    count: int = 5
    clip_len: float = 30
    use_chat: bool = True
    mode: str = "hibrido"        # rapido | hibrido | completo
    priorities: str = ""         # "o que procurar"
    use_llm: bool = True


@app.get("/api/ai")
def api_ai():
    """Situação da IA local: Ollama aberto? Com quais modelos? Qual está em uso?"""
    st = curation.ollama_status()
    return {"running": st["running"], "ollama": bool(st["models"]), "models": st["models"],
            "model": curation.pick_model(st["models"]), "recommended": curation.RECOMMENDED}


@app.post("/api/ai/model")
def api_ai_model(data: dict):
    """Escolhe qual modelo do Ollama usar."""
    cfg = config.load()
    cfg["llm_model"] = data.get("model") or None
    config.save(cfg)
    return api_ai()


@app.post("/api/ai/pull")
def api_ai_pull(data: dict):
    model = data.get("model", "")
    if model not in {m["id"] for m in curation.RECOMMENDED} and not data.get("custom"):
        raise HTTPException(400, "Modelo desconhecido")
    if not curation.ollama_status()["running"]:
        raise HTTPException(400, "Abra o Ollama primeiro (ele precisa estar rodando).")
    return {"job": jobs.submit("download", f"IA: {model}", lambda progress: curation.pull_model(model, progress))}


@app.post("/api/analyze")
def api_analyze(a: AnalyzeIn):
    src = _check_inside(Path(a.path))
    jid = jobs.submit("analyze", src.name, lambda progress: curation.find_moments(
        src, a.count, a.clip_len, a.mode, a.priorities, a.use_chat, a.use_llm, progress))
    return {"job": jid}


class RenderIn(BaseModel):
    path: str
    clips: list[dict]  # [{start, end, title?}]
    layout: str = "dividida"
    cam_pos: str = "cima"
    cam_corner: str = "auto"
    quality: str = "alta"
    captions: bool = True
    handle: str = ""
    style: dict | None = None   # None = estilo salvo nas configurações
    use_logo: bool = True


brand_settings = render.saved_brand


@app.post("/api/render")
def api_render(r: RenderIn):
    src = _check_inside(Path(r.path))
    style, logo = brand_settings()
    style = subtitles.style_from(r.style) if r.style else style
    ids = []
    for c in r.clips:
        def work(progress, c=c):
            return str(render.render_clip(
                src, float(c["start"]), float(c["end"]), layout=r.layout, cam_pos=r.cam_pos,
                cam_corner=r.cam_corner, quality=r.quality, captions=r.captions,
                title=c.get("title", ""), handle=r.handle, style=style,
                logo=logo if r.use_logo else None, progress=progress))
        ids.append(jobs.submit("render", f"{src.name} @ {float(c['start']):.0f}s", work))
    return {"jobs": ids}


# ---------- legenda e marca ----------
@app.get("/api/brand")
def brand_get():
    style, logo = brand_settings()
    return {"style": style, "logo": logo, "fonts": subtitles.fonts(), "defaults": subtitles.DEFAULT_STYLE}


@app.post("/api/brand")
def brand_set(data: dict):
    cfg = config.load()
    if "style" in data:
        cfg["caption_style"] = subtitles.style_from(data["style"])
    if "logo" in data:
        lg = data["logo"]
        if lg is None:
            cfg["logo"] = None
        elif cfg.get("logo"):
            cfg["logo"].update({k: lg[k] for k in ("pos", "size", "opacity") if k in lg})
    config.save(cfg)
    return brand_get()


@app.post("/api/brand/logo")
async def brand_logo(file: UploadFile = File(...)):
    data = await file.read()
    if not data[:8].startswith(b"\x89PNG") and not data[:3] == b"\xff\xd8\xff":
        raise HTTPException(400, "Envie uma imagem PNG (de preferência com fundo transparente) ou JPG.")
    d = config.user_data_dir() / "marca"
    d.mkdir(exist_ok=True)
    dst = d / ("logo.png" if data[:4] == b"\x89PNG" else "logo.jpg")
    for old in d.glob("logo.*"):
        old.unlink()
    dst.write_bytes(data)
    cfg = config.load()
    cfg["logo"] = {**(cfg.get("logo") or {"pos": "cima-dir", "size": 0.16, "opacity": 0.9}), "path": str(dst)}
    config.save(cfg)
    return brand_get()


@app.post("/api/brand/preview")
def brand_preview(data: dict):
    from fastapi.responses import Response
    src = data.get("src")
    if src:
        src = str(_check_inside(Path(src)))
    _, logo = brand_settings()
    png = render.preview_png(data.get("style"), src, data.get("at"), data.get("layout", "desfocado"),
                             data.get("title", ""), data.get("handle", ""),
                             logo if data.get("use_logo", True) else None)
    return Response(png, media_type="image/png")


# ---------- revisão e galeria ----------
def _clip_path(p: str) -> Path:
    c = _check_inside(Path(p))
    if not c.exists():
        raise HTTPException(404, "Corte não encontrado")
    return c


@app.get("/api/clip")
def clip_get(path: str):
    """Dados pra tela de revisão: receita do corte + legenda atual (agrupada em frases)."""
    c = _clip_path(path)
    rec = render.recipe(c)
    if not rec:
        raise HTTPException(400, "Este corte foi feito numa versão antiga e não pode ser revisado.")
    src = Path(rec["src"])
    info = config.probe(src) if src.exists() else {"duration": rec["end"]}
    words = []
    if src.exists() and rec.get("captions"):
        try:
            words = transcribe.words_for(src, rec["start"], rec["end"])
        except Exception:
            words = []
    st = subtitles.style_from(rec.get("style"))
    groups = [{"s": g[0]["s"], "e": g[-1]["e"], "text": " ".join(w["w"] for w in g)}
              for g in subtitles.group_words(words, st["words"])]
    return {"recipe": rec, "src_exists": src.exists(), "src_duration": info["duration"], "groups": groups}


class RerenderIn(BaseModel):
    path: str
    start: float
    end: float
    title: str | None = None
    groups: list[dict] | None = None  # [{s, e, text}] relativos ao corte ORIGINAL
    style: dict | None = None


@app.post("/api/clip/rerender")
def clip_rerender(r: RerenderIn):
    c = _clip_path(r.path)
    rec = render.recipe(c)
    if not rec:
        raise HTTPException(400, "Corte sem receita")
    src = _check_inside(Path(rec["src"]))
    old_start = rec["start"]
    if r.groups is not None:
        # texto editado: redistribui as palavras dentro do tempo de cada frase e grava no cache
        ws = []
        for g in r.groups:
            toks = g["text"].split()
            if not toks:
                continue
            gs, ge = float(g["s"]), max(float(g["e"]), float(g["s"]) + 0.2)
            step = (ge - gs) / len(toks)
            ws += [{"w": t, "s": gs + i * step, "e": gs + (i + 1) * step} for i, t in enumerate(toks)]
        transcribe.edit_words(src, old_start, rec["end"], ws)
    # a legenda sai do cache da transcrição, que já tem o texto editado; vale também se o tempo mudou
    new_start, new_end = max(0.0, r.start), r.end
    style = subtitles.style_from(r.style) if r.style else rec.get("style")
    title = rec.get("title", "") if r.title is None else r.title

    def work(progress):
        return str(render.render_clip(
            src, new_start, new_end, layout=rec["layout"], cam_pos=rec["cam_pos"], cam_corner=rec["cam_corner"],
            quality=rec["quality"], captions=rec["captions"], title=title, handle=rec.get("handle", ""),
            style=style, logo=rec.get("logo"), normalize=rec.get("normalize", True), replace=c, progress=progress))
    return {"job": jobs.submit("render", f"Regerando {c.name}", work)}


class PathsIn(BaseModel):
    paths: list[str]


@app.post("/api/clips/delete")
def clips_delete(p: PathsIn):
    n = 0
    for x in p.paths:
        c = _check_inside(Path(x))
        if c.suffix.lower() == ".mp4" and c.exists():
            c.unlink()
            c.with_suffix(".json").unlink(missing_ok=True)
            n += 1
    return {"deleted": n}


@app.post("/api/clips/export")
def clips_export(p: PathsIn):
    """Copia os cortes escolhidos pra pasta Exportados (pra subir nas redes / mandar pra alguém)."""
    dst = config.base_dir() / "Exportados"
    dst.mkdir(exist_ok=True)
    n = 0
    for x in p.paths:
        c = _check_inside(Path(x))
        if c.exists():
            shutil.copy2(c, dst / c.name)
            n += 1
    return {"exported": n, "folder": str(dst)}


# ---------- monitor de lives ----------
@app.get("/api/monitor")
def mon_get():
    return monitor.snapshot()


class MonToggle(BaseModel):
    enabled: bool
    interval: int | None = None


@app.post("/api/monitor/toggle")
def mon_toggle(t: MonToggle):
    monitor.set_enabled(t.enabled, t.interval)
    return monitor.snapshot()


@app.post("/api/monitor/creator")
def mon_save(data: dict):
    try:
        monitor.add_or_update(data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return monitor.snapshot()


@app.delete("/api/monitor/creator/{cid}")
def mon_delete(cid: str):
    monitor.remove(cid)
    return monitor.snapshot()


@app.post("/api/monitor/check")
def mon_check():
    monitor.check_now()
    return {"ok": True}


@app.post("/api/monitor/stop/{cid}")
def mon_stop(cid: str):
    monitor.stop_recording(cid)
    return {"ok": True}


@app.get("/api/update")
def update_status():
    return update.status()


@app.post("/api/update/check")
def update_check():
    return update.check()


@app.post("/api/update/install")
def update_install(request: Request):
    _only_pc(request)
    def work(progress):
        path = update.download_and_install(progress)
        if sys.platform == "win32":
            threading.Thread(target=_quit, daemon=True).start()  # o instalador substitui os arquivos
        return path
    return {"job": jobs.submit("download", "Atualização do CortesPro", work)}


@app.get("/api/prefs")
def prefs_get():
    return {"open_in": janela.mode(), "app_window_available": janela.find_browser() is not None}


@app.post("/api/prefs")
def prefs_set(request: Request, data: dict):
    _only_pc(request)
    cfg = config.load()
    if data.get("open_in") in janela.MODES:
        cfg["open_in"] = data["open_in"]
    config.save(cfg)
    return prefs_get()


# ---------- usar no celular ----------
@app.get("/api/remote")
def remote_get(request: Request):
    if not _is_local(request):
        raise HTTPException(403, "Só dá pra configurar pelo PC.")
    st = remoto.settings()
    u = remoto.url()
    return {"enabled": st["enabled"], "running": remoto.running(), "url": u,
            "qr": remoto.qr_svg(u) if (u and st["enabled"]) else None, "ip": remoto.lan_ip()}


@app.post("/api/remote")
def remote_set(request: Request, data: dict):
    if not _is_local(request):
        raise HTTPException(403, "Só dá pra configurar pelo PC.")
    if data.get("new_token"):
        remoto.new_token()
    if "enabled" in data:
        remoto.set_enabled(app, bool(data["enabled"]))
    return remote_get(request)


@app.get("/sw.js")
def service_worker():
    """Service worker na raiz (precisa estar em "/" pra cuidar do app todo)."""
    return FileResponse(STATIC / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.post("/api/quit")
def api_quit(request: Request):
    _only_pc(request)
    """Botão "Fechar CortesPro": encerra gravações com segurança e sai."""
    threading.Thread(target=_quit, daemon=True).start()
    return {"ok": True}


def _quit():
    import time as _t
    _t.sleep(0.5)
    try:
        monitor.shutdown()
    finally:
        _pid_file().unlink(missing_ok=True)
        os._exit(0)


def _pid_file() -> Path:
    return config.user_data_dir() / "app.pid"


@app.get("/api/jobs")
def api_jobs():
    return jobs.listing()


@app.get("/api/jobs/{jid}")
def api_job(jid: str):
    if jid not in jobs.JOBS:
        raise HTTPException(404)
    return jobs.public(jobs.JOBS[jid])


def _already_running(port: int) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def _redirect_logs() -> None:
    """Com pythonw não existe console: manda tudo pra um arquivo de log."""
    if sys.stdout is None or sys.stderr is None or os.environ.get("CORTESPRO_LOG"):
        logs = config.user_data_dir() / "logs"
        logs.mkdir(exist_ok=True)
        f = open(logs / "cortespro.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f


def _tray(port: int, server) -> bool:
    """Ícone perto do relógio com Abrir / Pasta de cortes / Sair. Retorna False se não der pra usar."""
    if sys.platform != "win32" and not os.environ.get("CORTESPRO_TRAY"):
        return False
    try:
        import pystray
        from PIL import Image
    except Exception:
        return False
    icon_png = STATIC / "brand" / "icone-64.png"
    img = Image.open(icon_png) if icon_png.exists() else Image.new("RGB", (64, 64), "#F2E34B")
    url = f"http://127.0.0.1:{port}"

    def sair(icon, _):
        icon.visible = False
        icon.stop()
        _quit()

    menu = pystray.Menu(
        pystray.MenuItem("Abrir CortesPro", lambda i, _: janela.open_ui(url), default=True),
        pystray.MenuItem("Pasta de cortes", lambda i, _: _open_folder("cuts")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Fechar CortesPro", sair),
    )
    pystray.Icon("CortesPro", img, "CortesPro", menu).run()  # bloqueia a thread principal
    return True


if __name__ == "__main__":
    import uvicorn

    _redirect_logs()
    port = int(os.environ.get("CORTESPRO_PORT", 8765))
    if _already_running(port):  # clicou no atalho com o app já aberto: só abre a tela
        janela.open_ui(f"http://127.0.0.1:{port}")
        sys.exit(0)
    _pid_file().write_text(str(os.getpid()))
    print(f"CortesPro iniciado (pid {os.getpid()})", flush=True)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                           log_config=None))
    # --segundo-plano: aberto junto com o Windows -> fica só no ícone do relógio, sem abrir o navegador
    if not os.environ.get("CORTESPRO_NO_BROWSER") and "--segundo-plano" not in sys.argv:
        threading.Timer(1.5, lambda: janela.open_ui(f"http://127.0.0.1:{port}")).start()
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        if not _tray(port, server):
            t.join()
    except KeyboardInterrupt:
        pass
    finally:
        _pid_file().unlink(missing_ok=True)

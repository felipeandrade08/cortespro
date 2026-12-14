"""CortesPro — servidor local. Rode `python app.py` e abra http://127.0.0.1:8765"""
from __future__ import annotations

import sys

if sys.platform == "win32":
    # Roda via pythonw (sem janela). Sem isto, cada ffmpeg abriria uma janela preta piscando.
    import subprocess as _sp

    class _NoWindowPopen(_sp.Popen):
        def __init__(self, *a, **k):
            k["creationflags"] = k.get("creationflags", 0) | 0x08000000  # CREATE_NO_WINDOW
            # Saída de texto sempre em UTF-8: no Windows o padrão é cp1252, e um nome de arquivo com acento
            # (ex.: "INCRÍVEL") quebrava a leitura e devolvia None em vez do texto.
            if (k.get("text") or k.get("universal_newlines")) and not k.get("encoding"):
                k["encoding"] = "utf-8"
                k.setdefault("errors", "replace")
            super().__init__(*a, **k)

    _sp.Popen = _NoWindowPopen


def _abertura_rapida() -> bool:
    """Mostra a tela de abertura NA HORA do clique (processo separado e leve), enquanto o resto carrega.
    Ela some sozinha quando a janela do app aparece, que já entra com a animação de abertura."""
    import os as _os
    if _os.environ.get("CORTESPRO_NO_BROWSER") or "--segundo-plano" in sys.argv:
        return False
    try:
        import socket
        import subprocess as _s
        from pathlib import Path as _P
        port = int(_os.environ.get("CORTESPRO_PORT", 8765))
        with socket.socket() as so:
            so.settimeout(0.3)
            if so.connect_ex(("127.0.0.1", port)) == 0:
                return False  # já está aberto: o fluxo normal só mostra a janela
        _s.Popen([sys.executable, str(_P(__file__).resolve().parent / "core" / "abertura.py"), str(port)],
                 stdin=_s.DEVNULL, stdout=_s.DEVNULL, stderr=_s.DEVNULL, close_fds=True)
        return True
    except Exception:
        return False


_SPLASH = _abertura_rapida() if __name__ == "__main__" else False

import json
import re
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

from core import __version__, apoio, automatico, musica, diagnostico, hardware, projeto, chat, config, janela, marca, notify, painel, remoto, social, youtube, curation, downloader, highlights, jobs, monitor, render, subtitles, transcribe, update

config.ensure_ffmpeg_on_path()

def _auto_hw():
    try:
        hardware.auto_first_run()
    except Exception as e:
        print(f"[hardware] não deu pra detectar o PC: {e}", flush=True)


@asynccontextmanager
async def _lifespan(_app):
    monitor.start()
    update.check_in_background()
    threading.Thread(target=_auto_hw, daemon=True).start()
    if remoto.settings()["enabled"]:
        remoto.start(_app)
    yield
    monitor.shutdown()


app = FastAPI(title="CortesPro", lifespan=_lifespan)


@app.exception_handler(Exception)
async def _erro_inesperado(request, exc):
    """Qualquer erro não previsto vira mensagem clara (e fica guardado pro relatório)."""
    from fastapi.responses import JSONResponse
    import traceback as _tb
    info = diagnostico.record(f"{request.method} {request.url.path}", exc)
    _tb.print_exception(type(exc), exc, exc.__traceback__)
    return JSONResponse({"detail": info["message"], "hint": info["hint"]}, status_code=500)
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
            resp = RedirectResponse(request.url.path or "/m/", status_code=303)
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


@app.get("/m", include_in_schema=False)
def mobile_redirect():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/m/")


@app.get("/m/", response_class=HTMLResponse)
def mobile():
    """CortesPro Mobile: app separado, feito pro celular."""
    return (STATIC / "m" / "index.html").read_text(encoding="utf-8")


@app.get("/api/status")
def status(request: Request):
    base = config.base_dir()
    du = shutil.disk_usage(base)
    return {"version": __version__, "remote_client": not _is_local(request), "base_dir": str(base), "free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1),
            "encoder": config.video_encoder(), "whisper_model": config.load()["whisper_model"],
            "quality_default": config.load().get("quality_default")}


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
    p = {"cuts": config.cuts_dir(), "downloads": config.downloads_dir(), "logs": diagnostico.log_file().parent,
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
    style: dict | None = None   # None = estilo do modelo de marca
    use_logo: bool = True
    preset: str | None = None   # modelo de marca (None = o ativo)
    hook: bool = False          # gancho: melhor momento nos 3 primeiros segundos
    cut_silence: bool = False   # tirar pausas longas
    zoom: bool = False          # zoom de impacto no pico
    emojis: bool = False        # emojis automáticos
    creator: str = ""           # criador da live (crédito nas legendas das redes)
    notify: bool = True         # avisar no celular (ntfy / Discord / Telegram, se ligados)


brand_settings = render.saved_brand


@app.post("/api/render")
def api_render(r: RenderIn):
    src = _check_inside(Path(r.path))
    b = marca.get(r.preset)
    style = subtitles.style_from(r.style) if r.style else b["style"]
    opts = {"layout": r.layout, "cam_pos": r.cam_pos, "cam_corner": r.cam_corner, "quality": r.quality,
            "captions": r.captions, "handle": r.handle or b["handle"], "style": style,
            "logo": b["logo"] if r.use_logo else None, "hook": r.hook, "cut_silence": r.cut_silence,
            "zoom": r.zoom, "emojis": r.emojis, "creator": r.creator}
    ids = []
    for c in r.clips:
        def work(progress, c=c):
            out = render.render_clip(src, float(c["start"]), float(c["end"]), title=c.get("title", ""),
                                     peak=c.get("peak"), quote=c.get("quote", ""), progress=progress, **opts)
            if r.notify:
                notify.clip_ready(out)
            return str(out)
        ids.append(jobs.submit("render", f"{src.name} @ {float(c['start']):.0f}s", work))
    return {"jobs": ids}


# ---------- legenda e marca ----------
@app.get("/api/brand")
def brand_get(preset: str | None = None):
    b = marca.get(preset)
    return {**marca.listing(), "name": b["name"], "style": b["style"], "logo": b["logo"], "handle": b["handle"],
            "fonts": subtitles.fonts(), "defaults": subtitles.DEFAULT_STYLE,
            "hashtags_fixas": config.load().get("hashtags_fixas", "")}


@app.post("/api/brand")
def brand_set(data: dict):
    name = data.get("preset") or marca.get()["name"]
    marca.update(name, style=data.get("style"),
                 logo_opts=(None if ("logo" in data and data["logo"] is None) else data.get("logo", False)),
                 handle=data.get("handle"))
    if "hashtags_fixas" in data:
        cfg = config.load()
        cfg["hashtags_fixas"] = str(data["hashtags_fixas"])[:300]
        config.save(cfg)
    return brand_get(name)


@app.post("/api/brand/preset")
def brand_preset(data: dict):
    """Modelos de marca: criar (copiando o atual), apagar, ativar."""
    try:
        act, name = data.get("action"), (data.get("name") or "").strip()
        if act == "create":
            marca.create(name, data.get("copy_from"))
        elif act == "delete":
            marca.delete(name)
        elif act == "activate":
            marca.activate(name)
        else:
            raise ValueError("Ação desconhecida")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return brand_get()


@app.post("/api/brand/logo")
async def brand_logo(file: UploadFile = File(...), preset: str | None = None):
    data = await file.read()
    if not data[:8].startswith(b"\x89PNG") and not data[:3] == b"\xff\xd8\xff":
        raise HTTPException(400, "Envie uma imagem PNG (de preferência com fundo transparente) ou JPG.")
    name = preset or marca.get()["name"]
    marca.set_logo(name, data)
    return brand_get(name)


@app.post("/api/brand/preview")
def brand_preview(data: dict):
    from fastapi.responses import Response
    src = data.get("src")
    if src:
        src = str(_check_inside(Path(src)))
    _, logo = brand_settings(data.get("preset"))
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


# ---------- Telegram ----------
@app.get("/api/telegram")
def tg_get():
    st = notify.status()
    if st["configured"] and not st["connected"]:
        try:
            notify.find_chat()
            st = notify.status()
        except Exception:
            pass
    return st


@app.post("/api/telegram")
def tg_set(data: dict):
    try:
        if data.get("token"):
            return notify.connect(data["token"])
        if data.get("test"):
            notify.send_text("👋 Teste do CortesPro: está tudo certo por aqui!")
            return notify.status()
        if data.get("disconnect"):
            cfg = config.load()
            cfg.pop("telegram", None)
            config.save(cfg)
            return notify.status()
        return notify.configure(**data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Telegram: {str(e)[:120]}")


@app.post("/api/telegram/send")
@app.post("/api/avisos/send")
def tg_send(data: dict):
    """Manda um corte específico pros avisos ligados (botão na galeria / no celular)."""
    c = _clip_path(data.get("path", ""))
    if not notify.any_connected():
        raise HTTPException(400, "Ligue um aviso primeiro (ntfy, Discord ou Telegram).")
    return {"job": jobs.submit("download", f"Aviso: {c.name}", lambda progress: notify.clip_ready(c))}


# ---------- editor de vídeo (projetos) ----------
@app.get("/editor", response_class=HTMLResponse, include_in_schema=False)
def editor_page():
    return (STATIC / "editor.html").read_text(encoding="utf-8")


def _proj(pid: str) -> dict:
    try:
        return projeto.load(pid)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/api/projetos")
def projetos_list():
    return {"projects": projeto.listing(), "collections": projeto.collections()}


@app.post("/api/projetos")
def projetos_new(data: dict):
    return projeto.create(str(data.get("name") or ""), str(data.get("format") or "9:16"))


@app.post("/api/projetos/colecoes")
def projetos_colecoes(data: dict):
    return {"collections": projeto.set_collections([str(x) for x in data.get("names") or []])}


@app.post("/api/projetos/do_corte")
def projetos_from_clip(data: dict):
    c = _clip_path(data.get("path", ""))
    return {"job": jobs.submit("render", f"Abrindo no editor: {c.name}", lambda progress: projeto.from_clip(c, progress)["id"])}


@app.get("/api/editor/info")
def editor_info():
    return {"formats": list(projeto.FORMATS), "effects": [{"id": k, "name": v[0], "css": v[2]} for k, v in projeto.EFFECTS.items()],
            "titles": projeto.TITLE_PRESETS, "fonts": subtitles.fonts(), "caption_default": subtitles.style_from(None),
            "downloads": [{"path": str(c), "name": c.name} for c in sorted(
                [f for f in config.downloads_dir().glob("*") if f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov", ".mp3", ".m4a", ".wav")],
                key=lambda x: -x.stat().st_mtime)][:60] if config.downloads_dir().exists() else [],
            "clips": [{"path": str(c), "name": c.name} for c in sorted(config.cuts_dir().glob("*.mp4"),
                                                                        key=lambda x: -x.stat().st_mtime)
                      if ".renderizando" not in c.name][:60] if config.cuts_dir().exists() else []}


@app.get("/api/projetos/{pid}")
def projetos_get(pid: str):
    return _proj(pid)


@app.put("/api/projetos/{pid}")
def projetos_save(pid: str, data: dict):
    """Salva o que o editor mandou. A lista de arquivos (mídia) fica com a do servidor: o editor só mexe no texto
    da legenda e no nome, nunca no caminho dos arquivos."""
    cur = _proj(pid)
    by_id = {m["id"]: m for m in cur["media"]}
    for m in data.get("media") or []:
        if m.get("id") in by_id:
            if isinstance(m.get("words"), list):
                by_id[m["id"]]["words"] = [{"w": str(w["w"])[:60], "s": float(w["s"]), "e": float(w["e"])}
                                           for w in m["words"] if str(w.get("w", "")).strip()]
            if m.get("dur") and by_id[m["id"]]["kind"] == "image":
                by_id[m["id"]]["dur"] = min(3600.0, float(m["dur"]))
    tracks = data.get("tracks") or {}
    for k in ("main", "overlay", "titles", "audio"):
        items = tracks.get(k)
        if isinstance(items, list):
            if k != "titles" and any(c.get("media") not in by_id for c in items):
                raise HTTPException(400, "Clipe aponta pra um arquivo que não está no projeto.")
            cur["tracks"][k] = items
    if isinstance(data.get("captions"), dict):
        cur["captions"] = {"enabled": bool(data["captions"].get("enabled", True)),
                           "style": subtitles.style_from(data["captions"].get("style"))}
    if data.get("format") in projeto.FORMATS:
        cur["format"] = data["format"]
    if str(data.get("name") or "").strip():
        cur["name"] = str(data["name"]).strip()[:80]
    p = projeto.save(cur)
    return {"ok": True, "updated": p["updated"], "duration": p["duration"]}


@app.post("/api/projetos/{pid}/meta")
def projetos_meta(pid: str, data: dict):
    _proj(pid)
    return projeto.set_meta(pid, **{k: v for k, v in data.items() if k in ("name", "collection", "fav")})


@app.post("/api/projetos/{pid}/duplicar")
def projetos_dup(pid: str):
    _proj(pid)
    return projeto.duplicate(pid)


@app.delete("/api/projetos/{pid}")
def projetos_del(pid: str):
    _proj(pid)
    projeto.delete(pid)
    return {"ok": True}


@app.post("/api/projetos/{pid}/midia")
def projetos_add_media(pid: str, data: dict):
    """Adiciona ao projeto um arquivo que já está na pasta do CortesPro (cortes, downloads…)."""
    p = _proj(pid)
    f = _check_inside(Path(data.get("path", "")))
    if not f.exists():
        raise HTTPException(404, "Arquivo não encontrado")
    words = None
    rec = render.recipe(f) if f.suffix.lower() == ".mp4" else None
    try:
        m = projeto.add_media(p, f, words=words)
    except Exception as e:
        raise HTTPException(400, f"Não deu pra ler esse arquivo: {str(e)[:100]}")
    projeto.save(p)
    return {"media": m, "burned_captions": bool(rec and rec.get("captions"))}


@app.post("/api/projetos/{pid}/upload")
async def projetos_upload(pid: str, file: UploadFile = File(...)):
    p = _proj(pid)
    name = Path(file.filename or "arquivo").name
    ext = Path(name).suffix.lower()
    if ext not in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac",
                   ".png", ".jpg", ".jpeg", ".webp", ".gif"):
        raise HTTPException(400, "Formato não suportado. Use vídeo (mp4, mov…), áudio (mp3, wav…) ou imagem (png, jpg…).")
    d = projeto.projects_dir() / "midia"
    d.mkdir(parents=True, exist_ok=True)
    dst = d / name
    i = 2
    while dst.exists():
        dst = d / f"{Path(name).stem} ({i}){ext}"
        i += 1
    with dst.open("wb") as f:
        while chunk := await file.read(8 * 1024 * 1024):
            f.write(chunk)
    try:
        m = projeto.add_media(p, dst)
    except Exception as e:
        dst.unlink(missing_ok=True)
        raise HTTPException(400, f"Não deu pra ler esse arquivo: {str(e)[:100]}")
    projeto.save(p)
    return {"media": m}


@app.get("/api/projetos/{pid}/m/{mid}")
def projetos_media_file(pid: str, mid: str):
    try:
        m = projeto.media_of(_proj(pid), mid)
    except ValueError:
        raise HTTPException(404)
    f = Path(m["path"])
    if not f.exists():
        raise HTTPException(404, "Arquivo sumiu da pasta")
    return FileResponse(f)


@app.get("/api/thumb")
def any_thumb(path: str, t: float = 1.0, h: int = 160):
    """Miniatura de um vídeo da pasta do CortesPro (usada no editor pra listar os cortes)."""
    f = _check_inside(Path(path))
    if not f.exists():
        raise HTTPException(404)
    h = max(32, min(360, h))
    d = config.work_dir() / "miniaturas"
    d.mkdir(parents=True, exist_ok=True)
    import hashlib
    out = d / f"c_{hashlib.md5(str(f).encode()).hexdigest()[:12]}_{int(f.stat().st_mtime)}_{int(t * 10)}_{h}.jpg"
    if not out.exists():
        subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(f), "-frames:v", "1",
                        "-vf", f"scale=-2:{h}", "-q:v", "5", str(out)], capture_output=True, timeout=30)
    if not out.exists():
        raise HTTPException(404)
    return FileResponse(out, headers={"Cache-Control": "max-age=86400"})


@app.get("/api/projetos/{pid}/thumb/{mid}")
def projetos_thumb(pid: str, mid: str, t: float = 0.0, h: int = 72):
    try:
        m = projeto.media_of(_proj(pid), mid)
    except ValueError:
        raise HTTPException(404)
    f = Path(m["path"])
    h = max(32, min(360, h))
    if m["kind"] == "audio" or not f.exists():
        raise HTTPException(404)
    d = config.work_dir() / "miniaturas"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{mid}_{int(t * 10)}_{h}.jpg"
    if not out.exists():
        args = [config.ffmpeg_bin(), "-v", "error", "-y"]
        if m["kind"] == "video":
            args += ["-ss", f"{max(0.0, min(t, m['dur'] - 0.05)):.2f}"]
        subprocess.run(args + ["-i", str(f), "-frames:v", "1", "-vf", f"scale=-2:{h}", "-q:v", "5", str(out)],
                       capture_output=True, timeout=30)
    if not out.exists():
        raise HTTPException(404)
    return FileResponse(out, headers={"Cache-Control": "max-age=86400"})


@app.get("/api/projetos/{pid}/onda/{mid}")
def projetos_wave(pid: str, mid: str, n: int = 400):
    """Forma de onda (picos de 0 a 1) pra desenhar o áudio na linha do tempo."""
    try:
        m = projeto.media_of(_proj(pid), mid)
    except ValueError:
        raise HTTPException(404)
    import numpy as np
    d = config.work_dir() / "ondas"
    d.mkdir(parents=True, exist_ok=True)
    cache = d / f"{mid}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    if not m.get("has_audio"):
        return {"peaks": [], "per_sec": 0}
    raw = subprocess.run([config.ffmpeg_bin(), "-v", "error", "-i", m["path"], "-ac", "1", "-ar", "2000", "-f", "s16le", "-"],
                         capture_output=True, timeout=300).stdout
    a = np.abs(np.frombuffer(raw, dtype=np.int16).astype(np.float32)) / 32768.0
    per = 20  # 20 valores por segundo
    k = max(1, 2000 // per)
    peaks = a[: len(a) // k * k].reshape(-1, k).max(axis=1) if len(a) >= k else a
    mx = float(peaks.max()) if len(peaks) else 1.0
    res = {"peaks": [round(float(x) / (mx or 1), 3) for x in peaks], "per_sec": per}
    cache.write_text(json.dumps(res))
    return res


@app.post("/api/projetos/{pid}/legenda")
def projetos_caption(pid: str, data: dict):
    p = _proj(pid)
    mid = data.get("media", "")
    try:
        m = projeto.media_of(p, mid)
    except ValueError as e:
        raise HTTPException(404, str(e))

    def work(progress):
        progress(5, "Gerando a legenda com IA…")
        pr = projeto.load(pid)
        mm = projeto.transcribe_media(pr, mid)
        projeto.save(pr)
        return len(mm.get("words") or [])
    return {"job": jobs.submit("analyze", f"Legenda: {m['name']}", work)}


@app.post("/api/projetos/{pid}/musica")
def projetos_music(pid: str, data: dict):
    """Vídeo com música: baixa a música (se veio link), acha o trecho, ouve a letra e monta as cenas no ritmo."""
    p = _proj(pid)
    url = str(data.get("song_url") or "").strip()
    mid = str(data.get("song_media") or "")
    if not url and not mid:
        raise HTTPException(400, "Escolha a música: um arquivo ou um link.")
    if url and not re.match(r"https?://", url):
        raise HTTPException(400, "Link inválido.")
    bgs = [str(x) for x in data.get("backgrounds") or []]
    if not bgs:
        raise HTTPException(400, "Escolha pelo menos um vídeo ou imagem de fundo.")
    for b in bgs + ([mid] if mid else []):
        try:
            projeto.media_of(p, b)
        except ValueError:
            raise HTTPException(400, "Arquivo não encontrado no projeto.")
    start = data.get("start")
    opts = {"start": None if start in (None, "", "auto") else float(start), "length": float(data.get("length") or 30),
            "pace": str(data.get("pace") or "medio"), "look": str(data.get("look") or "por-do-sol"),
            "lyrics": str(data.get("lyrics") or "")[:5000]}

    def work(progress):
        song = mid
        if url:
            progress(2, "Baixando a música…")
            f = downloader.download(url, mode="audio", progress=lambda pc, m: progress(2 + pc * 0.2, m), with_chat=False)
            pr = projeto.load(pid)
            song = projeto.add_media(pr, f)["id"]
            projeto.save(pr)
        return musica.build(pid, song, bgs, progress=lambda pc, m: progress(22 + pc * 0.78, m), **opts)["id"]
    return {"job": jobs.submit("render", f"Vídeo com música: {p['name']}", work)}


@app.post("/api/projetos/{pid}/letra")
def projetos_lyrics(pid: str, data: dict):
    _proj(pid)
    try:
        p = musica.resync(pid, str(data.get("media", "")), str(data.get("text") or "")[:5000])
    except ValueError as e:
        raise HTTPException(400, str(e))
    m = projeto.media_of(p, data["media"])
    return {"words": m["words"]}


@app.post("/api/projetos/{pid}/exportar")
def projetos_export(pid: str, data: dict):
    p = _proj(pid)
    q = data.get("quality") if data.get("quality") in config.QUALITY else (config.load().get("quality_default") or "alta")
    name = str(data.get("name") or p["name"])
    return {"job": jobs.submit("render", f"Exportando: {name}",
                               lambda progress: str(projeto.export(projeto.load(pid), q, name, progress)))}


# ---------- apoie o projeto (o app é grátis) ----------
@app.get("/api/apoio")
def apoio_get():
    d = apoio.dados()
    return {k: v for k, v in d.items() if k not in ("cidade",)}


@app.get("/api/apoio/pix")
def apoio_pix(valor: float | None = None):
    try:
        return apoio.pix(valor)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------- suporte: relatório de erro + seu PC ----------
@app.get("/api/relatorio")
def relatorio():
    return {"text": diagnostico.report(), "issue_url": diagnostico.issue_url(),
            "errors": [{k: v for k, v in x.items() if k != "trace"} for x in list(diagnostico.RECENT)[-5:]]}


@app.get("/api/hardware")
def hardware_get():
    return hardware.summary()


@app.post("/api/hardware/aplicar")
def hardware_apply(request: Request):
    _only_pc(request)
    rec = hardware.apply()
    return {**hardware.summary(), "applied": rec}


# ---------- avisos (ntfy / Discord / Telegram) ----------
@app.get("/api/avisos")
def avisos_get():
    st = notify.status_all()
    if st["telegram"]["configured"] and not st["telegram"]["connected"]:
        try:
            notify.find_chat()
            st = notify.status_all()
        except Exception:
            pass
    return st


@app.post("/api/avisos")
def avisos_set(data: dict):
    ch = data.get("channel", "")
    try:
        if ch == "ntfy" and data.get("topic"):
            return notify.ntfy_connect(data["topic"], data.get("server", ""))
        if ch == "discord" and data.get("webhook"):
            return notify.discord_connect(data["webhook"])
        if data.get("test"):
            notify.test(ch)
            return notify.status_all()
        if data.get("disconnect"):
            return notify.disconnect(ch)
        return notify.set_option(ch, **{k: v for k, v in data.items() if k != "channel"})
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"{ch or 'aviso'}: {str(e)[:120]}")


# ---------- 1 toque + painel ----------
class AutoIn(BaseModel):
    url: str = ""
    path: str = ""
    count: int = 3
    clip_len: float = 30
    mode: str = "hibrido"
    layout: str = "dividida"
    preset: str | None = None
    quality: str = "alta"
    priorities: str = ""
    hook: bool = True
    cut_silence: bool = False
    zoom: bool = True
    emojis: bool = True
    send_telegram: bool = True
    creator: str = ""


@app.post("/api/auto")
def api_auto(a: AutoIn):
    if not a.url and not a.path:
        raise HTTPException(400, "Cole um link ou escolha um vídeo.")
    if a.path:
        a.path = str(_check_inside(Path(a.path)))
    label = a.url or Path(a.path).name
    kw = a.model_dump()
    kw["count"] = max(1, min(int(kw["count"]), 15))
    return {"job": jobs.submit("auto", f"1 toque: {label}", lambda progress: automatico.run(progress=progress, **kw))}


@app.get("/api/painel")
def api_painel():
    return painel.summary()


class StatusIn(BaseModel):
    path: str
    status: str  # aprovado | descartado | novo


@app.post("/api/clip/status")
def clip_status(s: StatusIn):
    c = _clip_path(s.path)
    if s.status not in ("aprovado", "descartado", "novo"):
        raise HTTPException(400, "Status inválido")
    render.update_recipe(c, status=s.status)
    return {"ok": True}


@app.get("/api/clips")
def clips_list(status: str = ""):
    """Cortes com tudo o que a tela precisa (feed do celular e galeria)."""
    out = []
    for js in sorted(config.cuts_dir().rglob("*.json"), key=lambda x: -x.stat().st_mtime):
        mp4 = js.with_suffix(".mp4")
        if not mp4.exists():
            continue
        try:
            r = json.loads(js.read_text(encoding="utf-8"))
        except Exception:
            continue
        st = r.get("status", "novo")
        if status and st != status:
            continue
        out.append({"path": str(mp4), "name": mp4.stem, "size_mb": round(mp4.stat().st_size / 1e6, 1),
                    "at": mp4.stat().st_mtime, "status": st, "title": r.get("title", ""), "creator": r.get("creator", ""),
                    "why": r.get("why", ""), "social": r.get("social") or {}, "posts": r.get("posts") or [],
                    "duration": round(sum(b - a for a, b in r.get("segments") or [[r.get("start", 0), r.get("end", 0)]]), 1)})
        if len(out) >= 300:
            break
    return out


# ---------- postar nas redes ----------
@app.get("/api/youtube")
def yt_get():
    return youtube.status()


@app.post("/api/youtube")
def yt_set(request: Request, data: dict):
    _only_pc(request)
    try:
        if data.get("disconnect"):
            cfg = config.load()
            cfg.pop("youtube", None)
            config.save(cfg)
            return youtube.status()
        if data.get("client_id"):
            return youtube.set_client(data["client_id"], data.get("client_secret", ""))
        youtube._save(**{k: v for k, v in data.items() if k in ("privacy", "category")})
        return youtube.status()
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/youtube/auth")
def yt_auth(request: Request):
    from fastapi.responses import RedirectResponse
    _only_pc(request)
    if not youtube.status()["configured"]:
        raise HTTPException(400, "Cole o ID do cliente e a chave secreta primeiro.")
    return RedirectResponse(youtube.auth_url(f"http://127.0.0.1:{MAIN_PORT}/oauth/youtube"))


@app.get("/oauth/youtube", response_class=HTMLResponse)
def yt_callback(code: str = "", state: str = "", error: str = ""):
    page = ("<meta name=viewport content='width=device-width,initial-scale=1'><body style='font-family:system-ui;"
            "background:#0E1A1B;color:#E9F2EF;padding:40px;text-align:center'><h2>{}</h2><p>{}</p></body>")
    if error:
        return page.format("YouTube não conectado", "Você cancelou ou o Google recusou. Pode fechar esta janela.")
    try:
        st = youtube.finish_auth(code, state)
        return page.format("✅ YouTube conectado", f"Canal: {st['channel'] or '—'}. Pode fechar esta janela e voltar pro CortesPro.")
    except Exception as e:
        return page.format("Não deu certo", str(e)[:200])


class PostIn(BaseModel):
    path: str
    platform: str = "youtube"
    publish_at: str | None = None   # "2026-12-08T19:00" (horário do PC) pra agendar
    privacy: str | None = None      # public | unlisted | private
    title: str | None = None
    description: str | None = None


@app.post("/api/post")
def api_post(p: PostIn):
    c = _clip_path(p.path)
    if p.platform != "youtube":
        raise HTTPException(400, "Postagem automática disponível pro YouTube. Pras outras redes use Copiar legenda + Baixar.")
    if not youtube.status()["connected"]:
        raise HTTPException(400, "Conecte o YouTube primeiro (Legenda e Marca → Redes sociais).")
    rec = render.recipe(c) or {}
    soc = (rec.get("social") or {}).get("shorts") or social.template(rec.get("title", ""), "", rec.get("creator", ""), c.stem)["shorts"]

    def work(progress):
        res = youtube.upload(c, p.title or soc["title"], p.description if p.description is not None else soc["caption"],
                             soc.get("hashtags"), p.privacy, p.publish_at, progress)
        r2 = render.recipe(c) or {}
        render.update_recipe(c, posts=(r2.get("posts") or []) + [res])
        return res["url"]
    return {"job": jobs.submit("download", f"YouTube: {c.name}", work)}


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
        log = logs / "cortespro.log"
        if log.exists() and log.stat().st_size > 5_000_000:  # não deixa o log crescer pra sempre
            log.replace(logs / "cortespro.old.log")
        f = open(log, "a", encoding="utf-8", buffering=1)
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
        threading.Timer(1.5, lambda: janela.open_ui(f"http://127.0.0.1:{port}/?abertura=1")).start()
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        if not _tray(port, server):
            t.join()
    except KeyboardInterrupt:
        pass
    finally:
        _pid_file().unlink(missing_ok=True)

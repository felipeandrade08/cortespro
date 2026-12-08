"""Monitor de lives 24/7.

- A cada X segundos checa se cada criador está ao vivo (yt-dlp: Twitch, YouTube, Kick).
- Se estiver, grava com ffmpeg em blocos de N minutos (sem recodificar = quase zero CPU).
- Cada bloco que fecha vai pra fila: acha os picos e renderiza os cortes automaticamente.
- Se o link da live expirar no meio (comum na Twitch), reconecta sozinho.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path

from . import chat, config, curation, highlights, jobs, render

MIN_FREE_GB = 5.0
LOG: deque[str] = deque(maxlen=300)
_lock = threading.RLock()
_state: dict = {"enabled": False, "interval": 60}
_creators: list[dict] = []
_rec: dict[str, "Recorder"] = {}
_thread: threading.Thread | None = None
_wake = threading.Event()

PLATFORM_URL = {
    "twitch": "https://www.twitch.tv/{}",
    "youtube": "https://www.youtube.com/@{}/live",
    "kick": "https://kick.com/{}",
}

DEFAULT_CREATOR = {
    "name": "", "platform": "twitch", "channel": "", "url": "",
    "block_min": 15, "cuts_per_block": 3, "clip_len": 30,
    "layout": "dividida", "cam_pos": "cima", "cam_corner": "auto",
    "quality": "alta", "captions": True, "handle": "",
    "keep_raw": False,  # False = "só cortes": apaga o bloco bruto depois de cortar
    "enabled": True,
    "chat": True,  # grava o chat e usa pra achar os melhores momentos
    "mode": "hibrido",  # rapido | hibrido | completo (lê a fala de cada bloco)
    "priorities": "",   # "o que procurar" deste criador
    "preset": "",       # modelo de marca ("" = o ativo)
    "hook": True,       # gancho nos 3 primeiros segundos
    "cut_silence": False,
    "zoom": True,       # zoom de impacto no pico
    "emojis": True,     # emojis automáticos
    "notify": True,     # mandar no Telegram
}


def friendly(e: Exception | str) -> str:
    """Traduz os erros técnicos do yt-dlp/ffmpeg pra algo que dá pra agir."""
    m = str(e)
    low = m.lower()
    if any(k in low for k in ("proxy", "getaddrinfo", "name resolution", "timed out", "connection refused",
                              "network is unreachable", "urlopen error")):
        return "sem conexão com o site (confira a internet ou o firewall)"
    if "404" in low or "does not exist" in low or "not found" in low:
        return "canal não encontrado (confira o nome ou o link)"
    if "403" in low or "cloudflare" in low:
        return "o site bloqueou o acesso agora; tento de novo na próxima checagem"
    if "sign in" in low or "login" in low or "members only" in low or "age" in low and "restricted" in low:
        return "live exige login ou é só para membros"
    return re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*)?", "", m).splitlines()[0][:160]


def log(msg: str) -> None:
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    LOG.append(line)
    print(line, flush=True)


# ---------------- persistência ----------------
def _file() -> Path:
    return config.base_dir() / "monitor.json"


def load() -> None:
    global _creators
    with _lock:
        if _file().exists():
            data = json.loads(_file().read_text(encoding="utf-8"))
            _state.update(data.get("state", {}))
            _creators = [{**DEFAULT_CREATOR, **c} for c in data.get("creators", [])]


def _save() -> None:
    with _lock:
        _file().write_text(json.dumps({"state": _state, "creators": _creators}, indent=2, ensure_ascii=False),
                           encoding="utf-8")


def resolve_url(c: dict) -> str:
    if c.get("url"):
        return c["url"]
    ch = c["channel"].strip().lstrip("@").rstrip("/").split("/")[-1]
    return PLATFORM_URL[c["platform"]].format(ch)


def normalize(data: dict) -> dict:
    """Aceita link completo ou só o nome do canal."""
    c = {**DEFAULT_CREATOR, **{k: v for k, v in data.items() if k in DEFAULT_CREATOR or k == "id"}}
    raw = (data.get("channel") or data.get("url") or "").strip()
    if raw.startswith("http") or "." in raw.split("/")[0]:
        url = raw if raw.startswith("http") else "https://" + raw
        c["url"] = url
        for p in PLATFORM_URL:
            if p in url or (p == "youtube" and "youtu.be" in url):
                c["platform"] = p
        m = re.search(r"(?:twitch\.tv|kick\.com|youtube\.com)/(@?[\w.-]+)", url)
        c["channel"] = m.group(1).lstrip("@") if m else url
        if c["platform"] == "youtube" and "/live" not in url and "watch" not in url:
            c["url"] = url.rstrip("/") + "/live"
    else:
        c["channel"] = raw.lstrip("@")
        c["url"] = ""
    c["name"] = c["name"] or c["channel"]
    c["block_min"] = max(0.5, min(float(c["block_min"]), 120))
    c["cuts_per_block"] = max(0, min(int(c["cuts_per_block"]), 20))
    c["clip_len"] = max(5, min(float(c["clip_len"]), 180))
    return c


# ---------------- API pública ----------------
def snapshot() -> dict:
    with _lock:
        out = []
        for c in _creators:
            r = _rec.get(c["id"])
            out.append({**c, "resolved_url": resolve_url(c),
                        "live": bool(r and r.alive()), "recording": r.info() if r and r.alive() else None,
                        "last_check": c.get("_last_check"), "last_error": c.get("_last_error")})
        return {"enabled": _state["enabled"], "interval": _state["interval"],
                "creators": out, "log": list(LOG)[-120:]}


def add_or_update(data: dict) -> dict:
    with _lock:
        c = normalize(data)
        if not c["channel"]:
            raise ValueError("Informe o canal ou o link.")
        if data.get("id"):
            for i, old in enumerate(_creators):
                if old["id"] == data["id"]:
                    c["id"] = old["id"]
                    _creators[i] = c
                    break
        else:
            c["id"] = uuid.uuid4().hex[:8]
            _creators.append(c)
        _save()
        log(f"Criador salvo: {c['name']} ({c['platform']}) → {resolve_url(c)}")
        return c


def remove(cid: str) -> None:
    stop_recording(cid)
    with _lock:
        _creators[:] = [c for c in _creators if c["id"] != cid]
        _save()


def set_enabled(on: bool, interval: int | None = None) -> None:
    with _lock:
        _state["enabled"] = bool(on)
        if interval:
            _state["interval"] = max(15, int(interval))
        _save()
    log("Monitoramento LIGADO" if on else "Monitoramento PAUSADO (gravações em andamento continuam)")
    ensure_thread()
    _wake.set()


def check_now() -> None:
    ensure_thread()
    _state["_force"] = True
    _wake.set()


def stop_recording(cid: str) -> None:
    r = _rec.get(cid)
    if r:
        r.stop()


# ---------------- detecção ----------------
def probe_live(url: str) -> dict | None:
    """Retorna info do stream se estiver ao vivo, senão None."""
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
            "format": "best[height<=1080][protocol^=m3u8]/best[height<=1080]/best",
            "socket_timeout": 20}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        msg = str(e).lower()
        if any(k in msg for k in ("not currently live", "offline", "is not live", "will begin",
                                  "premieres in", "does not exist", "no video formats", "unable to find")):
            return None
        raise
    if not info or info.get("_type") == "playlist":
        return None
    if info.get("is_live") is False or info.get("live_status") in ("was_live", "not_live", "post_live"):
        return None
    stream = info.get("url")
    if not stream and info.get("requested_formats"):
        stream = info["requested_formats"][0].get("url")
    if not stream:
        return None
    return {"stream": stream, "headers": info.get("http_headers") or {},
            "title": info.get("title") or "", "height": info.get("height")}


# ---------------- gravação ----------------
class Recorder:
    def __init__(self, creator: dict, first: dict):
        self.c = dict(creator)
        self.first = first
        self.started = time.time()
        self.dir = (config.base_dir() / "Lives" / _safe(self.c["name"]) / f"{datetime.now():%Y-%m-%d_%Hh%M}")
        self.dir.mkdir(parents=True, exist_ok=True)
        self.part = 0
        self.blocks_done = 0
        self.cuts_queued = 0
        self.title = first.get("title", "")
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._seen: set[str] = set()
        self._part_t0: dict[int, float] = {}
        self.chat: chat.LiveChat | None = None
        if self.c.get("chat", True) and _chat_supported(self.c):
            self.chat_file = self.dir / "chat_ao_vivo.jsonl"
            self.chat = chat.LiveChat(self.c["platform"], self.c["channel"], resolve_url(self.c),
                                      self.chat_file, log=log)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def alive(self) -> bool:
        return self.thread.is_alive()

    def info(self) -> dict:
        return {"since": self.started, "minutes": round((time.time() - self.started) / 60, 1),
                "blocks": self.blocks_done, "cuts": self.cuts_queued,
                "chat_msgs": self.chat.count if self.chat else None, "title": self.title, "dir": str(self.dir)}

    def stop(self) -> None:
        self._stop.set()
        p = self._proc
        if p and p.poll() is None:
            try:
                p.stdin.write(b"q")  # encerra limpo: fecha o bloco atual
                p.stdin.flush()
            except Exception:
                p.terminate()

    def _run(self):
        name = self.c["name"]
        log(f"🔴 {name} AO VIVO — gravando em blocos de {self.c['block_min']:g} min: {self.title[:80]}")
        stream = self.first
        fails = 0
        short_runs = 0
        while not self._stop.is_set():
            free = shutil.disk_usage(self.dir).free / 1e9
            if free < MIN_FREE_GB:
                log(f"⚠️ Disco com só {free:.1f} GB livres — gravação de {name} parada.")
                break
            t0 = time.time()
            code = self._record(stream)
            ran = time.time() - t0
            ghost = self.part > 1 and ran < 60 and code == 0 and not self._stop.is_set()
            self._collect(final=True, discard=ghost)
            if self._stop.is_set() or ghost:
                break
            # Gravações curtas seguidas = a plataforma ainda mostra a live, mas ela já acabou
            # (playlist "fantasma"). Sem isso o app regravaria o mesmo final em loop.
            short_runs = short_runs + 1 if ran < 60 else 0
            if short_runs >= 2:
                break
            # ffmpeg saiu: a live acabou (código 0) ou o link expirou/caiu. Confere de novo.
            time.sleep(20 if code == 0 else 3)
            try:
                stream = probe_live(resolve_url(self.c))
            except Exception as e:
                stream = None
                log(f"{name}: erro ao reconectar ({friendly(e)})")
            if not stream:
                fails += 1
                if fails >= 3 or code == 0:
                    break
                time.sleep(10)
                continue
            fails = 0
            log(f"{name}: reconectando (stream caiu ou o link expirou)…")
        self._cleanup()
        log(f"⏹ {name}: gravação encerrada — {self.blocks_done} blocos, {self.cuts_queued} cortes na fila.")

    def _cleanup(self):
        if self.chat:
            self.chat.stop()
            log(f"💬 {self.c['name']}: {self.chat.count} mensagens de chat gravadas")
            if not self.c["keep_raw"]:
                self.chat_file.unlink(missing_ok=True)
        for f in self.dir.glob("p*_lista.csv"):
            f.unlink(missing_ok=True)
        try:
            self.dir.rmdir()  # só remove se ficou vazia (modo "só cortes")
        except OSError:
            pass

    def _record(self, s: dict) -> int:
        self.part += 1
        pattern = self.dir / f"p{self.part:02d}_bloco_%03d.ts"
        seglist = self.dir / f"p{self.part:02d}_lista.csv"
        hdr = "".join(f"{k}: {v}\r\n" for k, v in s.get("headers", {}).items())
        cmd = [config.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y"]
        if hdr:
            cmd += ["-headers", hdr]
        cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
                "-rw_timeout", "30000000"] if s["stream"].startswith("http") else []
        cmd += ["-i", s["stream"], "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
                "-f", "segment", "-segment_time", str(int(self.c["block_min"] * 60)),
                "-reset_timestamps", "1", "-segment_list", str(seglist), "-segment_list_type", "csv",
                str(pattern)]
        self._part_t0[self.part] = time.time()
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.PIPE)
        self._seglist = seglist
        while self._proc.poll() is None:
            if self._stop.wait(5):
                self.stop()
                try:
                    self._proc.wait(15)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                break
            if self._proc.poll() is not None:
                break  # o último bloco é decidido em _run (pode ser "fantasma")
            self._collect()
        err = (self._proc.stderr.read() or b"").decode("utf-8", "replace").strip()
        if err and not self._stop.is_set():
            log(f"{self.c['name']}: ffmpeg → {err.splitlines()[-1][:160]}")
        return self._proc.returncode or 0

    def _collect(self, final: bool = False, discard: bool = False):
        """Lê a lista de blocos fechados pelo ffmpeg e manda cada um novo pro auto-corte."""
        lst = getattr(self, "_seglist", None)
        if not lst or not lst.exists():
            return
        with lst.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.reader(f) if r]
        for r in rows:
            seg = self.dir / r[0]
            if r[0] in self._seen or not seg.exists():
                continue
            self._seen.add(r[0])
            if discard:  # reconexão "fantasma": é o final repetido da live, joga fora
                seg.unlink(missing_ok=True)
                continue
            self.blocks_done += 1
            dur = float(r[2]) - float(r[1]) if len(r) >= 3 else 0
            if dur < max(10, self.c["clip_len"]):
                log(f"{self.c['name']}: bloco {r[0]} muito curto ({dur:.0f}s), ignorado.")
                if not self.c["keep_raw"]:
                    seg.unlink(missing_ok=True)
                continue
            self._attach_chat(seg, r)
            self._queue_cuts(seg)

    def _attach_chat(self, seg: Path, row: list[str]):
        """Salva ao lado do bloco só as mensagens daquele trecho, com tempo relativo ao bloco."""
        if not self.chat or len(row) < 3:
            return
        part = int(seg.name[1:3]) if seg.name[1:3].isdigit() else self.part
        t0 = self._part_t0.get(part)
        if t0 is None:
            return
        # +1,5 s: tempo médio entre abrir o ffmpeg e o primeiro frame gravado
        a, b = t0 + 1.5 + float(row[1]), t0 + 1.5 + float(row[2])
        msgs = chat.slice_live(self.chat_file, a, b)
        if msgs:
            chat.save(seg, msgs)

    def _queue_cuts(self, seg: Path):
        c = dict(self.c)
        if c["cuts_per_block"] <= 0:
            log(f"{c['name']}: bloco salvo ({seg.name}) — cortes automáticos desligados.")
            return
        self.cuts_queued += c["cuts_per_block"]
        out_dir = config.cuts_dir() / _safe(c["name"])
        label = f"{c['name']} · {seg.name}"

        def work(progress):
            picks = curation.find_moments(seg, c["cuts_per_block"], c["clip_len"], c.get("mode", "hibrido"),
                                          c.get("priorities", ""), progress=lambda p, m: progress(p * 0.2, m))
            outs = []
            for i, pk in enumerate(picks):
                base = 20 + i * 80 / len(picks)
                stamp = datetime.now().strftime("%Y%m%d_%H%M")
                from . import marca, notify
                bm = marca.get(c.get("preset") or None)
                out = render.render_clip(
                    seg, pk["start"], pk["end"], layout=c["layout"], cam_pos=c["cam_pos"],
                    cam_corner=c["cam_corner"], quality=c["quality"], captions=c["captions"],
                    handle=c["handle"] or bm["handle"], out_dir=out_dir, style=bm["style"], logo=bm["logo"],
                    title=pk.get("title", ""), peak=pk.get("peak"), quote=pk.get("quote", ""), creator=c["name"],
                    hook=c.get("hook", True), cut_silence=c.get("cut_silence", False), zoom=c.get("zoom", True),
                    emojis=c.get("emojis", True),
                    out_name=f"{_safe(c['name'])}_{stamp}_{seg.stem}_top{pk['rank']}",
                    progress=lambda p, m, b=base: progress(b + p * 0.8 / len(picks), f"Corte {i + 1}/{len(picks)}: {m}"))
                if c.get("notify", True):
                    notify.clip_ready(out)
                outs.append(str(out))
            if not c["keep_raw"]:
                seg.unlink(missing_ok=True)
                chat.sidecar(seg).unlink(missing_ok=True)
            log(f"✂️ {c['name']}: {len(outs)} cortes prontos de {seg.name}")
            return outs

        jobs.submit("auto", label, work)
        log(f"{c['name']}: bloco {seg.name} fechado → {c['cuts_per_block']} cortes na fila")


def _chat_supported(c: dict) -> bool:
    url = resolve_url(c)
    return any(d in url for d in ("twitch.tv", "kick.com", "youtube.com", "youtu.be"))


def _safe(s: str) -> str:
    return re.sub(r"[^\w.-]+", "_", s, flags=re.UNICODE).strip("_")[:40] or "criador"


# ---------------- loop principal ----------------
def ensure_thread() -> None:
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True)
        _thread.start()


def _loop():
    while True:
        force = _state.pop("_force", False)
        if _state["enabled"] or force:
            with _lock:
                todo = [c for c in _creators if c["enabled"]
                        and not (_rec.get(c["id"]) and _rec[c["id"]].alive())]
            for c in todo:
                try:
                    s = probe_live(resolve_url(c))
                    c["_last_check"] = time.time()
                    c["_last_error"] = None
                    if s:
                        _rec[c["id"]] = Recorder(c, s)
                    elif force:
                        log(f"{c['name']}: offline")
                except Exception as e:
                    c["_last_error"] = friendly(e)
                    log(f"{c['name']}: {friendly(e)}")
        _wake.wait(_state["interval"])
        _wake.clear()


def start() -> None:
    """Chamado quando o app abre."""
    load()
    for c in _creators:
        c.setdefault("id", uuid.uuid4().hex[:8])
    ensure_thread()
    if _state["enabled"]:
        log(f"Monitor iniciado — {len(_creators)} criador(es), checando a cada {_state['interval']}s")


def shutdown() -> None:
    for r in list(_rec.values()):
        r.stop()
    for r in list(_rec.values()):
        r.thread.join(timeout=20)

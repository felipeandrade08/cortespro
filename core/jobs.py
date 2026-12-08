"""Fila de tarefas em segundo plano (uma por vez, pra não travar o PC renderizando 5 vídeos juntos)."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

_pool = ThreadPoolExecutor(max_workers=1)
_lock = threading.Lock()
JOBS: dict[str, dict[str, Any]] = {}


def submit(kind: str, label: str, fn: Callable[..., Any], *args, **kwargs) -> str:
    jid = uuid.uuid4().hex[:10]
    job = {"id": jid, "kind": kind, "label": label, "status": "na fila", "progress": 0.0,
           "message": "Aguardando…", "result": None, "error": None, "created": time.time()}
    with _lock:
        JOBS[jid] = job

    def progress(p: float, msg: str):
        job["progress"] = round(float(p), 1)
        job["message"] = msg

    def run():
        job["status"] = "rodando"
        try:
            job["result"] = fn(*args, progress=progress, **kwargs)
            job["status"] = "concluído"
            job["progress"] = 100.0
        except Exception as e:
            from . import diagnostico
            info = diagnostico.record(label, e)
            job["status"] = "erro"
            job["error"] = info["message"]
            job["hint"] = info["hint"]
            job["raw"] = info["raw"]
            job["message"] = info["message"]
            print(f"[erro] {kind}: {label}", flush=True)
            traceback.print_exc()

    _pool.submit(run)
    return jid


def public(job: dict) -> dict:
    out = dict(job)
    r = out.get("result")
    if r is not None and not isinstance(r, (dict, list, str, int, float)):
        out["result"] = str(r)
    return out


def listing() -> list[dict]:
    with _lock:
        jobs = sorted(JOBS.values(), key=lambda j: -j["created"])[:50]
    return [public(j) for j in jobs]

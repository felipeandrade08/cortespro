"""Postagem no YouTube (Shorts) pela API oficial, com agendamento.

Configuração (uma vez, uns 10 minutos):
1. console.cloud.google.com → crie um projeto → "APIs e serviços" → ative a "YouTube Data API v3".
2. "Tela de consentimento OAuth": tipo Externo, adicione seu e-mail como usuário de teste.
3. "Credenciais" → "Criar credenciais" → "ID do cliente OAuth" → tipo "App para computador".
4. Copie o ID do cliente e a chave secreta pro CortesPro e clique em "Conectar YouTube".
A cota padrão do Google permite ~6 envios por dia por projeto.
"""
from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import config

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
CHUNK = 8 * 1024 * 1024
_access: dict = {"token": None, "exp": 0}
_state: dict = {}


def settings() -> dict:
    y = config.load().get("youtube") or {}
    return {"client_id": y.get("client_id", ""), "client_secret": y.get("client_secret", ""),
            "refresh_token": y.get("refresh_token"), "channel": y.get("channel", ""),
            "category": y.get("category", "20"), "privacy": y.get("privacy", "public")}


def _save(**kw) -> None:
    cfg = config.load()
    cfg["youtube"] = {**settings(), **kw}
    config.save(cfg)


def status() -> dict:
    s = settings()
    return {"configured": bool(s["client_id"] and s["client_secret"]), "connected": bool(s["refresh_token"]),
            "channel": s["channel"], "privacy": s["privacy"], "category": s["category"]}


def set_client(client_id: str, client_secret: str) -> dict:
    client_id, client_secret = client_id.strip(), client_secret.strip()
    if not client_id.endswith(".apps.googleusercontent.com") or not client_secret:
        raise ValueError("O ID do cliente termina com .apps.googleusercontent.com. Copie os dois campos de novo.")
    _save(client_id=client_id, client_secret=client_secret, refresh_token=None, channel="")
    return status()


def auth_url(redirect: str) -> str:
    s = settings()
    st = secrets.token_urlsafe(16)
    _state["value"], _state["redirect"] = st, redirect
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": s["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": st})


def _post_form(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Google recusou ({e.code}): {e.read()[:200].decode('utf-8', 'replace')}")


def finish_auth(code: str, state: str) -> dict:
    if not state or state != _state.get("value"):
        raise ValueError("Pedido de login inválido ou expirado. Clique em Conectar YouTube de novo.")
    s = settings()
    tok = _post_form(TOKEN_URL, {"code": code, "client_id": s["client_id"], "client_secret": s["client_secret"],
                                 "redirect_uri": _state["redirect"], "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        raise RuntimeError("O Google não devolveu a autorização permanente. Tente conectar de novo.")
    _access.update(token=tok["access_token"], exp=time.time() + int(tok.get("expires_in", 3600)) - 60)
    _save(refresh_token=tok["refresh_token"])
    try:
        ch = _api_get("channels", {"part": "snippet", "mine": "true"})
        _save(channel=(ch.get("items") or [{}])[0].get("snippet", {}).get("title", ""))
    except Exception:
        pass
    return status()


def access_token() -> str:
    if _access["token"] and time.time() < _access["exp"]:
        return _access["token"]
    s = settings()
    if not s["refresh_token"]:
        raise RuntimeError("YouTube não conectado.")
    tok = _post_form(TOKEN_URL, {"client_id": s["client_id"], "client_secret": s["client_secret"],
                                 "refresh_token": s["refresh_token"], "grant_type": "refresh_token"})
    _access.update(token=tok["access_token"], exp=time.time() + int(tok.get("expires_in", 3600)) - 60)
    return _access["token"]


def _api_get(path: str, params: dict) -> dict:
    req = urllib.request.Request(f"{API}/{path}?{urllib.parse.urlencode(params)}",
                                 headers={"Authorization": f"Bearer {access_token()}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def upload(path: str | Path, title: str, description: str = "", tags: list[str] | None = None,
           privacy: str | None = None, publish_at: str | None = None, progress=None) -> dict:
    """Envia o vídeo (upload retomável, em pedaços). publish_at = data/hora ISO pra agendar."""
    progress = progress or (lambda p, m: None)
    path = Path(path)
    s = settings()
    status_body = {"privacyStatus": privacy or s["privacy"], "selfDeclaredMadeForKids": False}
    if publish_at:  # agendado: o YouTube exige "privado" + publishAt
        dt = datetime.fromisoformat(publish_at)
        if dt.tzinfo is None:
            dt = dt.astimezone()
        status_body.update(privacyStatus="private", publishAt=dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"))
    meta = {"snippet": {"title": title[:100], "description": description[:5000],
                        "tags": [t.lstrip("#") for t in (tags or [])][:30], "categoryId": s["category"],
                        "defaultLanguage": "pt-BR", "defaultAudioLanguage": "pt-BR"},
            "status": status_body}
    size = path.stat().st_size
    req = urllib.request.Request(f"{UPLOAD}?uploadType=resumable&part=snippet,status", data=json.dumps(meta).encode(),
                                 headers={"Authorization": f"Bearer {access_token()}",
                                          "Content-Type": "application/json; charset=UTF-8",
                                          "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            session = r.headers["Location"]
    except urllib.error.HTTPError as e:
        body = e.read()[:300].decode("utf-8", "replace")
        if "quotaExceeded" in body:
            raise RuntimeError("Cota diária do YouTube acabou (≈6 envios/dia). Tente amanhã ou agende.")
        raise RuntimeError(f"YouTube recusou o envio ({e.code}): {body}")
    sent = 0
    with path.open("rb") as f:
        while True:
            f.seek(sent)
            chunk = f.read(CHUNK)
            end = sent + len(chunk) - 1
            put = urllib.request.Request(session, data=chunk, method="PUT",
                                         headers={"Content-Length": str(len(chunk)),
                                                  "Content-Range": f"bytes {sent}-{end}/{size}"})
            try:
                with urllib.request.urlopen(put, timeout=300) as r:
                    res = json.loads(r.read())  # 200/201: terminou
                    break
            except urllib.error.HTTPError as e:
                if e.code != 308:  # 308 = "recebi, manda o resto"
                    raise RuntimeError(f"Envio interrompido ({e.code}): {e.read()[:200].decode('utf-8', 'replace')}")
                rng = e.headers.get("Range")
                sent = int(rng.split("-")[1]) + 1 if rng else sent + len(chunk)
                progress(min(99, sent / size * 100), f"Enviando pro YouTube… {sent / size * 100:.0f}%")
    vid = res["id"]
    progress(100, "Publicado no YouTube" if not publish_at else "Agendado no YouTube")
    return {"platform": "youtube", "id": vid, "url": f"https://youtube.com/shorts/{vid}",
            "scheduled": publish_at, "at": time.time()}


def stats(ids: list[str]) -> dict:
    out = {}
    for i in range(0, len(ids), 50):
        d = _api_get("videos", {"part": "statistics", "id": ",".join(ids[i:i + 50])})
        for it in d.get("items", []):
            st = it.get("statistics", {})
            out[it["id"]] = {k: int(st.get(k, 0)) for k in ("viewCount", "likeCount", "commentCount")}
    return out

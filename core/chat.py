"""Chat das lives como sinal de “momento bom”.

Formato comum: arquivo `<video>.chat.jsonl` ao lado do vídeo, uma mensagem por linha:
    {"t": 123.4, "u": "fulano", "m": "KKKKKKK"}     (t = segundos desde o início do vídeo)

Fontes:
- Twitch ao vivo: IRC anônimo (sem login, sem token).
- Kick ao vivo: websocket público (Pusher) do chat.
- YouTube ao vivo e VODs Twitch/YouTube: biblioteca chat-downloader (opcional).
"""
from __future__ import annotations

import json
import random
import re
import socket
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

import numpy as np

# ------------------------------------------------------------------ arquivos

def sidecar(video: str | Path) -> Path:
    v = Path(video)
    return v.with_name(v.stem + ".chat.jsonl")


def load(video: str | Path) -> list[dict]:
    p = sidecar(video)
    if not p.exists():
        return []
    out = []
    with p.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
                out.append({"t": float(d["t"]), "u": str(d.get("u", "")), "m": str(d.get("m", ""))})
            except Exception:
                continue
    return out


def save(video: str | Path, msgs: Iterable[dict]) -> int:
    n = 0
    with sidecar(video).open("w", encoding="utf-8") as f:
        for m in msgs:
            f.write(json.dumps({"t": round(m["t"], 2), "u": m.get("u", ""), "m": m.get("m", "")},
                               ensure_ascii=False) + "\n")
            n += 1
    return n


# ------------------------------------------------------------------ pontuação

# Reações que indicam momento de corte. Peso = quanto vale cada ocorrência.
HYPE = [
    (re.compile(r"k{4,}|(?:ha){3,}|(?:rs){3,}|(?:ks){3,}|kkk+", re.I), 1.0, "KKKK"),
    (re.compile(r"\b(?:lul|omegalul|kekw|lmao|lmfao|icant|pepelaugh)\b", re.I), 1.0, "KEKW"),
    (re.compile(r"\b(?:pog|pogchamp|poggers|pogu|w+|insano|absurdo|monstro|brabo+|craque)\b", re.I), 0.9, "POG"),
    (re.compile(r"\b(?:clip|clipa|clipou|clipem|corta|cortem)\b", re.I), 1.6, "CLIPA"),
    (re.compile(r"\b(?:caralho|crlh|mds|meu deus|nossa|vish|oloco|que isso|noo+|n[aã]o+)\b", re.I), 0.8, "MDS"),
    (re.compile(r"[😂🤣💀😭🔥😱🤯]"), 0.7, "😂"),
    (re.compile(r"^\?+$|^!+$"), 0.5, "???"),
]


def hype_weight(msg: str) -> tuple[float, str | None]:
    best, tag = 0.0, None
    for rx, w, name in HYPE:
        if rx.search(msg) and w > best:
            best, tag = w, name
    if len(msg) >= 6 and msg.isupper() and any(c.isalpha() for c in msg):
        best = max(best, 0.4)  # GRITANDO NO CHAT
    return best, tag


def curve(msgs: list[dict], n_bins: int, hop: float, reaction: float = 4.0) -> tuple[np.ndarray, list[dict]]:
    """Retorna (curva de empolgação do chat por bin, detalhes por bin).

    O chat reage alguns segundos DEPOIS do lance: `reaction` puxa a curva pra trás no tempo.
    """
    rate = np.zeros(n_bins)
    hype = np.zeros(n_bins)
    users: list[set] = [set() for _ in range(n_bins)]
    tags: list[dict] = [dict() for _ in range(n_bins)]
    for m in msgs:
        i = int((m["t"] - reaction) / hop)
        if 0 <= i < n_bins:
            rate[i] += 1
            users[i].add(m["u"])
            w, tag = hype_weight(m["m"])
            hype[i] += w
            if tag:
                tags[i][tag] = tags[i].get(tag, 0) + 1
    uniq = np.array([len(u) for u in users], dtype=float)
    # Pessoas diferentes reagindo vale mais que 1 pessoa spammando.
    raw = 0.45 * uniq + 0.25 * rate + 0.9 * hype
    return raw, [{"msgs": int(rate[i]), "tags": tags[i]} for i in range(n_bins)]


# ------------------------------------------------------------------ gravação ao vivo

class LiveChat:
    """Grava o chat em tempo real num .jsonl com horário absoluto (time.time())."""

    def __init__(self, platform: str, channel: str, url: str, out: Path,
                 log: Callable[[str], None] = print):
        self.platform, self.channel, self.url, self.out = platform, channel.lower(), url, out
        self.log = log
        self.count = 0
        self._stop = threading.Event()
        self._f = out.open("a", encoding="utf-8")
        self._lock = threading.Lock()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self._stop.set()
        self.thread.join(timeout=5)
        with self._lock:
            self._f.close()

    def _emit(self, user: str, msg: str, ts: float | None = None):
        with self._lock:
            if self._f.closed:
                return
            self._f.write(json.dumps({"ts": round(ts or time.time(), 3), "u": user, "m": msg},
                                     ensure_ascii=False) + "\n")
            self._f.flush()
            self.count += 1

    def _run(self):
        fn = {"twitch": self._twitch, "kick": self._kick}.get(self.platform, self._generic)
        backoff = 2
        while not self._stop.is_set():
            try:
                fn()
                backoff = 2
            except Exception as e:
                if self._stop.is_set():
                    break
                self.log(f"chat {self.channel}: {str(e)[:120]} — reconectando em {backoff}s")
            self._stop.wait(backoff)
            backoff = min(backoff * 2, 60)

    # --- Twitch: IRC anônimo ---
    TWITCH_HOST = ("irc.chat.twitch.tv", 6667)

    def _twitch(self):
        s = socket.create_connection(self.TWITCH_HOST, timeout=30)
        s.settimeout(1.0)
        nick = f"justinfan{random.randint(10000, 99999)}"
        s.sendall(f"NICK {nick}\r\nJOIN #{self.channel}\r\n".encode())
        buf = b""
        last = time.time()
        try:
            while not self._stop.is_set():
                try:
                    data = s.recv(65536)
                except socket.timeout:
                    if time.time() - last > 330:
                        raise ConnectionError("sem resposta do servidor de chat")
                    continue
                if not data:
                    raise ConnectionError("conexão do chat fechada")
                last = time.time()
                buf += data
                *lines, buf = buf.split(b"\r\n")
                for raw in lines:
                    line = raw.decode("utf-8", "replace")
                    if line.startswith("PING"):
                        s.sendall(line.replace("PING", "PONG", 1).encode() + b"\r\n")
                        continue
                    p = parse_twitch(line)
                    if p:
                        self._emit(*p)
        finally:
            s.close()

    # --- Kick: Pusher websocket ---
    KICK_WS = "wss://ws-us2.pusher.com/app/32cbd69e4b950bf97679?protocol=7&client=js&version=8.4.0&flash=false"

    def _kick(self):
        import websocket
        room = kick_chatroom_id(self.channel)
        ws = websocket.create_connection(self.KICK_WS, timeout=30)
        ws.settimeout(1.0)
        ws.send(json.dumps({"event": "pusher:subscribe", "data": {"auth": "", "channel": f"chatrooms.{room}.v2"}}))
        last = time.time()
        try:
            while not self._stop.is_set():
                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    if time.time() - last > 120:
                        ws.send(json.dumps({"event": "pusher:ping", "data": {}}))
                        last = time.time()
                    continue
                last = time.time()
                p = parse_kick(raw)
                if p:
                    self._emit(*p)
        finally:
            ws.close()

    # --- YouTube (e outros): chat-downloader ---
    def _generic(self):
        try:
            from chat_downloader import ChatDownloader
        except ImportError:
            self.log("chat: instale 'chat-downloader' pra ler o chat do YouTube")
            self._stop.wait(3600)
            return
        for item in ChatDownloader().get_chat(self.url, message_groups=["messages"]):
            if self._stop.is_set():
                break
            ts = item.get("timestamp")
            self._emit((item.get("author") or {}).get("name", ""), item.get("message") or "",
                       ts / 1e6 if ts else None)


_TW = re.compile(r"^(?:@\S+ )?:(\w+)!\S+ PRIVMSG #\w+ :(.*)$")


def parse_twitch(line: str) -> tuple[str, str] | None:
    m = _TW.match(line)
    if not m:
        return None
    msg = m.group(2)
    if msg.startswith("\x01ACTION "):
        msg = msg[8:].rstrip("\x01")
    return m.group(1), msg


def parse_kick(raw: str) -> tuple[str, str] | None:
    try:
        ev = json.loads(raw)
        if ev.get("event") != "App\\Events\\ChatMessageEvent":
            return None
        d = json.loads(ev["data"]) if isinstance(ev["data"], str) else ev["data"]
        msg = re.sub(r"\[emote:\d+:([^\]]+)\]", r"\1", d.get("content", ""))
        return (d.get("sender") or {}).get("username", ""), msg
    except Exception:
        return None


def kick_chatroom_id(channel: str) -> int:
    import yt_dlp  # usa o mesmo "navegador" do yt-dlp, que passa melhor pelo Cloudflare da Kick
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        data = ydl.urlopen(f"https://kick.com/api/v2/channels/{channel}").read()
    return int(json.loads(data)["chatroom"]["id"])


def slice_live(live_file: Path, start_ts: float, end_ts: float) -> list[dict]:
    """Pega as mensagens de [start_ts, end_ts] (horário absoluto) e converte pra tempo relativo."""
    out = []
    if not live_file.exists():
        return out
    with live_file.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except Exception:
                continue
            if start_ts <= d["ts"] <= end_ts:
                out.append({"t": d["ts"] - start_ts, "u": d["u"], "m": d["m"]})
    return out


# ------------------------------------------------------------------ importar chat de outros programas

_TXT = re.compile(r"^\[?(?:(\d+):)?(\d{1,2}):(\d{2})(?:[.,]\d+)?\]?\s+([^:]{1,40}):\s?(.*)$")


def parse_any(raw: str) -> list[dict]:
    """Aceita: nosso .jsonl, TwitchDownloader (.json), chat-downloader (.json),
    yt-dlp live_chat (.json por linha) e texto "[0:12:34] fulano: mensagem"."""
    raw = raw.lstrip("﻿").strip()
    out: list[dict] = []

    def add(t, u, m):
        if t is not None and m:
            out.append({"t": float(t), "u": str(u or ""), "m": str(m)})

    try:
        data = json.loads(raw)
        if isinstance(data, dict) and "comments" in data:  # TwitchDownloader
            for c in data["comments"]:
                add(c.get("content_offset_seconds"), (c.get("commenter") or {}).get("display_name"),
                    (c.get("message") or {}).get("body"))
            return out
        if isinstance(data, list):  # chat-downloader
            for c in data:
                add(c.get("time_in_seconds"), (c.get("author") or {}).get("name"), c.get("message"))
            return out
    except json.JSONDecodeError:
        pass

    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if "t" in d:
                add(d["t"], d.get("u"), d.get("m"))
                continue
            act = d.get("replayChatItemAction")  # yt-dlp live_chat
            if act:
                try:
                    r = act["actions"][0]["addChatItemAction"]["item"]["liveChatTextMessageRenderer"]
                    msg = "".join(x.get("text") or (x.get("emoji") or {}).get("shortcuts", [""])[0]
                                  for x in r["message"]["runs"])
                    add(int(act["videoOffsetTimeMsec"]) / 1000, r.get("authorName", {}).get("simpleText"), msg)
                except (KeyError, IndexError, TypeError):
                    pass
            continue
        m = _TXT.match(line)
        if m:
            h, mi, se = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
            add(h * 3600 + mi * 60 + se, m.group(4).strip(), m.group(5))
    out.sort(key=lambda x: x["t"])
    return out


# ------------------------------------------------------------------ VODs

def download_vod_chat(url: str, video: Path, progress: Callable[[str], None] | None = None) -> int:
    """Baixa o chat de um VOD (Twitch/YouTube) e salva como sidecar. Retorna nº de mensagens."""
    try:
        from chat_downloader import ChatDownloader
    except ImportError:
        return 0
    msgs = []
    for item in ChatDownloader().get_chat(url, message_groups=["messages"]):
        t = item.get("time_in_seconds")
        if t is None or t < 0:
            continue
        msgs.append({"t": float(t), "u": (item.get("author") or {}).get("name", ""),
                     "m": item.get("message") or ""})
        if progress and len(msgs) % 2000 == 0:
            progress(f"Baixando chat… {len(msgs)} mensagens")
    return save(video, msgs) if msgs else 0

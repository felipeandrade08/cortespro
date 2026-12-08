"""Título, legenda e hashtags prontos pra cada rede (TikTok, Reels, Shorts, Facebook).

- Com a IA local (Ollama): ela lê a fala do corte e escreve no tom de cada rede.
- Sem IA: modelo próprio (gancho da fala + chamada pra comentar + crédito + hashtags do assunto).
Sempre: limites de cada plataforma respeitados, crédito ao criador da live, suas hashtags fixas.
"""
from __future__ import annotations

import json
import random
import re
import unicodedata
import urllib.request

from . import config

PLATFORMS = {
    "tiktok": {"label": "TikTok", "tags": 5, "base": ["fyp", "viral"], "caption_max": 2200},
    "reels": {"label": "Instagram Reels", "tags": 8, "base": ["reels", "viral"], "caption_max": 2200},
    "shorts": {"label": "YouTube Shorts", "tags": 3, "base": ["shorts"], "title_max": 100, "caption_max": 5000},
    "facebook": {"label": "Facebook Reels", "tags": 4, "base": ["reels"], "caption_max": 2200},
}

# assunto -> hashtags (detectado no nome do vídeo, no criador e na fala)
TOPICS = [
    (r"\bgta ?(vi|6|v|5)?\b|grand theft", ["gta", "gta6", "gtarp"]),
    (r"\bminecraft\b", ["minecraft", "minecraftbrasil"]),
    (r"\bvalorant\b", ["valorant", "valorantbr"]),
    (r"\bfortnite\b", ["fortnite", "fortnitebr"]),
    (r"\b(cs2|counter.?strike|csgo)\b", ["cs2", "counterstrike"]),
    (r"\b(lol|league of legends)\b", ["leagueoflegends", "lol"]),
    (r"\bfree ?fire\b", ["freefire", "ff"]),
    (r"\b(fifa|ea ?fc|eafc)\b", ["eafc", "fifa"]),
    (r"\broblox\b", ["roblox"]),
    (r"\bcobblemon|pokemon\b", ["pokemon", "minecraft"]),
    (r"\bpodcast|podpah|flow\b", ["podcast", "cortespodcast"]),
    (r"\bfutebol|gol|kings ?(league|cup)\b", ["futebol", "kingsleague"]),
    (r"\birl\b|viagem|viajando", ["irl", "vlog"]),
]
FALLBACK_TOPIC = ["cortes", "live"]
CTAS = ["Comenta o que você faria 👇", "Marca aquele amigo que faria isso 😂", "Você acreditaria nisso? 👀",
        "Segue pra mais cortes 🔥", "Isso foi sorte ou habilidade? 🤔"]


def _plain(t: str) -> str:
    return unicodedata.normalize("NFKD", (t or "").lower()).encode("ascii", "ignore").decode()


def _tag(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _plain(t))


def topics(*texts: str) -> list[str]:
    blob = _plain(" ".join(t for t in texts if t))
    out: list[str] = []
    for rx, tags in TOPICS:
        if re.search(rx, blob):
            out += [t for t in tags if t not in out]
    return out or list(FALLBACK_TOPIC)


def _emoji_for(text: str) -> str:
    p = _plain(text)
    if re.search(r"k{3,}|haha|rs{2,}", p):
        return "😂"
    if re.search(r"absurd|insan|brab|monstr|incrivel", p):
        return "🔥"
    if re.search(r"morr|mataram|matou", p):
        return "💀"
    if re.search(r"nao acredito|meu deus|mds|socorro", p):
        return "😱"
    return "🔥"


def _hook_from(quote: str, title: str) -> str:
    if title:
        return title.strip()
    words = re.sub(r"\s+", " ", quote or "").strip().split(" ")
    cut = words[:12]
    if len(words) > 12:  # não termina a frase pendurada ("...no GTA não", "...ele que")
        stop = {"nao", "que", "de", "do", "da", "o", "a", "e", "no", "na", "um", "uma", "pra", "com", "se", "mas", "ele", "ela", "eu", "tu", "vc"}
        while len(cut) > 6 and _plain(cut[-1]).strip(",.!?") in stop:
            cut = cut[:-1]
    h = " ".join(cut).strip(" ,.;")
    return (h[:1].upper() + h[1:]) if h else "Olha o que aconteceu na live"


def _fit(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def template(title: str, quote: str, creator: str = "", source: str = "", fixed: list[str] | None = None,
             seed: int | None = None) -> dict:
    """Textos sem IA (sempre disponível)."""
    rnd = random.Random(seed)
    hook = _hook_from(quote, title)
    emo = _emoji_for(f"{title} {quote}")
    topic = topics(source, creator, title, quote)
    fixed = [_tag(x) for x in (fixed or []) if _tag(x)]
    cred = f"🎥 Live: {creator}" if creator else ""
    cta = rnd.choice(CTAS)
    out = {}
    for pid, p in PLATFORMS.items():
        tags = []
        for t in fixed + topic + ([_tag(creator)] if creator else []) + p["base"]:
            if t and t not in tags:
                tags.append(t)
        tags = tags[: p["tags"]]
        hashtags = " ".join("#" + t for t in tags)
        if pid == "shorts":
            ttl = _fit(f"{hook} {emo}", p["title_max"] - 8) + " #shorts"
            caption = "\n".join(x for x in [f"“{_fit(quote, 300)}”" if quote else "", cred, cta, hashtags] if x)
        elif pid == "facebook":
            ttl = _fit(hook, 100)
            caption = "\n\n".join(x for x in [f"{hook} {emo}", cred, hashtags] if x)
        else:
            ttl = _fit(hook, 100)
            caption = "\n\n".join(x for x in [f"{hook} {emo}", cta, cred, hashtags] if x)
        out[pid] = {"title": ttl, "caption": _fit(caption, p["caption_max"]), "hashtags": ["#" + t for t in tags]}
    return out


SCHEMA = {"type": "object", "properties": {pid: {"type": "object", "properties": {
    "titulo": {"type": "string"}, "legenda": {"type": "string"},
    "hashtags": {"type": "array", "items": {"type": "string"}}},
    "required": ["titulo", "legenda", "hashtags"]} for pid in PLATFORMS}, "required": list(PLATFORMS)}


def with_llm(model: str, ollama: str, transcript: str, base: dict, creator: str, source: str) -> dict:
    prompt = (
        "Você é social media de um canal de cortes de lives (Brasil). Escreva os textos de postagem deste corte, "
        "em português do Brasil, no tom de cada rede. Regras: título curto e curioso (sem clickbait mentiroso, "
        "só o que acontece no vídeo); legenda com uma frase-gancho, uma chamada pra comentar e no máximo 2 emojis; "
        "hashtags sem o símbolo #, minúsculas, relevantes ao assunto (TikTok 4-5, Reels 5-8, Shorts 2-3 incluindo shorts, "
        "Facebook 3-4). Não invente nomes nem fatos que não estejam na fala.\n"
        f"Criador da live: {creator or 'desconhecido'}. Nome do vídeo original: {source or '-'}.\n"
        f"Fala do corte: \"{transcript[:1500]}\"")
    body = json.dumps({"model": model, "stream": False, "format": SCHEMA, "options": {"temperature": 0.5},
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(ollama + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.loads(json.loads(r.read())["message"]["content"])
    out = {}
    for pid, p in PLATFORMS.items():
        d = data.get(pid) or {}
        b = base[pid]
        tags = []
        for t in d.get("hashtags", []) + [x.lstrip("#") for x in b["hashtags"]]:
            t = _tag(t)
            if t and t not in tags:
                tags.append(t)
        tags = tags[: p["tags"]]
        if pid == "shorts" and "shorts" not in tags:
            tags = (tags[: p["tags"] - 1] + ["shorts"])
        title = (d.get("titulo") or b["title"]).strip()
        if pid == "shorts":
            title = _fit(title.replace("#shorts", "").strip(), p["title_max"] - 8) + " #shorts"
        cred = f"🎥 Live: {creator}" if creator else ""
        caption = "\n\n".join(x for x in [(d.get("legenda") or "").strip(), cred, " ".join("#" + t for t in tags)] if x)
        out[pid] = {"title": _fit(title, p.get("title_max", 100)), "caption": _fit(caption, p["caption_max"]),
                    "hashtags": ["#" + t for t in tags]}
    return out


def generate(title: str = "", quote: str = "", transcript: str = "", creator: str = "", source: str = "",
             use_llm: bool = True) -> dict:
    cfg = config.load()
    fixed = [t for t in re.split(r"[\s,;#]+", cfg.get("hashtags_fixas", "")) if t]
    creator = creator or cfg.get("creator_default", "")
    base = template(title, quote or transcript[:200], creator, source, fixed)
    if use_llm and transcript.strip():
        from . import curation
        model = curation.pick_model(curation.ollama_models())
        if model:
            try:
                res = with_llm(model, curation.OLLAMA, transcript, base, creator, source)
                res["_ai"] = model
                return res
            except Exception:
                pass
    return base


def copy_text(entry: dict, platform: str) -> str:
    """Texto pronto pra colar no app da rede."""
    if platform == "shorts":
        return f"{entry['title']}\n\n{entry['caption']}"
    return entry["caption"]

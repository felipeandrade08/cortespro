"""Curadoria: escolhe os melhores momentos juntando áudio + chat + O QUE FOI DITO.

Modos
- rapido:   só áudio + chat (não transcreve; segundos).
- hibrido:  transcreve só os trechos promissores (picos de áudio/chat) + amostras espalhadas pela live.
- completo: transcreve a live inteira (mais lento, não perde nada).

A fala é avaliada de dois jeitos:
- sempre: sinais de texto (risada, exclamação, pergunta, repetição, fala acelerada, palavras de hype
  e as prioridades que o usuário digitou em "o que procurar");
- se o Ollama estiver instalado: uma IA local lê a transcrição, escolhe os momentos, dá um título
  e cita a frase que justifica o corte. A frase é conferida contra a transcrição (sem invenção).
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable

import numpy as np

from . import config, highlights, transcribe

HOP = highlights.HOP
OLLAMA = "http://127.0.0.1:11434"

# ------------------------------------------------------------------ sinais de texto

LAUGH = re.compile(r"\b(?:k{3,}|(?:ha){2,}h?|(?:he){3,}|(?:rs){2,}|risos?)\b", re.I)
HYPE = re.compile(r"\b(?:caralho|crl|porra|meu deus|mds|n[aã]o acredito|olha (?:isso|isso aqui|s[oó])|mano|"
                  r"socorro|que isso|absurdo|insano|ridículo|ridiculo|gente|nossa|cara+|vamo+|bora+|"
                  r"ganhamos|ganhei|perdi|perdemos|clipa|clip|morri|morreu|toma|olha l[aá])\b", re.I)


def _plain(t: str) -> str:
    return unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()


def text_score(seg: dict, priorities: list[str]) -> tuple[float, list[str]]:
    """Nota 0..~1 de um segmento de fala + rótulos do porquê."""
    t = seg["text"]
    tags = []
    sc = 0.0
    n_l = len(LAUGH.findall(t))
    if n_l:
        sc += 0.35 + 0.1 * min(n_l, 3)
        tags.append("risada")
    n_h = len(HYPE.findall(t))
    if n_h:
        sc += 0.2 * min(n_h, 3)
        tags.append("reação forte")
    if t.count("!") or (len(t) > 8 and sum(c.isupper() for c in t) > 0.6 * sum(c.isalpha() for c in t)):
        sc += 0.2
        tags.append("exclamação")
    if "?" in t:
        sc += 0.1
    words = [w for w in re.findall(r"\w+", _plain(t)) if len(w) > 2]
    if words and len(words) - len(set(words)) >= 2:
        sc += 0.15
        tags.append("repetição")
    dur = max(0.5, seg["e"] - seg["s"])
    rate = len(seg.get("words") or t.split()) / dur
    if rate > 3.6:
        sc += 0.15
        tags.append("fala acelerada")
    pt = _plain(t)
    hits = [p for p in priorities if p and _plain(p) in pt]
    if hits:
        sc += 0.9 * len(hits)  # o usuário pediu explicitamente
        tags.append("prioridade: " + ", ".join(hits[:2]))
    return sc, tags


def text_curve(segs: list[dict], n: int, priorities: list[str]) -> tuple[np.ndarray, list]:
    curve = np.zeros(n)
    tags_at: list[list[str]] = [[] for _ in range(n)]
    for sg in segs:
        sc, tags = text_score(sg, priorities)
        a, b = int(sg["s"] / HOP), max(int(sg["s"] / HOP) + 1, int(sg["e"] / HOP))
        a, b = max(0, a), min(n, b)
        curve[a:b] = np.maximum(curve[a:b], sc)
        for i in range(a, b):
            tags_at[i] = tags_at[i] or tags
    return curve, tags_at


# ------------------------------------------------------------------ Ollama (opcional)

# Modelos sugeridos pra baixar pelo próprio CortesPro (todos leem bem português)
RECOMMENDED = [
    {"id": "gemma3:4b", "label": "Leve (Gemma 3 4B, ~3 GB)", "hint": "roda em quase todo PC, até sem placa de vídeo"},
    {"id": "gemma3:12b", "label": "Melhor (Gemma 3 12B, ~8 GB)", "hint": "recomendado com placa de vídeo de 8 GB ou mais"},
]


def ollama_status() -> dict:
    """{'running': Ollama respondendo?, 'models': modelos de texto instalados}"""
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=2) as r:
            models = [m["name"] for m in json.loads(r.read()).get("models", [])]
        # modelos de "embedding" não conversam: não servem pra escolher momentos
        return {"running": True, "models": [m for m in models if "embed" not in m.lower()]}
    except Exception:
        return {"running": False, "models": []}


def ollama_models() -> list[str]:
    return ollama_status()["models"]


def pull_model(model: str, progress: Callable[[float, str], None] | None = None) -> str:
    """Baixa um modelo pelo Ollama (o mesmo que 'ollama pull', sem precisar de terminal)."""
    progress = progress or (lambda p, m: None)
    body = json.dumps({"model": model, "stream": True}).encode()
    req = urllib.request.Request(OLLAMA + "/api/pull", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60 * 60) as r:
        for line in r:
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("error"):
                raise RuntimeError(ev["error"])
            total, done = ev.get("total"), ev.get("completed")
            if total and done:
                progress(done / total * 99, f"Baixando {model}… {done / 1e9:.1f} de {total / 1e9:.1f} GB")
            elif ev.get("status"):
                progress(0, f"{model}: {ev['status']}")
    cfg = config.load()
    cfg["llm_model"] = model
    config.save(cfg)
    progress(100, f"{model} pronto")
    return model


def pick_model(models: list[str]) -> str | None:
    want = config.load().get("llm_model")
    if want and want in models:
        return want
    for pref in ("gemma", "qwen", "llama3", "llama", "mistral"):
        for m in models:
            if pref in m.lower():
                return m
    return models[0] if models else None


SCHEMA = {
    "type": "object",
    "properties": {"momentos": {"type": "array", "items": {"type": "object", "properties": {
        "linha_inicio": {"type": "integer"}, "linha_fim": {"type": "integer"},
        "titulo": {"type": "string"}, "motivo": {"type": "string"},
        "frase_chave": {"type": "string"}, "nota": {"type": "integer"}},
        "required": ["linha_inicio", "linha_fim", "titulo", "motivo", "frase_chave", "nota"]}}},
    "required": ["momentos"],
}


def llm_block(model: str, segs: list[dict], priorities: list[str], k: int) -> list[dict]:
    """Manda um bloco de transcrição pra IA e devolve momentos validados contra o texto."""
    lines = "\n".join(f"{i}. [{int(s['s'] // 60)}:{int(s['s'] % 60):02d}] {s['text']}" for i, s in enumerate(segs))
    pri = ("Priorize: " + "; ".join(priorities) + ".\n") if priorities else ""
    prompt = (
        "Você é editor de cortes de lives para TikTok, Reels e Shorts. Abaixo está a transcrição numerada "
        "de um trecho da live. Escolha até " + str(k) + " momentos que viram bons cortes de 15 a 60 segundos: "
        "piada, reação forte, jogada, treta, história com desfecho, frase marcante. Ignore conversa morna, "
        "leitura de doação e propaganda.\n" + pri +
        "Para cada momento informe as linhas de início e fim, um título curto e chamativo em português, "
        "o motivo em uma frase e a frase_chave copiada EXATAMENTE de uma linha da transcrição. "
        "nota de 0 a 10. Se nada prestar, devolva a lista vazia.\n\nTranscrição:\n" + lines)
    body = json.dumps({"model": model, "stream": False, "format": SCHEMA, "options": {"temperature": 0.2},
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(OLLAMA + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        content = json.loads(r.read())["message"]["content"]
    out = []
    for m in json.loads(content).get("momentos", []):
        a, b = int(m.get("linha_inicio", -1)), int(m.get("linha_fim", -1))
        if not (0 <= a < len(segs)) or not (0 <= b < len(segs)):
            continue
        a, b = min(a, b), max(a, b)
        quote = m.get("frase_chave", "")
        # a frase tem que existir de verdade na transcrição (nada de IA inventando)
        best = max((SequenceMatcher(None, _plain(quote), _plain(s["text"])).ratio(), s)
                   for s in segs[a:b + 1]) if quote else (0, None)
        if best[0] < 0.55:
            continue
        out.append({"s": segs[a]["s"], "e": segs[b]["e"], "title": m.get("titulo", "")[:80],
                    "reason": m.get("motivo", "")[:160], "quote": best[1]["text"],
                    "llm": max(0, min(10, int(m.get("nota", 5)))) / 10})
    return out


# ------------------------------------------------------------------ montagem final

def _blocks(segs: list[dict], max_s: float = 420) -> list[list[dict]]:
    out, cur = [], []
    for sg in segs:
        if cur and (sg["s"] - cur[0]["s"] > max_s or sg["s"] - cur[-1]["e"] > 30):
            out.append(cur)
            cur = []
        cur.append(sg)
    if cur:
        out.append(cur)
    return out


def snap_to_sentences(start: float, end: float, segs: list[dict], clip_len: float, total: float):
    """Começa no início de uma frase e termina no fim de uma frase, perto da duração pedida."""
    if not segs:
        return start, end
    starts = [s["s"] for s in segs]
    ends = [s["e"] for s in segs]
    cand_s = [x for x in starts if start - 6 <= x <= start + 3]
    cand_e = [x for x in ends if end - 4 <= x <= end + 8]
    ns = min(cand_s, key=lambda x: abs(x - start)) if cand_s else start
    ne = min(cand_e, key=lambda x: abs(x - end)) if cand_e else end
    if ne - ns < clip_len * 0.6 or ne - ns > clip_len * 1.6:
        return start, end
    return max(0.0, ns - 0.15), min(total, ne + 0.35)


def find_moments(path: str | Path, count: int = 5, clip_len: float = 30.0, mode: str = "hibrido",
                 priorities: str = "", use_chat: bool = True, use_llm: bool = True,
                 progress: Callable[[float, str], None] | None = None) -> list[dict]:
    progress = progress or (lambda p, m: None)
    path = Path(path)
    sig = highlights.signals(path, clip_len, lambda p, m: progress(p * 0.25, m), use_chat)
    if mode == "rapido":
        picks = highlights.find_highlights(path, count, clip_len, use_chat=use_chat, sig=sig)
        progress(100, "Pronto")
        return picks

    total, n = sig.total, len(sig.db)
    pri = [p.strip() for p in re.split(r"[,;\n]", priorities or "") if p.strip()]

    # ---- quais trechos transcrever
    if mode == "completo":
        spans = [(a, min(total, a + 600)) for a in np.arange(0, total, 600)]
    else:
        # picos de áudio/chat (com folga pra pegar o contexto) + 1 amostra de 60 s a cada ~10 min,
        # pra achar momentos que só a FALA revela (história, piada sem grito)
        pre = highlights.find_highlights(path, max(count * 2, 6), clip_len, use_chat=use_chat, sig=sig)
        spans = [(p["start"] - 12, p["end"] + 12) for p in pre]
        n_samples = int(min(30, max(3, total // 600)))
        for c in np.linspace(0, total, n_samples + 2)[1:-1]:
            spans.append((c - 30, c + 30))
    spans = [(max(0, a), min(total, b)) for a, b in spans]
    try:
        segs = transcribe.windows(path, spans, lambda p, m: progress(25 + p * 0.45, m))
    except Exception as e:
        # sem internet no 1º uso (modelo do Whisper não baixou), arquivo sem áudio etc.: não trava a análise
        msg = str(e).splitlines()[0][:90] if str(e) else type(e).__name__
        progress(90, f"Não deu pra ler a fala ({msg}). Usando só áudio e chat.")
        picks = highlights.find_highlights(path, count, clip_len, use_chat=use_chat, sig=sig)
        for p in picks:
            p["why"] = (p.get("why") or "") + " · ⚠️ sem leitura da fala"
        return picks

    # ---- texto: sinais próprios + IA local
    tcurve, tags_at = text_curve(segs, n, pri)
    llm_moments: list[dict] = []
    models = ollama_models() if use_llm else []
    model = pick_model(models)
    if model and segs:
        blocks = _blocks(segs)
        for i, bl in enumerate(blocks):
            progress(70 + 25 * i / len(blocks), f"IA ({model}) lendo a live… bloco {i + 1}/{len(blocks)}")
            try:
                llm_moments += llm_block(model, bl, pri, max(2, count))
            except Exception as e:
                progress(70 + 25 * i / len(blocks), f"IA indisponível ({str(e)[:60]}), seguindo sem ela")
                break
    lcurve = np.zeros(n)
    for m in llm_moments:
        a, b = int(m["s"] / HOP), int(m["e"] / HOP) + 1
        lcurve[max(0, a):min(n, b)] = np.maximum(lcurve[max(0, a):min(n, b)], 0.5 + m["llm"])

    win = max(1, int(clip_len / HOP))
    text_sig = highlights._smooth(tcurve, win)
    text_sig = text_sig / (np.percentile(text_sig[text_sig > 0], 95) if (text_sig > 0).any() else 1)
    llm_sig = highlights._smooth(lcurve, max(1, win // 2))
    has_llm = bool(llm_moments)
    base = sig.weighted()
    score = (0.35 * base + 0.25 * np.clip(text_sig, 0, 1.5) + 0.40 * llm_sig) if has_llm \
        else (0.5 * base + 0.5 * np.clip(text_sig, 0, 1.5))
    score = score + 0.02 * sig.score  # desempate: sempre entrega a quantidade pedida, os fracos ficam no fim

    # ---- escolhe os melhores sem repetir
    picks, s = [], score.copy()
    for _ in range(count):
        c = int(np.argmax(s))
        if not np.isfinite(s[c]):
            break
        t = c * HOP
        llm_m = next((m for m in llm_moments if m["s"] - 2 <= t <= m["e"] + 2), None)
        if llm_m and (llm_m["e"] - llm_m["s"]) >= 8:
            mid = (llm_m["s"] + llm_m["e"]) / 2
            ln = min(max(llm_m["e"] - llm_m["s"] + 4, clip_len * 0.6), clip_len * 1.6)
            start = max(0.0, min(mid - ln / 2, total - ln))
            end = start + ln
        else:
            start = max(0.0, min(t - clip_len * 0.55, total - clip_len))
            end = start + clip_len
        near = [x for x in segs if x["e"] > start - 8 and x["s"] < end + 8]
        start, end = snap_to_sentences(start, end, near, clip_len, total)
        if not near:
            start, end = highlights._snap_to_pauses(sig.db, start, end, total)
        why = highlights._why(sig.db, sig.floor, sig.details, start, end, float(sig.audio[c]),
                              float(sig.chat_s[c]) if sig.chat_s is not None else None)
        tags = sorted({t for i in range(int(start / HOP), min(n, int(end / HOP))) for t in tags_at[i]})
        if tags:
            why = why + " · 🗣️ " + ", ".join(tags[:3])
        inside = [x for x in segs if x["s"] >= start - 0.5 and x["e"] <= end + 0.5]
        quote = llm_m["quote"] if llm_m else (max(inside, key=lambda x: text_score(x, pri)[0])["text"] if inside else "")
        picks.append({"start": round(start, 2), "end": round(end, 2), "score": round(float(score[c]), 3),
                      "peak": round(t, 2), "why": why, "quote": quote[:200],
                      "title": llm_m["title"] if llm_m else "", "reason": llm_m["reason"] if llm_m else "",
                      "ai": model if llm_m else None})
        a, b = max(0, int((start - clip_len * 0.5) / HOP)), min(n, int((end + clip_len * 0.5) / HOP))
        s[a:b] = -np.inf

    top = max((p["score"] for p in picks), default=1) or 1
    for i, p in enumerate(sorted(picks, key=lambda p: -p["score"])):
        p["rank"] = i + 1
        p["nota"] = max(1, int(round(100 * p["score"] / top)))
    picks.sort(key=lambda p: p["start"])
    progress(100, f"Pronto: {len(picks)} momentos" + (f" (IA: {model})" if has_llm else ""))
    return picks

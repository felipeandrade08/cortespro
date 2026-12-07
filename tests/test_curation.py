"""Curadoria por texto: Whisper simulado (falas conhecidas) + Ollama falso. Uso: python tests/test_curation.py"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
from core import config, curation, transcribe  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_cur_"))
bk = config.CONFIG_FILE.read_text() if config.CONFIG_FILE.exists() else None
config.save({**config.load(), "base_dir": str(tmp)})


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


# Roteiro da "live" (fala por tempo). Áudio é ruído constante: só o TEXTO diferencia os momentos.
FALAS = {}
for t in [x for x in range(0, 300, 4) if not any(abs(x - k) < 4 for k in (60, 64, 150, 154, 230, 234))]:
    FALAS[t] = "então pessoal vamos continuar aqui o jogo tranquilo"
FALAS[60] = "agora eu vou pegar o dragão vermelho finalmente"
FALAS[64] = "o dragão tá ali no canto do mapa"
FALAS[150] = "KKKKKKK MANO OLHA ISSO NÃO ACREDITO!"
FALAS[154] = "socorro gente que isso caralho KKKK"
FALAS[230] = "e aí ele falou que ia me pagar o almoço amanhã cedo"
FALAS[234] = "e no fim ele pagou o almoço do grupo inteiro"
calls = {"n": 0}


def fake_engine(wav, a=0.0, b=None):
    calls["n"] += 1
    out = []
    for t, txt in FALAS.items():
        if a <= t < (b or a + 1e9):
            ws = txt.split()
            out.append({"s": t - a, "e": t - a + 3.6, "text": txt,
                        "words": [{"w": w, "s": t - a + i * 0.4, "e": t - a + i * 0.4 + 0.35} for i, w in enumerate(ws)]})
    return out


transcribe._engine = fake_engine


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        self._send({"models": [{"name": "gemma3:12b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = body["messages"][0]["content"]
        lines = [l for l in prompt.splitlines() if l[:1].isdigit() and ". [" in l]
        mom = []
        for l in lines:
            i = int(l.split(".")[0])
            if "pagou o almoço" in l:
                mom.append({"linha_inicio": i - 1, "linha_fim": i, "titulo": "Ele pagou o almoço de todo mundo",
                            "motivo": "história com desfecho engraçado", "frase_chave": "e no fim ele pagou o almoço do grupo inteiro", "nota": 9})
            if "vamos continuar" in l and not mom:
                mom.append({"linha_inicio": i, "linha_fim": i, "titulo": "Inventado",
                            "motivo": "x", "frase_chave": "frase que ninguém falou na live", "nota": 10})
        self._send({"message": {"content": json.dumps({"momentos": mom})}})

    def _send(self, d):
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


try:
    v = tmp / "live.mp4"
    subprocess.run([config.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=gray:s=320x180:r=10:d=300",
                    "-f", "lavfi", "-i", "anoisesrc=a=0.05:d=300", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-shortest", str(v)], check=True)

    print("1) Sem IA: sinais de texto + prioridade digitada")
    p = curation.find_moments(v, 2, 20, "completo", priorities="dragão", use_llm=False)
    best = min(p, key=lambda x: x["rank"])
    ok(any(x["start"] <= 152 <= x["end"] for x in p), "achou a risada/reação em 150s só pelo texto")
    ok(any(x["start"] <= 62 <= x["end"] for x in p), "achou o momento da prioridade 'dragão'")
    ok(all(x["quote"] for x in p), f"cada momento cita a fala ({best['quote'][:40]}…)")
    n1 = calls["n"]
    curation.find_moments(v, 2, 20, "completo", use_llm=False)
    ok(calls["n"] == n1, "segunda análise usa o cache (não transcreve de novo)")

    print("2) Com IA local (Ollama simulado)")
    srv = HTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    curation.OLLAMA = f"http://127.0.0.1:{srv.server_port}"
    p = curation.find_moments(v, 3, 20, "completo")
    ai = [x for x in p if x.get("ai")]
    ok(any(x["start"] <= 235 <= x["end"] and x["title"] == "Ele pagou o almoço de todo mundo" for x in ai),
       "IA achou a história do almoço (sem grito nem chat) com título")
    ok(not any(x["title"] == "Inventado" for x in p), "frase inventada pela IA foi descartada")
    ok(all(x["quote"] for x in ai) and "pagou o almoço" in ai[0]["quote"], "cita a frase real da transcrição")

    print("3) Modo híbrido transcreve só parte da live")
    for f in (config.base_dir() / ".cache" / "transcricoes").glob("*.json"):
        f.unlink()
    p = curation.find_moments(v, 2, 20, "hibrido", use_llm=False)
    data = json.loads(next((config.base_dir() / ".cache" / "transcricoes").glob("*.json")).read_text())
    cov = sum(b - a for a, b in data["windows"])
    ok(len(p) == 2, f"{len(p)} momentos no modo híbrido")
    ok(cov <= 300, f"transcreveu {cov:.0f}s (em live longa transcreve só os trechos promissores)")

    print("4) Legenda e edição reaproveitam o cache")
    w = transcribe.words_for(v, 150, 158)
    ok(w and w[0]["w"].startswith("KKK") and 0 <= w[0]["s"] < 1, "palavras do corte com tempo relativo")
    transcribe.edit_words(v, 150, 158, [{"w": "KKKKK", "s": 0, "e": 0.4}, {"w": "corrigido", "s": 0.5, "e": 1}])
    w2 = transcribe.words_for(v, 150, 158)
    ok([x["w"] for x in w2] == ["KKKKK", "corrigido"], "legenda editada fica salva")
    ok(transcribe.words_for(v, 230, 238)[0]["w"] == "e", "o resto da transcrição continua intacto")
    print("\nCURADORIA OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk)
    shutil.rmtree(tmp, ignore_errors=True)

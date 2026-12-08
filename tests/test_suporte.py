"""Erros claros, relatório sem segredos e configuração automática pelo PC. Uso: python tests/test_suporte.py"""
import json, os, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("CORTESPRO_FORCE_CPU", "1")
from core import config, diagnostico, hardware, jobs  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="cortespro_sup_"))
bk = config.CONFIG_FILE.read_text(encoding="utf-8") if config.CONFIG_FILE.exists() else None


def ok(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c:
        raise SystemExit(1)


try:
    print("mensagens claras")
    cases = {
        OSError(28, "No space left on device"): "disco",
        Exception("ERROR: [youtube] abc: Sign in to confirm you're not a bot"): "YouTube bloqueou",
        Exception("ERROR: [youtube] abc: Private video. Sign in if you've been granted access"): "privado",
        Exception("<urlopen error [Errno 11001] getaddrinfo failed>"): "internet",
        RuntimeError("CUDA failed with error out of memory"): "placa de vídeo",
        PermissionError(13, "Permission denied", "C:/x.mp4"): "Windows não deixou",
        RuntimeError("moov atom not found"): "corrompido",
    }
    for e, want in cases.items():
        info = diagnostico.explain(e)
        ok(want.lower() in info["message"].lower() and info["hint"], f"{type(e).__name__}: {info['message']}")
    info = diagnostico.explain(ValueError("algo bem específico"))
    ok(info["message"] == "algo bem específico" and "relatório" in info["hint"], "erro desconhecido mantém o texto e sugere o relatório")

    print("fila de tarefas")
    def boom(progress):
        raise OSError(28, "No space left on device")
    jid = jobs.submit("render", "corte teste.mp4", boom)
    for _ in range(50):
        if jobs.JOBS[jid]["status"] == "erro":
            break
        time.sleep(0.05)
    j = jobs.JOBS[jid]
    ok(j["status"] == "erro" and j["error"] == "O disco ficou cheio." and "espaço" in j["hint"], "job com erro mostra mensagem + dica")
    ok(diagnostico.RECENT[-1]["label"] == "corte teste.mp4" and "OSError" in diagnostico.RECENT[-1]["trace"], "erro guardado pro relatório")

    print("relatório sem segredos")
    secrets = {"tok": "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw", "hook": "https://discord.com/api/webhooks/123/abcDEF-xyz",
               "ref": "1//0gAbCdEfGhIjKlMnOpQrStUvWxYz123", "topic": "cortespro-abcdefgh12"}
    cfg = config.load()
    cfg.update({"base_dir": str(tmp), "telegram": {"token": secrets["tok"], "chat_id": 999},
                "discord": {"webhook": secrets["hook"]}, "ntfy": {"topic": secrets["topic"]},
                "youtube": {"refresh_token": secrets["ref"], "client_secret": "GOCSPX-segredo"}})
    config.save(cfg)
    log = diagnostico.log_file()
    log.parent.mkdir(parents=True, exist_ok=True)
    log_bk = log.read_bytes() if log.exists() else None
    log.write_text(f"enviando pro {secrets['hook']} com {secrets['tok']} e http://192.168.0.5:8766/m/?t=SEGREDOQR\n", encoding="utf-8")
    rep = diagnostico.report()
    for k, v in secrets.items():
        ok(v not in rep, f"relatório não vaza {k}")
    ok("GOCSPX" not in rep and "SEGREDOQR" not in rep, "esconde chave do Google e token do QR")
    ok("Versão:" in rep and "O disco ficou cheio." in rep and "Fim do log" in rep, "relatório tem versão, erros e log")
    url = diagnostico.issue_url()
    ok(url.startswith("https://github.com/felipeandrade08/cortespro/issues/new?") and len(url) < 6000, "link do aviso no GitHub")
    if log_bk is None:
        log.unlink()
    else:
        log.write_bytes(log_bk)

    print("recomendação pelo PC")
    fraco = {"ram_gb": 4, "cores": 4, "vram_gb": 0, "gpu": None}
    medio = {"ram_gb": 16, "cores": 8, "vram_gb": 0, "gpu": "Intel UHD"}
    forte = {"ram_gb": 32, "cores": 12, "vram_gb": 12, "gpu": "NVIDIA RTX 4070"}
    r = hardware.recommend(fraco, cuda=False, encoder="libx264")
    ok(r["whisper_model"] == "base" and r["ollama_model"] is None and r["quality"] == "rapida" and r["tier"] == "básico", "PC fraco: leve")
    r = hardware.recommend(medio, cuda=False, encoder="h264_qsv")
    ok(r["whisper_model"] == "small" and r["ollama_model"] == "gemma3:4b" and r["quality"] == "maxima", "PC médio com Intel QuickSync")
    r = hardware.recommend(forte, cuda=True, encoder="h264_nvenc")
    ok(r["whisper_model"] == "large-v3-turbo" and r["ollama_model"] == "gemma3:12b" and r["tier"] == "forte", "PC forte NVIDIA")
    ok(all(isinstance(w, str) and w for w in r["why"]), "explica o porquê")

    hw = hardware.detect()
    ok(hw["cores"] >= 1 and hw["ram_gb"] > 0, f"detecta este PC ({hw['cores']} núcleos, {hw['ram_gb']} GB)")

    print("aplicar sozinho")
    cfg = config.load()
    for k in ("hw_aplicado", "hw_auto", "whisper_model", "quality_default", "whisper_gpu_falhou"):
        cfg.pop(k, None)
    config.save(cfg)
    hardware.auto_first_run()
    cfg = config.load()
    ok(cfg.get("hw_auto") and cfg["whisper_model"] == hardware.recommend()["whisper_model"] and cfg.get("quality_default"), "1ª vez aplica o recomendado")
    cfg = config.load()
    for k in ("hw_aplicado", "hw_auto"):
        cfg.pop(k, None)
    cfg["whisper_model"] = "medium"
    config.save(cfg)
    hardware.auto_first_run()
    ok(config.load()["whisper_model"] == "medium" and not config.load().get("hw_auto"), "respeita quem escolheu na mão")
    cfg = config.load()
    cfg.update({"hw_auto": True, "whisper_model": "large-v3-turbo"})
    config.save(cfg)
    hardware.gpu_failed()
    ok(config.load()["whisper_model"] in ("base", "small") and config.load()["whisper_gpu_falhou"], "Whisper sem CUDA volta pro modelo de CPU")
    ok(not hardware.cuda_ok(), "e não tenta a placa de novo")

    print("API")
    from fastapi.testclient import TestClient
    import app as appmod
    c = TestClient(appmod.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000), raise_server_exceptions=False)
    r = c.get("/api/hardware").json()
    ok("rec" in r and "hw" in r, "GET /api/hardware")
    r = c.get("/api/relatorio").json()
    ok("text" in r and r["errors"] and "trace" not in r["errors"][0], "GET /api/relatorio")
    r = c.post("/api/hardware/aplicar")
    ok(r.status_code == 200 and config.load().get("hw_auto"), "aplicar recomendado")
    celular = TestClient(appmod.app, base_url="http://127.0.0.1:8765", client=("192.168.0.9", 50000))
    ok(celular.post("/api/hardware/aplicar").status_code in (401, 403), "celular não muda configuração do PC")

    @appmod.app.get("/api/_teste_erro")
    def _erro():
        raise OSError(28, "No space left on device")
    r = c.get("/api/_teste_erro")
    ok(r.status_code == 500 and r.json()["detail"] == "O disco ficou cheio." and r.json()["hint"], "erro inesperado na API vira mensagem clara")
    print("SUPORTE OK ✅")
finally:
    if bk is None:
        config.CONFIG_FILE.unlink(missing_ok=True)
    else:
        config.CONFIG_FILE.write_text(bk, encoding="utf-8")

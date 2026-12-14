"""Tela de abertura nativa: aparece NA HORA em que a pessoa clica no atalho, enquanto o CortesPro carrega.

Roda num processo separado (python abertura.py <porta>) e some sozinha quando o servidor responde e a
janela do app já teve tempo de abrir. Se algo der errado aqui, o app abre normalmente (só sem a abertura).
"""
from __future__ import annotations

import math
import sys
import time
import urllib.request
from pathlib import Path

INK, HL, TXT, MUT, BAR = "#0B1617", "#F2E34B", "#E9F2EF", "#8CA7A2", "#2F5250"


def main(port: int = 8765) -> None:
    import tkinter as tk

    root = tk.Tk()
    root.overrideredirect(True)  # sem borda: só o cartão da marca
    root.attributes("-topmost", True)
    W, H = 460, 300
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{W}x{H}+{(sw - W) // 2}+{(sh - H) // 2}")
    root.configure(bg=INK)
    try:
        root.attributes("-alpha", 0.0)
    except tk.TclError:
        pass
    c = tk.Canvas(root, width=W, height=H, bg=INK, highlightthickness=1, highlightbackground="#24403F")
    c.pack()
    static = Path(__file__).resolve().parent.parent / "static" / "brand"
    try:
        img = tk.PhotoImage(file=str(static / "icone-192.png")).subsample(2, 2)
        c.create_image(W // 2, 96, image=img)
        root._img = img  # segura a referência
    except tk.TclError:
        c.create_oval(W // 2 - 40, 56, W // 2 + 40, 136, fill=HL, outline="")
    fam = ("Segoe UI Variable Display", 26, "bold") if sys.platform == "win32" else ("Helvetica", 26, "bold")
    a = c.create_text(0, 172, text="cortes", fill=TXT, font=fam, anchor="w")
    b = c.create_text(0, 172, text="pro", fill=HL, font=fam, anchor="w")
    wa = c.bbox(a)[2] - c.bbox(a)[0]
    wb = c.bbox(b)[2] - c.bbox(b)[0]
    c.coords(a, (W - wa - wb) // 2, 172)
    c.coords(b, (W - wa - wb) // 2 + wa - 2, 172)
    status = c.create_text(W // 2, 262, text="Abrindo o estúdio…", fill=MUT,
                           font=("Segoe UI", 10) if sys.platform == "win32" else ("Helvetica", 10))
    N, bw, gap = 25, 5, 5
    x0 = W // 2 - (N * (bw + gap) - gap) // 2
    bars = [c.create_rectangle(0, 0, 0, 0, fill=BAR, outline="") for _ in range(N)]

    NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t0 = time.time()
    state = {"ready_at": None, "last_ping": 0.0}
    msgs = [(5, "Carregando o motor de vídeo…"), (11, "Preparando a IA… (só demora assim na primeira vez)"),
            (30, "Quase lá…")]

    def ping() -> bool:
        try:
            with NOPROXY.open(f"http://127.0.0.1:{port}/static/brand/icone-64.png", timeout=0.4):
                return True
        except Exception:
            return False

    def tick():
        el = time.time() - t0
        try:
            root.attributes("-alpha", min(1.0, el / 0.25))
        except tk.TclError:
            pass
        k = int(el * 14)
        for i, b in enumerate(bars):
            d = abs(i - (N - 1) / 2) / ((N - 1) / 2)
            h = 6 + (22 * (1 - d) + 6) * (0.5 + 0.5 * math.sin(el * 6 + i * 0.55))
            x = x0 + i * (bw + gap)
            c.coords(b, x, 222 - h / 2, x + bw, 222 + h / 2)
            c.itemconfigure(b, fill=HL if (k % N) in (i, (i + 1) % N) else BAR)
        for s, m in msgs:
            if el > s:
                c.itemconfigure(status, text=m)
        if state["ready_at"] is None and el - state["last_ping"] > 0.35:
            state["last_ping"] = el
            if ping():
                state["ready_at"] = time.time()
                c.itemconfigure(status, text="Pronto!")
        # some 2,5 s depois do servidor responder (tempo da janela do app aparecer) ou em 2 min, no máximo
        if (state["ready_at"] and time.time() - state["ready_at"] > 2.5) or el > 120:
            root.destroy()
            return
        root.after(33, tick)

    root.after(10, tick)
    root.mainloop()


if __name__ == "__main__":
    try:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    except Exception:
        pass

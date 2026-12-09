"""Acha onde está a webcam do streamer no vídeo (detecção de rosto em vários frames)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from . import config

_CASCADE = None
_YUNET = None
YUNET_MODEL = Path(__file__).resolve().parent / "modelos" / "face_detection_yunet_2023mar.onnx"


def detect_faces(img_bgr) -> list[tuple[int, int, int, int]]:
    """Rostos (x, y, w, h) na imagem. Usa o YuNet (rede neural leve, MIT) e cai pro Haar se não der."""
    global _YUNET
    try:
        if _YUNET is None and YUNET_MODEL.exists():
            _YUNET = cv2.FaceDetectorYN.create(str(YUNET_MODEL), "", (320, 320), 0.6, 0.3, 50)
        if _YUNET is not None:
            _YUNET.setInputSize((img_bgr.shape[1], img_bgr.shape[0]))
            _, faces = _YUNET.detect(img_bgr)
            return [] if faces is None else [tuple(int(v) for v in f[:4]) for f in faces]
    except cv2.error:
        _YUNET = False  # modelo não carregou nesta máquina: usa Haar daqui pra frente
    c = _cascade()
    if c.empty():
        return []
    gray = cv2.equalizeHist(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY))
    return [tuple(map(int, d)) for d in c.detectMultiScale(gray, 1.1, 5, minSize=(24, 24))]


def _cascade():
    global _CASCADE
    if _CASCADE is None:
        _CASCADE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    return _CASCADE


def corner_box(w: int, h: int, corner: str) -> tuple[int, int, int, int]:
    """Caixa padrão da webcam (~30% da largura) quando o usuário escolhe o canto manualmente."""
    bw, bh = int(w * 0.30), int(h * 0.30)
    x = 0 if "esq" in corner else w - bw
    y = 0 if "cima" in corner else h - bh
    return x, y, bw, bh


def detect_webcam(path: str | Path, start: float = 0, end: float | None = None,
                  samples: int = 16) -> tuple[int, int, int, int] | None:
    """Retorna (x, y, w, h) da região da webcam, ou None se não achar rosto."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return None
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if end is None:
        end = config.probe(path)["duration"]
    faces = []
    for t in np.linspace(start, max(start, end - 0.5), samples):
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        scale = 640 / W
        small = cv2.resize(frame, (640, int(H * scale)))
        for (x, y, w, h) in detect_faces(small):
            if h / scale > H * 0.24:
                continue  # rosto enorme = cena de câmera em tela cheia, não é o quadradinho da webcam
            faces.append((x / scale, y / scale, w / scale, h / scale))
    cap.release()
    if len(faces) < max(2, samples // 5):
        return None

    # Agrupa pelo centro e pega o grupo mais frequente (a webcam fica parada; rostos do jogo mudam).
    arr = np.array(faces)
    centers = arr[:, :2] + arr[:, 2:] / 2
    best, best_n = None, 0
    for c in centers:
        n = np.sum(np.linalg.norm(centers - c, axis=1) < W * 0.06)
        if n > best_n:
            best, best_n = c, n
    group = arr[np.linalg.norm(centers - best, axis=1) < W * 0.06]
    x, y, w, h = np.median(group, axis=0)
    cx, cy = x + w / 2, y + h / 2

    # Expande o rosto até o tamanho típico de uma webcam (16:9 menos rosto “colado”).
    bw = min(W, w * 2.9)
    bh = min(H, bw * 9 / 16)
    bx = int(np.clip(cx - bw / 2, 0, W - bw))
    by = int(np.clip(cy - bh * 0.45, 0, H - bh))
    return bx, by, int(bw), int(bh)

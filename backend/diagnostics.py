"""Pixelmedelbild: endast diagnostik/debug, påverkar aldrig rankingen."""
import numpy as np
from PIL import Image

SIDE = 512


def pixel_mean(paths: list[str]) -> Image.Image:
    acc = np.zeros((SIDE, SIDE), dtype=np.float64)
    for p in paths:  # en bild i taget, litet minne
        acc += np.asarray(Image.open(p).convert("L").resize((SIDE, SIDE)), dtype=np.float64)
    return Image.fromarray((acc / len(paths)).round().astype(np.uint8))

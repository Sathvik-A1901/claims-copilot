"""Make a scanned-looking copy of a PDF: rasterise, tilt, blur, speckle, save as an
image-only PDF (no text layer), so extraction has to go through OCR.
"""

from __future__ import annotations

import random
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter


def scan(pdf: Path, out: Path, seed: int, dpi: int = 150) -> None:
    rng = random.Random(seed)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["pdftoppm", "-r", str(dpi), "-gray", "-png", str(pdf), f"{tmp}/p"], check=True
        )
        pages = []
        for png in sorted(Path(tmp).glob("p*.png")):
            img = Image.open(png).convert("L")
            img = img.rotate(rng.uniform(-1.5, 1.5), expand=False, fillcolor=255)
            img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.9)))
            px = img.load()
            w, h = img.size
            for _ in range(w * h // 400):
                px[rng.randrange(w), rng.randrange(h)] = rng.choice((0, 90, 200))
            pages.append(img.convert("RGB"))
    out.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=dpi)

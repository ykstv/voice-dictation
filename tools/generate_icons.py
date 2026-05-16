"""Generate menu bar icon PNGs.

Run from project root:
    .venv/bin/python tools/generate_icons.py

Produces six files in assets/:
    idle.png, idle@2x.png         (triangle, 22x22 and 44x44)
    recording.png, recording@2x.png (filled circle)
    transcribing.png, transcribing@2x.png (filled square)

Black filled shapes on transparent background. Drawn at 8x then downsampled
with LANCZOS for clean antialiased edges at small sizes.
"""
import os

from PIL import Image, ImageDraw

ASSETS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets"
)

BLACK = (0, 0, 0, 255)
TRANSPARENT = (0, 0, 0, 0)
SUPERSAMPLE = 8


def _padding(size: int) -> int:
    return max(2, size // 11)


def _new_canvas(size: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    big = Image.new("RGBA", (size * SUPERSAMPLE, size * SUPERSAMPLE), TRANSPARENT)
    return big, ImageDraw.Draw(big)


def _finalize(big: Image.Image, size: int) -> Image.Image:
    return big.resize((size, size), Image.LANCZOS)


def draw_triangle(size: int) -> Image.Image:
    big, draw = _new_canvas(size)
    s = size * SUPERSAMPLE
    pad = _padding(size) * SUPERSAMPLE
    top = (s // 2, pad)
    bottom_left = (pad, s - pad)
    bottom_right = (s - pad, s - pad)
    draw.polygon([top, bottom_left, bottom_right], fill=BLACK)
    return _finalize(big, size)


def draw_circle(size: int) -> Image.Image:
    big, draw = _new_canvas(size)
    s = size * SUPERSAMPLE
    pad = _padding(size) * SUPERSAMPLE
    draw.ellipse([pad, pad, s - pad - 1, s - pad - 1], fill=BLACK)
    return _finalize(big, size)


def draw_square(size: int) -> Image.Image:
    big, draw = _new_canvas(size)
    s = size * SUPERSAMPLE
    pad = _padding(size) * SUPERSAMPLE
    draw.rectangle([pad, pad, s - pad - 1, s - pad - 1], fill=BLACK)
    return _finalize(big, size)


SHAPES = {
    "idle": draw_triangle,
    "recording": draw_circle,
    "transcribing": draw_square,
}


def main() -> None:
    os.makedirs(ASSETS_DIR, exist_ok=True)
    for name, fn in SHAPES.items():
        for size, suffix in ((22, ""), (44, "@2x")):
            path = os.path.join(ASSETS_DIR, f"{name}{suffix}.png")
            fn(size).save(path, "PNG")
            print(f"wrote {path}")


if __name__ == "__main__":
    main()

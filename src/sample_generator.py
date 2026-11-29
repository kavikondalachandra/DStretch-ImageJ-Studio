"""Generates a synthetic archaeological pictograph sample image for immediate testing."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw


def create_sample_pictograph(width: int = 720, height: int = 480) -> Image.Image:
    """Create a realistic weathered sandstone surface with faint ochre/charcoal motifs."""
    rng = np.random.default_rng(2026)

    # Textured mineral rock background
    y_grid, x_grid = np.mgrid[0:height, 0:width]
    lighting = 1.0 - 0.18 * (x_grid / width) + 0.10 * np.sin(y_grid / 90.0)
    grain = rng.normal(0.0, 7.5, size=(height, width, 1))

    base = np.zeros((height, width, 3), dtype=np.float64)
    base[..., 0] = 158.0 * lighting
    base[..., 1] = 142.0 * lighting
    base[..., 2] = 122.0 * lighting
    base += grain

    # Faint weathered red ochre motif (intentionally subtle ~6-10 RGB units)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB")
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Sunburst + geometric motifs in faint iron oxide red
    cx, cy = 220, 230
    draw.ellipse((cx - 58, cy - 58, cx + 58, cy + 58), outline=(185, 115, 95, 34), width=8)
    for angle in np.linspace(0, 2 * np.pi, 12, endpoint=False):
        x2 = cx + int(95 * np.cos(angle))
        y2 = cy + int(95 * np.sin(angle))
        x1 = cx + int(62 * np.cos(angle))
        y1 = cy + int(62 * np.sin(angle))
        draw.line((x1, y1, x2, y2), fill=(182, 110, 92, 30), width=5)

    # Wavy ochre serpent / handprint-like lines
    pts = [(360 + i * 24, int(250 + 38 * np.sin(i * 0.7))) for i in range(12)]
    draw.line(pts, fill=(178, 108, 90, 32), width=9)

    # Faint yellow/white mineral pigment markings
    draw.polygon([(460, 110), (520, 75), (565, 130), (505, 160)], outline=(205, 196, 145, 32), width=6)
    draw.ellipse((495, 105, 528, 138), fill=(210, 200, 152, 26))

    # Faint charcoal / manganese black figure
    draw.line((130, 360, 165, 310, 200, 360), fill=(95, 92, 90, 34), width=7)
    draw.line((165, 310, 165, 405), fill=(95, 92, 90, 34), width=7)

    combined = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    return combined

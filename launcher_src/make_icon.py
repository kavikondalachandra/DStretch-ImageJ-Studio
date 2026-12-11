"""Generate a crisp multi-resolution Windows icon for DStretch x ImageJ Studio."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def build_studio_icon(out_path: Path) -> None:
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark navy backdrop matching Studio theme (#0b1120 -> #172554)
    pad = 24
    radius = 96
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(11, 17, 32, 255),
        outline=(56, 189, 248, 220),
        width=12,
    )

    # Inner subtle panel
    draw.rounded_rectangle(
        [52, 52, size - 52, size - 52],
        radius=74,
        fill=(17, 24, 39, 255),
        outline=(30, 58, 138, 180),
        width=6,
    )

    # DStretch false-color prism spectrum bars (representing decorrelation stretch)
    bar_colors = [
        (56, 189, 248, 255),   # Sky Cyan
        (34, 197, 94, 255),    # Emerald
        (249, 115, 22, 255),   # Ochre / Red-Orange
        (236, 72, 153, 255),   # Magenta
    ]
    bar_y0 = 104
    bar_h = 34
    bar_x0 = 100
    bar_w = size - 200
    gap = 12
    for idx, color in enumerate(bar_colors):
        y = bar_y0 + idx * (bar_h + gap)
        # Staggered widths for dynamic prism look
        w_offset = idx * 24
        draw.rounded_rectangle(
            [bar_x0 + w_offset // 2, y, bar_x0 + bar_w - w_offset // 2, y + bar_h],
            radius=bar_h // 2,
            fill=color,
        )

    # Bold "DS" monogram below the spectrum bars
    cx = size // 2
    cy = 368
    # Load default or truetype Segoe UI Bold if available on Windows
    font = None
    for candidate in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    ):
        if Path(candidate).exists():
            font = ImageFont.truetype(candidate, 132)
            break
    if font is None:
        font = ImageFont.load_default()

    text = "DS"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = cx - tw // 2 - bbox[0]
    ty = cy - th // 2 - bbox[1]

    # Subtle glow + crisp white text
    draw.text((tx, ty + 4), text, font=font, fill=(56, 189, 248, 90))
    draw.text((tx, ty), text, font=font, fill=(241, 245, 249, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    img.save(out_path, format="ICO", sizes=sizes)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    dest = root / "assets" / "studio_icon.ico"
    build_studio_icon(dest)
    print(f"Created icon: {dest}")

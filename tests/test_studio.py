"""Automated verification suite for DStretch x ImageJ Studio."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from dstretch_engine import (
    ALL_COLORSPACES,
    LXX_PRESETS,
    YXX_PRESETS,
    adjust_colors,
    apply_dstretch,
    auto_contrast,
    color_balance,
    compute_diagnostics,
    compute_hue_histogram,
    csmooth,
    decode_image_bytes,
    flatten_illumination,
    invert_image,
    lxx_to_rgb,
    rgb_to_lxx,
    rgb_to_yxx,
    ysmooth,
    yxx_to_rgb,
)
from imagej_bridge import (
    apply_lut,
    build_imagej_macro,
    is_imagej_available,
    list_luts,
    load_lut,
    run_imagej_macro,
)
from sample_generator import create_sample_pictograph


@pytest.fixture(scope="module")
def sample_img() -> Image.Image:
    return create_sample_pictograph(width=160, height=120)


def test_yxx_roundtrip() -> None:
    rng = np.random.default_rng(7)
    rgb = rng.uniform(10, 245, size=(24, 24, 3))
    for name, params in YXX_PRESETS.items():
        yxx = rgb_to_yxx(rgb, *params)
        back = yxx_to_rgb(yxx, *params)
        assert np.allclose(rgb, back, atol=1e-6), f"YXX roundtrip failed for {name}"


def test_lxx_roundtrip() -> None:
    rng = np.random.default_rng(11)
    rgb = rng.uniform(20, 235, size=(24, 24, 3))
    for name, params in LXX_PRESETS.items():
        lxx = rgb_to_lxx(rgb, *params)
        back = lxx_to_rgb(lxx, *params)
        assert np.allclose(rgb, back, atol=0.05), f"LXX roundtrip failed for {name}"


@pytest.mark.parametrize("colorspace", ALL_COLORSPACES)
def test_all_dstretch_colorspaces(sample_img: Image.Image, colorspace: str) -> None:
    res = apply_dstretch(sample_img, colorspace=colorspace, scale=10.0)
    assert res.image.size == sample_img.size
    assert res.image.mode == "RGB"
    assert res.transform_matrix.shape == (3, 3)
    assert np.all(np.isfinite(res.eigenvalues))


def test_dstretch_roi_correlation_and_flips(sample_img: Image.Image) -> None:
    for flip in ["No Flip", "X-Y flip", "Y-Z flip", "X-Z flip"]:
        res = apply_dstretch(
            sample_img,
            colorspace="YRE",
            scale=12.0,
            use_covariance=False,
            roi=(20, 20, 100, 90),
            rot_deg=(15.0, -10.0, 5.0),
            flip_mode=flip,
        )
        assert res.image.size == sample_img.size


def test_post_processing_utilities(sample_img: Image.Image) -> None:
    flat = flatten_illumination(sample_img, divisor=8.0)
    ac = auto_contrast(flat, clip_frac=0.01)
    cb = color_balance(ac, temp_k=5200.0, green_mul=1.05)
    hc = adjust_colors(cb, hue_shift_deg=35.0, sat_mul=1.2, light_mul=1.05, cyan_mul=0.8)
    ys = ysmooth(hc, size=3)
    cs = csmooth(ys, size=3)
    inv = invert_image(cs)
    assert inv.size == sample_img.size

    centers, hist = compute_hue_histogram(hc, bins=90)
    assert len(centers) == 90 and len(hist) == 90
    diag = compute_diagnostics(hc)
    assert diag["pixel_count"] == 160 * 120
    assert diag["corr_matrix"].shape == (3, 3)


def test_imagej_luts_and_batch_macro(sample_img: Image.Image) -> None:
    assert is_imagej_available(), "Bundled ImageJ runtime should be present"
    luts = list_luts()
    assert len(luts) >= 20
    # Test all 3 LUT encodings: 768-byte (Viridis), 800-byte NIH (Cool), text tabular (Jet)
    for lut_name in ["Viridis", "Cool", "Jet"]:
        lut = load_lut(lut_name)
        assert lut.shape == (256, 3)
        mapped = apply_lut(sample_img, lut_name, channel="Luminance")
        assert mapped.size == sample_img.size

    macro = build_imagej_macro("Unsharp Mask", {"radius": 2.0, "weight": 0.5})
    out_img, logs = run_imagej_macro(sample_img, macro, timeout_sec=30)
    assert out_img.size == sample_img.size
    assert "IMAGEJ_BATCH_COMPLETE" in logs


def test_heic_upload_decoding(tmp_path: Path, sample_img: Image.Image) -> None:
    from pillow_heif import register_heif_opener

    register_heif_opener()
    heic_path = tmp_path / "sample.HEIC"
    sample_img.save(heic_path, format="HEIF")
    raw_bytes = heic_path.read_bytes()

    for fname in ("photo.HEIC", "photo.heif", "no_extension"):
        rgb = decode_image_bytes(raw_bytes, filename=fname)
        res = apply_dstretch(rgb, colorspace="YDS", scale=10.0)
        assert res.image.size == sample_img.size

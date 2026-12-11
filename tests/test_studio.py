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


def test_scopus_publication_package_and_citations(tmp_path: Path, sample_img: Image.Image) -> None:
    import io
    import json
    import zipfile

    from publication_export import (
        JOURNAL_STYLES,
        PublicationMetadata,
        build_scopus_publication_package,
        format_references_list,
        save_publication_package_to_folder,
        select_active_citations,
    )

    cfg = {
        "ij_pre": "Subtract Background (Rolling Ball)",
        "ij_pre_params": {"rolling": 45.0, "light_bg": 0.0},
        "colorspace": "YRE",
        "scale": 12.0,
        "use_covariance": True,
        "use_roi": True,
        "roi_x1": 15,
        "roi_y1": 15,
        "roi_x2": 85,
        "roi_y2": 85,
        "boost": (1.1, 1.0, 1.0),
        "rot_deg": (0.0, 0.0, 0.0),
        "flip_mode": "No Flip",
        "map_back": True,
        "mean_offset": (0.0, 0.0, 0.0),
        "flatten_before": False,
        "flatten_after": True,
        "flatten_div": 10.0,
        "auto_contrast": True,
        "ac_frac": 0.002,
        "color_balance": False,
        "cb_temp": 6600,
        "cb_green": 1.0,
        "hue_shift": 0.0,
        "sat_mul": 1.15,
        "light_mul": 1.0,
        "cyan_mul": 1.0,
        "ysmooth": 1,
        "csmooth": 3,
        "invert": False,
        "ij_post": "Unsharp Mask",
        "ij_post_params": {"radius": 1.5, "weight": 0.5},
        "lut_name": "Viridis",
        "lut_channel": "Luminance",
        "lut_blend": 50,
        "final_blend": 100,
    }
    roi_px = (24, 18, 136, 102)
    ds_res = apply_dstretch(sample_img, colorspace="YRE", scale=12.0, roi=roi_px)

    # Verify citations include Rolling Ball (Sternberg 1983) and format in all 4 styles
    citations = select_active_citations(cfg)
    keys = {c.key for c in citations}
    assert {"gillespie1986", "alley1996", "harman2008", "harman2015", "lequellec2015", "schneider2012", "rasband2018", "sternberg1983"} <= keys
    for style in JOURNAL_STYLES:
        formatted = format_references_list(citations, style)
        assert len(formatted) == len(citations)

    meta = PublicationMetadata(
        title="Test Pictograph Decorrelation Analysis",
        figure_label="Fig. 1",
        sample_id="SPEC-01",
        site_context="Test Sandstone Panel",
        authors="K. S. Chandra",
        journal_style="Elsevier (Harvard)",
        dpi=300,
        pixel_scale_value=0.25,
        pixel_scale_unit="mm/px",
    )

    pkg = build_scopus_publication_package(
        source_name="sample_pictograph.png",
        orig_img=sample_img,
        enhanced_img=ds_res.image,
        cfg=cfg,
        ds_res=ds_res,
        roi_px=roi_px,
        meta=meta,
        include_pdf=True,
        include_tiff=True,
    )

    assert len(pkg.composite_plate_png) > 10_000
    assert len(pkg.params_df) >= 20
    assert len(pkg.telemetry_df) >= 10
    assert "10.1016/0034-4257(86)90044-1" in pkg.bibtex
    assert "10.1016/j.daach.2015.01.003" in pkg.ris
    assert "Materials and Methods" in pkg.methods_markdown
    assert "\\begin{figure*}" in pkg.latex_section
    assert "data:image/png;base64," in pkg.html_report

    with zipfile.ZipFile(io.BytesIO(pkg.zip_bytes), "r") as zf:
        names = set(zf.namelist())
        expected = {
            "images/image_original.png",
            "images/image_enhanced_output.png",
            "images/image_original.tiff",
            "images/image_enhanced_output.tiff",
            "figures/figure_composite_plate_300dpi.png",
            "figures/figure_composite_plate.pdf",
            "figures/graphical_abstract_300dpi.png",
            "figures/graphical_abstract.pdf",
            "figures/chart_rgb_histogram_300dpi.png",
            "figures/chart_hue_histogram_300dpi.png",
            "figures/chart_pca_eigenvalues_300dpi.png",
            "figures/chart_channel_comparison_300dpi.png",
            "word/manuscript_scopus_a4.docx",
            "word/highlights.docx",
            "word/graphical_abstract.docx",
            "word/author_biography.docx",
            "word/covering_letter.docx",
            "tables/parameters_ledger.csv",
            "tables/telemetry_metrics.csv",
            "tables/matrices_and_eigenvalues.csv",
            "tables/parameters_and_metrics.json",
            "manuscript/manuscript_methods_and_captions.md",
            "manuscript/manuscript_section.tex",
            "manuscript/publication_report.html",
            "bibliography/references.bib",
            "bibliography/references.ris",
            "bibliography/references_formatted.txt",
        }
        assert expected <= names
        payload = json.loads(zf.read("tables/parameters_and_metrics.json").decode("utf-8"))
        assert payload["metadata"]["sample_id"] == "SPEC-01"
        assert len(payload["citations"]) == len(citations)

    out_dir = save_publication_package_to_folder(pkg, tmp_path / "pub_out")
    assert (out_dir / "manuscript" / "publication_report.html").exists()
    assert (out_dir / "word" / "manuscript_scopus_a4.docx").exists()

    # Verify A4 page dimensions (210 x 297 mm), Heading 14pt, and Body Text 12pt across all 5 Word docs
    from docx import Document
    from docx.shared import Pt

    docx_payloads = {
        "manuscript": pkg.manuscript_docx,
        "highlights": pkg.highlights_docx,
        "graphical_abstract": pkg.graphical_abstract_docx,
        "author_biography": pkg.author_biography_docx,
        "covering_letter": pkg.covering_letter_docx,
    }
    for label, blob in docx_payloads.items():
        d = Document(io.BytesIO(blob))
        sec = d.sections[0]
        assert abs(sec.page_width.mm - 210.0) < 0.5, f"{label} width is not A4"
        assert abs(sec.page_height.mm - 297.0) < 0.5, f"{label} height is not A4"

        heading_runs = [
            r for p in d.paragraphs if p.style.name.startswith("Heading") for r in p.runs if r.text.strip()
        ]
        assert heading_runs, f"{label} missing headings"
        assert all(r.font.size == Pt(14) for r in heading_runs), f"{label} heading must be 14pt"

        body_runs = [
            r for p in d.paragraphs if not p.style.name.startswith("Heading") for r in p.runs if r.text.strip()
        ]
        assert body_runs, f"{label} missing body text"
        assert all(r.font.size == Pt(12) for r in body_runs), f"{label} body text must be 12pt"

    # Verify manuscript includes tables, embedded images, and covering letter addresses target journal
    doc_ms = Document(io.BytesIO(pkg.manuscript_docx))
    assert len(doc_ms.tables) == 3
    assert len(doc_ms.inline_shapes) == 7
    doc_cl = Document(io.BytesIO(pkg.covering_letter_docx))
    assert any("Digital Applications in Archaeology" in p.text for p in doc_cl.paragraphs)


def test_streamlit_app_renders_and_generates_scopus_package() -> None:
    from streamlit.testing.v1 import AppTest

    app_path = SRC_DIR / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=30)
    at.run()
    assert not at.exception, f"Initial Streamlit render raised: {at.exception}"

    # Trigger Scopus Publication generation button inside Tab 5
    at.button(key="pub_generate_btn").click().run()
    assert not at.exception, f"Generating Scopus package raised: {at.exception}"
    assert "pub_package" in at.session_state
    pkg = at.session_state["pub_package"]
    assert len(pkg.manuscript_docx) > 10_000

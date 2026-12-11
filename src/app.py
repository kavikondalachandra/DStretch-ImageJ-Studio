"""DStretch × ImageJ Studio — Unified Decorrelation Stretch & ImageJ Scientific Workbench."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw
import streamlit as st

from dstretch_engine import (
    ALL_COLORSPACES,
    COLORSPACE_DESCRIPTIONS,
    HEIC_SUPPORTED,
    QUICK_GALLERY_PRESETS,
    DStretchResult,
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
    ysmooth,
)
from imagej_bridge import (
    PROJECT_ROOT,
    apply_lut,
    build_imagej_macro,
    is_imagej_available,
    list_luts,
    run_imagej_macro,
)
from publication_export import (
    COLUMN_LAYOUTS,
    JOURNAL_STYLES,
    PublicationMetadata,
    PublicationPackage,
    build_scopus_publication_package,
    save_publication_package_to_folder,
)
from sample_generator import create_sample_pictograph


st.set_page_config(
    page_title="DStretch × ImageJ Studio",
    page_icon="🎨",
    layout="wide",
    initial_sidebar_state="expanded",
)


def inject_tailwind_and_styles() -> None:
    """Inject Tailwind CSS CDN plus offline-safe scientific dark UI styles."""
    st.markdown(
        """
        <script src="https://cdn.tailwindcss.com"></script>
        <style>
          .stApp {
            background: radial-gradient(circle at top right, #172554 0%, #0b1120 45%, #070b14 100%);
            color: #f1f5f9;
          }
          section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0f172a 0%, #0b1120 100%);
            border-right: 1px solid rgba(56, 189, 248, 0.18);
          }
          .studio-hero {
            background: linear-gradient(135deg, rgba(15, 23, 42, 0.92), rgba(30, 41, 59, 0.85));
            border: 1px solid rgba(56, 189, 248, 0.28);
            border-radius: 16px;
            padding: 18px 22px;
            margin-bottom: 16px;
            box-shadow: 0 10px 30px rgba(2, 6, 23, 0.55);
          }
          .studio-card {
            background: rgba(15, 23, 42, 0.78);
            border: 1px solid rgba(148, 163, 184, 0.18);
            border-radius: 12px;
            padding: 14px 16px;
          }
          .pill-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 0.75rem;
            font-weight: 600;
            padding: 4px 10px;
            border-radius: 9999px;
            border: 1px solid rgba(56, 189, 248, 0.35);
            background: rgba(14, 165, 233, 0.12);
            color: #7dd3fc;
          }
          .pill-amber {
            border-color: rgba(251, 191, 36, 0.35);
            background: rgba(245, 158, 11, 0.12);
            color: #fcd34d;
          }
          .pill-emerald {
            border-color: rgba(52, 211, 153, 0.35);
            background: rgba(16, 185, 129, 0.12);
            color: #6ee7b7;
          }
          .metric-label {
            font-size: 0.72rem;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: #94a3b8;
            font-weight: 600;
          }
          .metric-val {
            font-size: 1.25rem;
            font-weight: 700;
            color: #f8fafc;
            margin-top: 2px;
          }
          div.stButton > button {
            border-radius: 10px;
            font-weight: 600;
            border: 1px solid rgba(56, 189, 248, 0.35);
            transition: all 0.15s ease;
          }
          div.stButton > button:hover {
            border-color: #38bdf8;
            box-shadow: 0 0 14px rgba(56, 189, 248, 0.25);
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _init_session_state() -> None:
    if "source_image" not in st.session_state:
        st.session_state.source_image = create_sample_pictograph()
        st.session_state.source_name = "sample_pictograph.png"
    if "selected_cs" not in st.session_state:
        st.session_state.selected_cs = "YRE"
    if "ij_pre_cache" not in st.session_state:
        st.session_state.ij_pre_cache = {}
    if "ij_post_cache" not in st.session_state:
        st.session_state.ij_post_cache = {}
    if "macro_logs" not in st.session_state:
        st.session_state.macro_logs = ""
    if "macro_output" not in st.session_state:
        st.session_state.macro_output = None


def _draw_roi_overlay(img: Image.Image, roi: Optional[Tuple[int, int, int, int]]) -> Image.Image:
    if roi is None:
        return img
    annotated = img.copy()
    draw = ImageDraw.Draw(annotated)
    x1, y1, x2, y2 = roi
    draw.rectangle((x1, y1, x2, y2), outline=(56, 189, 248), width=max(2, min(img.size) // 180))
    return annotated


def _open_uploaded_image(uploaded_file: object) -> Image.Image:
    """Decode an uploaded image (including HEIC/HEIF/HIF) and normalize EXIF orientation."""
    if hasattr(uploaded_file, "getvalue"):
        raw_bytes = uploaded_file.getvalue()
    else:
        if hasattr(uploaded_file, "seek"):
            uploaded_file.seek(0)
        raw_bytes = uploaded_file.read()
    filename = getattr(uploaded_file, "name", "")
    return decode_image_bytes(raw_bytes, filename=filename)


def _image_to_bytes(img: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    save_img = img.convert("RGB") if fmt.upper() == "JPEG" else img
    save_img.save(buf, format=fmt.upper())
    return buf.getvalue()


def _run_pipeline(
    base_image: Image.Image,
    cfg: Dict[str, object],
    preview_max_dim: Optional[int] = None,
) -> Tuple[Image.Image, DStretchResult, Optional[Tuple[int, int, int, int]], List[str]]:
    """Run the full unified ImageJ + DStretch pipeline and return final image + telemetry."""
    logs: List[str] = []
    work = base_image.convert("RGB")
    if preview_max_dim is not None and max(work.size) > preview_max_dim:
        work = work.copy()
        work.thumbnail((preview_max_dim, preview_max_dim), Image.Resampling.LANCZOS)

    # 1. ImageJ Pre-processing (via bundled Java ImageJ -batch)
    ij_pre = cfg["ij_pre"]
    if ij_pre != "None":
        macro_body = build_imagej_macro(ij_pre, cfg["ij_pre_params"])
        cache_key = (id(base_image), work.size, ij_pre, str(cfg["ij_pre_params"]))
        if cache_key in st.session_state.ij_pre_cache:
            work = st.session_state.ij_pre_cache[cache_key]
        else:
            work, log = run_imagej_macro(work, macro_body)
            st.session_state.ij_pre_cache[cache_key] = work
            if log:
                logs.append(f"[ImageJ Pre: {ij_pre}]\n{log}")

    # Optional illumination flattening BEFORE stretch
    if cfg["flatten_before"]:
        work = flatten_illumination(work, divisor=cfg["flatten_div"])

    # Compute ROI in current working coordinates
    roi_px: Optional[Tuple[int, int, int, int]] = None
    if cfg["use_roi"]:
        w, h = work.size
        x1 = int(w * cfg["roi_x1"] / 100.0)
        y1 = int(h * cfg["roi_y1"] / 100.0)
        x2 = int(w * cfg["roi_x2"] / 100.0)
        y2 = int(h * cfg["roi_y2"] / 100.0)
        roi_px = (min(x1, x2 - 2), min(y1, y2 - 2), max(x1 + 2, x2), max(y1 + 2, y2))

    # 2. DStretch Decorrelation Stretch
    ds_res = apply_dstretch(
        work,
        colorspace=cfg["colorspace"],
        scale=cfg["scale"],
        use_covariance=cfg["use_covariance"],
        map_back=cfg["map_back"],
        roi=roi_px,
        boost=cfg["boost"],
        rot_deg=cfg["rot_deg"],
        flip_mode=cfg["flip_mode"],
        mean_offset=cfg["mean_offset"],
    )
    out = ds_res.image

    # 3. DStretch Post-processing utilities
    if cfg["flatten_after"]:
        out = flatten_illumination(out, divisor=cfg["flatten_div"])
    if cfg["ysmooth"] > 1:
        out = ysmooth(out, size=cfg["ysmooth"])
    if cfg["csmooth"] > 1:
        out = csmooth(out, size=cfg["csmooth"])
    if cfg["auto_contrast"]:
        out = auto_contrast(out, clip_frac=cfg["ac_frac"])
    if cfg["color_balance"]:
        out = color_balance(out, temp_k=cfg["cb_temp"], green_mul=cfg["cb_green"])
    if (
        cfg["hue_shift"] != 0.0
        or cfg["sat_mul"] != 1.0
        or cfg["light_mul"] != 1.0
        or cfg["cyan_mul"] != 1.0
    ):
        out = adjust_colors(
            out,
            hue_shift_deg=cfg["hue_shift"],
            sat_mul=cfg["sat_mul"],
            light_mul=cfg["light_mul"],
            cyan_mul=cfg["cyan_mul"],
        )
    if cfg["invert"]:
        out = invert_image(out)

    # 4. ImageJ Post-processing (via bundled Java ImageJ -batch)
    ij_post = cfg["ij_post"]
    if ij_post != "None":
        macro_body = build_imagej_macro(ij_post, cfg["ij_post_params"])
        out, log = run_imagej_macro(out, macro_body)
        if log:
            logs.append(f"[ImageJ Post: {ij_post}]\n{log}")

    # 5. ImageJ Native LUT Mapper
    if cfg["lut_name"] != "None":
        lut_img = apply_lut(out, cfg["lut_name"], channel=cfg["lut_channel"])
        lut_alpha = cfg["lut_blend"] / 100.0
        if lut_alpha < 1.0:
            out = Image.blend(out, lut_img, lut_alpha)
        else:
            out = lut_img

    # 6. Original <-> Enhanced Blend
    blend = cfg["final_blend"] / 100.0
    if blend < 1.0:
        orig_resized = base_image.convert("RGB").resize(out.size, Image.Resampling.LANCZOS)
        out = Image.blend(orig_resized, out, blend)

    return out, ds_res, roi_px, logs


def render_hue_histogram_chart(img: Image.Image) -> plt.Figure:
    centers, hist = compute_hue_histogram(img, bins=120)
    fig, ax = plt.subplots(figsize=(7.5, 3.0), dpi=120)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0b1120")

    # Color each bar by its actual hue angle
    colors = [plt.cm.hsv(c / 360.0) for c in centers]
    ax.bar(centers, hist, width=360.0 / len(centers), color=colors, edgecolor="none", alpha=0.92)
    ax.set_xlim(0, 360)
    ax.set_xlabel("Hue Angle (degrees)", color="#cbd5e1", fontsize=9)
    ax.set_ylabel("Saturation-Weighted Count", color="#cbd5e1", fontsize=9)
    ax.set_title("DStretch Hue Histogram", color="#f8fafc", fontsize=10, fontweight="bold")
    ax.tick_params(colors="#94a3b8", labelsize=8)
    for spine in ax.spines.values():
        spine.set_color("#334155")
    fig.tight_layout()
    return fig


def render_rgb_histogram_chart(orig: Image.Image, enh: Image.Image) -> plt.Figure:
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.0), dpi=120, sharey=False)
    fig.patch.set_facecolor("#0f172a")
    for ax, im, title in zip(axes, [orig, enh], ["Original RGB Distribution", "Enhanced RGB Distribution"]):
        ax.set_facecolor("#0b1120")
        arr = np.asarray(im.convert("RGB"))
        for idx, (col, label) in enumerate(zip(["#ef4444", "#22c55e", "#38bdf8"], ["R", "G", "B"])):
            hist, bins = np.histogram(arr[..., idx], bins=64, range=(0, 256))
            ax.plot(bins[:-1], hist, color=col, linewidth=1.6, label=label)
            ax.fill_between(bins[:-1], hist, color=col, alpha=0.14)
        ax.set_xlim(0, 255)
        ax.set_title(title, color="#f8fafc", fontsize=9.5, fontweight="bold")
        ax.tick_params(colors="#94a3b8", labelsize=8)
        ax.legend(facecolor="#0f172a", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=8)
        for spine in ax.spines.values():
            spine.set_color("#334155")
    fig.tight_layout()
    return fig


def _render_scopus_publication_tab(
    src_img: Image.Image,
    enhanced_preview: Image.Image,
    ds_res_preview: DStretchResult,
    roi_preview: Optional[Tuple[int, int, int, int]],
    cfg: Dict[str, object],
) -> None:
    """Render the Scopus-ready scientific publication builder, previews, tables, and bundle exports."""
    st.markdown("#### Scopus-Ready Publication Output Builder")
    st.caption(
        "Generates MS Word A4 submission files (Heading 14 pt / Body Text 12 pt: Main Manuscript, Highlights, "
        "Graphical Abstract, Author Biography, Covering Letter), 300/600 DPI figures & charts (PNG, TIFF, PDF), "
        "complete parameter ledger, quantitative telemetry, LaTeX, and verified BibTeX/RIS citations."
    )

    stem = Path(st.session_state.source_name).stem
    cs = str(cfg["colorspace"]).upper()

    with st.expander("Publication Metadata & Journal Formatting", expanded=True):
        c1, c2, c3 = st.columns(3)
        pub_title = c1.text_input(
            "Manuscript / Figure Title",
            value=f"Decorrelation Stretch ({cs}) and ImageJ Enhancement Analysis",
            key="pub_title",
        )
        pub_fig_label = c2.text_input("Figure Label", value="Fig. 1", key="pub_fig_label")
        pub_sample_id = c3.text_input("Sample / Specimen ID", value=stem, key="pub_sample_id")

        c4, c5, c6 = st.columns(3)
        pub_context = c4.text_input("Site / Specimen Context", value="Archaeological / Cultural Heritage Specimen", key="pub_context")
        pub_authors = c5.text_input("Author(s)", value="K. S. Chandra", key="pub_authors")
        pub_affiliation = c6.text_input("Affiliation (Optional)", value="", key="pub_affiliation")

        c7, c8, c9 = st.columns(3)
        pub_style = c7.selectbox("Citation Style", JOURNAL_STYLES, index=1, key="pub_style")
        pub_dpi = c8.select_slider("Publication DPI", options=[300, 600], value=300, key="pub_dpi")
        pub_layout = c9.selectbox("Journal Column Width", list(COLUMN_LAYOUTS.keys()), index=0, key="pub_layout")

        c10, c11, c12 = st.columns(3)
        pub_scale_val = c10.number_input("Scale Calibration (0 = off)", min_value=0.0, value=0.0, step=0.01, format="%.4f", key="pub_scale_val")
        pub_scale_unit = c11.selectbox("Calibration Unit", ["mm/px", "µm/px", "cm/px"], index=0, key="pub_scale_unit")
        use_full_res = c12.checkbox("Render Full Native Resolution", value=True, key="pub_full_res")

        c13, c14, c15 = st.columns(3)
        pub_journal = c13.text_input(
            "Target Scopus Journal (Covering Letter)",
            value="Digital Applications in Archaeology and Cultural Heritage",
            key="pub_journal",
        )
        pub_email = c14.text_input("Corresponding Email", value="kavikondalaschandra@gmail.com", key="pub_email")
        pub_orcid = c15.text_input("ORCID (Optional)", value="", key="pub_orcid")

        c16, c17 = st.columns([2, 1])
        pub_keywords = c16.text_input(
            "Keywords (semicolon-separated)",
            value="Decorrelation stretch; DStretch; ImageJ; Color space transformation; Quantitative imaging",
            key="pub_keywords",
        )
        pub_word_font = c17.selectbox("MS Word Font (A4, H14 / Text 12)", ["Times New Roman", "Arial", "Calibri"], index=0, key="pub_word_font")

        pub_bio = st.text_area(
            "Author Biography (Optional — auto-generated if left blank)",
            value="",
            height=76,
            key="pub_bio",
        )

    meta = PublicationMetadata(
        title=pub_title.strip() or "Decorrelation Stretch Analysis",
        figure_label=pub_fig_label.strip() or "Fig. 1",
        sample_id=pub_sample_id.strip() or stem,
        site_context=pub_context.strip() or "Specimen",
        authors=pub_authors.strip() or "K. S. Chandra",
        affiliation=pub_affiliation.strip(),
        journal_style=pub_style,
        dpi=int(pub_dpi),
        column_layout=pub_layout,
        pixel_scale_value=float(pub_scale_val),
        pixel_scale_unit=pub_scale_unit,
        target_journal=pub_journal.strip() or "Scopus Indexed Journal",
        corresponding_email=pub_email.strip() or "kavikondalaschandra@gmail.com",
        orcid=pub_orcid.strip(),
        keywords=pub_keywords.strip() or "Decorrelation stretch; DStretch; ImageJ",
        author_biography=pub_bio.strip(),
        word_font_family=pub_word_font,
    )

    b1, b2 = st.columns([2, 1])
    generate_clicked = b1.button(
        "Generate Scopus Publication Package",
        type="primary",
        width="stretch",
        key="pub_generate_btn",
    )
    include_vector = b2.checkbox("Include Vector PDF & Lossless TIFF", value=True, key="pub_vec_tiff")

    if generate_clicked:
        with st.spinner("Rendering high-DPI publication figures, telemetry, manuscript draft, and citations..."):
            if use_full_res:
                pub_enh, pub_ds, pub_roi, _ = _run_pipeline(src_img, cfg, preview_max_dim=None)
            else:
                pub_enh, pub_ds, pub_roi = enhanced_preview, ds_res_preview, roi_preview

            pkg = build_scopus_publication_package(
                source_name=st.session_state.source_name,
                orig_img=src_img,
                enhanced_img=pub_enh,
                cfg=cfg,
                ds_res=pub_ds,
                roi_px=pub_roi,
                meta=meta,
                include_pdf=include_vector,
                include_tiff=include_vector,
            )
            st.session_state.pub_package = pkg
            st.session_state.pub_orig_disp = src_img.convert("RGB")
            st.session_state.pub_enh_disp = pub_enh
            st.session_state.pub_roi_disp = pub_roi
            st.session_state.pub_out_stem = f"scopus_pub_{stem}_{cs}_s{int(cfg['scale'])}"
            st.success(f"Scopus publication package ready ({len(pkg.file_manifest)} files packaged at {meta.dpi} DPI)!")

    pkg: Optional[PublicationPackage] = st.session_state.get("pub_package")
    if pkg is None:
        st.info("Configure metadata above and click **Generate Scopus Publication Package** to compile figures, charts, full parameter ledger, and verified citations.")
        return

    m = pkg.metrics
    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(
        f'<div class="studio-card"><div class="metric-label">Decorrelation |r̄| (Orig → Enh)</div>'
        f'<div class="metric-val text-base">{m["mean_abs_corr_orig_rgb"]:.3f} → {m["mean_abs_corr_enh_rgb"]:.3f}</div></div>',
        unsafe_allow_html=True,
    )
    k2.markdown(
        f'<div class="studio-card"><div class="metric-label">RMS Contrast Gain</div>'
        f'<div class="metric-val text-base">{m["contrast_gain_ratio"]:.2f}×</div></div>',
        unsafe_allow_html=True,
    )
    k3.markdown(
        f'<div class="studio-card"><div class="metric-label">Mean CIE ΔE*ab</div>'
        f'<div class="metric-val text-base">{m["delta_e_mean"]:.2f} (P95: {m["delta_e_p95"]:.1f})</div></div>',
        unsafe_allow_html=True,
    )
    k4.markdown(
        f'<div class="studio-card"><div class="metric-label">Shannon Entropy (bits)</div>'
        f'<div class="metric-val text-base">{m["entropy_orig_mean"]:.2f} → {m["entropy_enh_mean"]:.2f}</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown("#### Download Publication Bundle")
    out_stem = st.session_state.get("pub_out_stem", f"scopus_pub_{stem}_{cs}")
    d1, d2, d3, d4, d5 = st.columns(5)
    d1.download_button(
        "Download Full Package (.zip)",
        data=pkg.zip_bytes,
        file_name=f"{out_stem}.zip",
        mime="application/zip",
        type="primary",
        width="stretch",
        key="pub_dl_zip",
    )
    d2.download_button(
        "HTML Dossier (Print PDF)",
        data=pkg.html_report.encode("utf-8"),
        file_name=f"{out_stem}_report.html",
        mime="text/html",
        width="stretch",
        key="pub_dl_html",
    )
    d3.download_button(
        "Composite Plate (.png)",
        data=pkg.composite_plate_png,
        file_name=f"{out_stem}_plate.png",
        mime="image/png",
        width="stretch",
        key="pub_dl_plate",
    )
    d4.download_button(
        "BibTeX (.bib)",
        data=pkg.bibtex.encode("utf-8"),
        file_name="references.bib",
        mime="application/x-bibtex",
        width="stretch",
        key="pub_dl_bib",
    )
    if d5.button("Save to exports/ Folder", width="stretch", key="pub_save_exports"):
        target_dir = PROJECT_ROOT / "exports" / out_stem
        save_publication_package_to_folder(pkg, target_dir)
        st.toast(f"Saved {len(pkg.file_manifest)} files to {target_dir}", icon="📄")

    st.markdown("#### MS Word A4 Submission Documents (Heading 14 pt · Text 12 pt)")
    docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    w1, w2, w3, w4, w5 = st.columns(5)
    w1.download_button(
        "Manuscript A4 (.docx)",
        data=pkg.manuscript_docx,
        file_name=f"{out_stem}_manuscript_a4.docx",
        mime=docx_mime,
        type="primary",
        width="stretch",
        key="pub_dl_docx_ms",
    )
    w2.download_button(
        "Highlights (.docx)",
        data=pkg.highlights_docx,
        file_name=f"{out_stem}_highlights.docx",
        mime=docx_mime,
        width="stretch",
        key="pub_dl_docx_hl",
    )
    w3.download_button(
        "Graphical Abstract (.docx)",
        data=pkg.graphical_abstract_docx,
        file_name=f"{out_stem}_graphical_abstract.docx",
        mime=docx_mime,
        width="stretch",
        key="pub_dl_docx_ga",
    )
    w4.download_button(
        "Author Biography (.docx)",
        data=pkg.author_biography_docx,
        file_name=f"{out_stem}_author_biography.docx",
        mime=docx_mime,
        width="stretch",
        key="pub_dl_docx_bio",
    )
    w5.download_button(
        "Covering Letter (.docx)",
        data=pkg.covering_letter_docx,
        file_name=f"{out_stem}_covering_letter.docx",
        mime=docx_mime,
        width="stretch",
        key="pub_dl_docx_cl",
    )

    sub_plate, sub_charts, sub_params, sub_manuscript, sub_refs = st.tabs(
        [
            "🖼️ Composite Plate & Images",
            "📈 Analytical Charts",
            "📋 All Parameters & Metrics",
            "📝 Methods, Captions & LaTeX",
            "📚 Citations (BibTeX / RIS)",
        ]
    )

    with sub_plate:
        st.image(pkg.graphical_abstract_png, caption=f"Graphical Abstract ({meta.dpi} DPI)", width="stretch")
        st.image(pkg.composite_plate_png, caption=f"{meta.figure_label}: Composite Publication Plate ({meta.dpi} DPI)", width="stretch")
        ic1, ic2 = st.columns(2)
        pub_orig = st.session_state.get("pub_orig_disp", src_img)
        pub_enh = st.session_state.get("pub_enh_disp", enhanced_preview)
        pub_roi = st.session_state.get("pub_roi_disp", roi_preview)
        ic1.image(_draw_roi_overlay(pub_orig, pub_roi), caption=f"Input Image ({pub_orig.width}×{pub_orig.height})", width="stretch")
        ic2.image(pub_enh, caption=f"Enhanced Output ({pub_enh.width}×{pub_enh.height})", width="stretch")

    with sub_charts:
        ch1, ch2 = st.columns(2)
        ch1.image(pkg.chart_rgb_png, caption="Fig. S1: Paired RGB Channel Distributions", width="stretch")
        ch2.image(pkg.chart_hue_png, caption="Fig. S2: Saturation-Weighted Hue Distribution", width="stretch")
        ch3, ch4 = st.columns(2)
        ch3.image(pkg.chart_pca_png, caption="Fig. S3: Principal Component Spectrum & 3×3 Transform Matrix", width="stretch")
        ch4.image(pkg.chart_stats_png, caption="Fig. S4: Channel Mean ± SD & Contrast Gain", width="stretch")

    with sub_params:
        st.markdown("**Table 1. Complete Processing Pipeline Parameter Ledger**")
        st.dataframe(pkg.params_df, width="stretch", hide_index=True)
        st.markdown("**Table 2. Quantitative Image Telemetry (Original vs. Enhanced)**")
        st.dataframe(
            pkg.telemetry_df.style.format({"Original": "{:.3f}", "Enhanced": "{:.3f}", "Delta (Enh - Orig)": "{:+.3f}"}),
            width="stretch",
            hide_index=True,
        )

    with sub_manuscript:
        st.markdown("**Materials, Methods & Figure Captions (Markdown)**")
        st.text_area("Copy-ready Manuscript Text", value=pkg.methods_markdown, height=280, key="pub_methods_preview")
        st.markdown("**LaTeX Manuscript Section (`manuscript_section.tex`)**")
        st.code(pkg.latex_section, language="latex")

    with sub_refs:
        st.markdown(f"**Formatted References ({meta.journal_style})**")
        for ref_line in pkg.references_formatted:
            st.markdown(f"- {ref_line}")
        rcol1, rcol2 = st.columns(2)
        with rcol1:
            st.markdown("**BibTeX (`references.bib`)**")
            st.code(pkg.bibtex, language="bibtex")
        with rcol2:
            st.markdown("**RIS (`references.ris`)**")
            st.code(pkg.ris, language="text")
            st.download_button(
                "Download RIS (.ris)",
                data=pkg.ris.encode("utf-8"),
                file_name="references.ris",
                mime="application/x-research-info-systems",
                width="stretch",
                key="pub_dl_ris",
            )


def main() -> None:
    inject_tailwind_and_styles()
    _init_session_state()

    ij_ready = is_imagej_available()
    available_luts = list_luts()

    # Hero Header
    ij_badge = (
        '<span class="pill-badge pill-emerald">● ImageJ 1.51j + JRE Active</span>'
        if ij_ready
        else '<span class="pill-badge pill-amber">○ ImageJ JRE Not Found</span>'
    )
    st.markdown(
        f"""
        <div class="studio-hero">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div class="text-xs font-semibold uppercase tracking-widest text-sky-400">
                Unified Scientific Decorrelation &amp; Bio/Geo-Imaging Suite
              </div>
              <h1 class="text-2xl font-bold text-slate-50 mt-1">
                DStretch v8.02 <span class="text-sky-400">×</span> ImageJ Studio
              </h1>
              <p class="text-sm text-slate-300 mt-1">
                Real-time Jon Harman DStretch decorrelation across 23 color spaces combined with ImageJ batch filters,
                28 native LUTs, and macro scripting.
              </p>
              <p class="text-xs text-slate-400 mt-1.5">
                Concept &amp; Design Idea: <span class="text-slate-200 font-semibold">K.S.Chandra, 2026</span>
                (<a href="mailto:kavikondalaschandra@gmail.com" class="text-sky-400 hover:underline">kavikondalaschandra@gmail.com</a>)
              </p>
            </div>
            <div class="flex flex-wrap gap-2 items-center">
              <span class="pill-badge">⚡ Vectorized Python Engine</span>
              {ij_badge}
              <span class="pill-badge pill-amber">🎨 {len(available_luts)} ImageJ LUTs</span>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Sidebar Controls
    with st.sidebar:
        st.markdown("### 1. Input Image")
        uploaded = st.file_uploader(
            "Upload Image (PNG, JPG, TIFF, BMP, WEBP, HEIC)" if HEIC_SUPPORTED else "Upload Image (PNG, JPG, TIFF, BMP, WEBP)",
            type=None,
            help="Accepts PNG, JPG/JPEG, TIFF, BMP, WEBP, and HEIC/HEIF/HIF images.",
        )
        if uploaded is not None:
            file_sig = (uploaded.name, uploaded.size)
            if st.session_state.get("last_upload_sig") != file_sig:
                try:
                    img = _open_uploaded_image(uploaded)
                    st.session_state.source_image = img
                    st.session_state.source_name = uploaded.name
                    st.session_state.last_upload_sig = file_sig
                    st.session_state.ij_pre_cache.clear()
                except Exception as exc:
                    st.error(f"Could not decode `{uploaded.name}`: {exc}")

        if st.button("Load Sample Pictograph", width="stretch"):
            st.session_state.source_image = create_sample_pictograph()
            st.session_state.source_name = "sample_pictograph.png"
            st.session_state.last_upload_sig = None
            st.session_state.ij_pre_cache.clear()

        src_img: Image.Image = st.session_state.source_image
        st.caption(f"Active: `{st.session_state.source_name}` ({src_img.width}×{src_img.height}px)")

        st.markdown("---")
        st.markdown("### 2. ImageJ Pre-Processing")
        ij_pre = st.selectbox(
            "Pre-Filter (via Java ImageJ)",
            [
                "None",
                "Subtract Background (Rolling Ball)",
                "Gaussian Blur",
                "Median Filter",
                "Despeckle",
                "Enhance Contrast (Normalize)",
                "Enhance Contrast (Equalize)",
            ],
            index=0,
            disabled=not ij_ready,
        )
        ij_pre_params: Dict[str, float] = {}
        if ij_pre == "Gaussian Blur":
            ij_pre_params["sigma"] = st.slider("Pre Blur Sigma", 0.5, 10.0, 1.5, 0.5)
        elif ij_pre == "Median Filter":
            ij_pre_params["radius"] = st.slider("Pre Median Radius", 1.0, 10.0, 2.0, 0.5)
        elif ij_pre == "Subtract Background (Rolling Ball)":
            ij_pre_params["rolling"] = st.slider("Rolling Ball Radius", 5.0, 150.0, 50.0, 5.0)
            ij_pre_params["light_bg"] = 1.0 if st.checkbox("Light Background", value=False) else 0.0
        elif "Enhance Contrast" in ij_pre:
            ij_pre_params["saturated"] = st.slider("Saturated Pixels %", 0.05, 5.0, 0.35, 0.05)

        st.markdown("---")
        st.markdown("### 3. DStretch Decorrelation")
        cs_index = ALL_COLORSPACES.index(st.session_state.selected_cs) if st.session_state.selected_cs in ALL_COLORSPACES else 0
        colorspace = st.selectbox(
            "Color Space / Preset",
            ALL_COLORSPACES,
            index=cs_index,
            help="Y-spaces use YUV-like transforms; L-spaces use CIE L*a*b* transforms.",
        )
        st.session_state.selected_cs = colorspace
        st.caption(COLORSPACE_DESCRIPTIONS.get(colorspace, ""))

        scale = st.slider("Stretch Scale", 1.0, 40.0, 10.0, 0.5)
        matrix_basis = st.radio("Matrix Basis", ["Covariance", "Correlation"], horizontal=True)

        use_roi = st.checkbox("Sample Covariance from ROI", value=False)
        roi_x1, roi_y1, roi_x2, roi_y2 = 20, 20, 80, 80
        if use_roi:
            c1, c2 = st.columns(2)
            roi_x1 = c1.slider("ROI X1 %", 0, 90, 20)
            roi_x2 = c2.slider("ROI X2 %", roi_x1 + 5, 100, max(roi_x1 + 10, 80))
            roi_y1 = c1.slider("ROI Y1 %", 0, 90, 20)
            roi_y2 = c2.slider("ROI Y2 %", roi_y1 + 5, 100, max(roi_y1 + 10, 80))

        with st.expander("Expert Boost & Axis Rotations"):
            b1 = st.slider("Boost Axis 1", 0.2, 3.0, 1.0, 0.1)
            b2 = st.slider("Boost Axis 2", 0.2, 3.0, 1.0, 0.1)
            b3 = st.slider("Boost Axis 3", 0.2, 3.0, 1.0, 0.1)
            rx = st.slider("X Rot (°)", -180.0, 180.0, 0.0, 5.0)
            ry = st.slider("Y Rot (°)", -180.0, 180.0, 0.0, 5.0)
            rz = st.slider("Z Rot (°)", -180.0, 180.0, 0.0, 5.0)
            flip_mode = st.selectbox("Axis Flip", ["No Flip", "X-Y flip", "Y-Z flip", "X-Z flip"])
            map_back = st.checkbox("Map Back (V S Vᵀ)", value=True)
            mo_0 = st.slider("Mean Offset Ch 0", -50.0, 50.0, 0.0, 1.0)
            mo_1 = st.slider("Mean Offset Ch 1", -50.0, 50.0, 0.0, 1.0)
            mo_2 = st.slider("Mean Offset Ch 2", -50.0, 50.0, 0.0, 1.0)

        st.markdown("---")
        st.markdown("### 4. DStretch Adjustments")
        flatten_mode = st.selectbox("Flatten Illumination", ["Off", "Before Stretch", "After Stretch"])
        flatten_div = 10.0
        if flatten_mode != "Off":
            flatten_div = st.slider("Flatten Divisor", 2.0, 30.0, 10.0, 1.0)

        auto_c = st.checkbox("Auto Contrast", value=False)
        ac_frac = st.slider("Clip Fraction", 0.0005, 0.05, 0.001, 0.0005, format="%.4f") if auto_c else 0.001

        cb_on = st.checkbox("Color Balance", value=False)
        cb_temp = st.slider("Color Temp (K)", 2500, 11000, 6600, 100) if cb_on else 6600
        cb_green = st.slider("Green Multiplier", 0.5, 1.5, 1.0, 0.05) if cb_on else 1.0

        with st.expander("Hue Shift, HSL & Smoothing"):
            hue_shift = st.slider("Hue Shift (°)", -180.0, 180.0, 0.0, 5.0)
            sat_mul = st.slider("Saturation ×", 0.0, 2.5, 1.0, 0.05)
            light_mul = st.slider("Lightness ×", 0.3, 2.0, 1.0, 0.05)
            cyan_mul = st.slider("Cyan ×", 0.0, 2.0, 1.0, 0.05)
            ysmooth_sz = st.slider("YSmooth (Luma Kernel)", 1, 11, 1, 2)
            csmooth_sz = st.slider("CSmooth (Chroma Kernel)", 1, 15, 1, 2)
            invert_out = st.checkbox("Invert Output", value=False)

        st.markdown("---")
        st.markdown("### 5. ImageJ Post-Filter & LUT")
        ij_post = st.selectbox(
            "Post-Filter (via Java ImageJ)",
            ["None", "Unsharp Mask", "Sharpen", "Find Edges", "Smooth", "Gaussian Blur", "Median Filter"],
            index=0,
            disabled=not ij_ready,
        )
        ij_post_params: Dict[str, float] = {}
        if ij_post == "Unsharp Mask":
            ij_post_params["radius"] = st.slider("Unsharp Radius", 0.5, 10.0, 2.0, 0.5)
            ij_post_params["weight"] = st.slider("Mask Weight", 0.1, 0.9, 0.6, 0.05)
        elif ij_post == "Gaussian Blur":
            ij_post_params["sigma"] = st.slider("Post Blur Sigma", 0.5, 10.0, 1.5, 0.5)
        elif ij_post == "Median Filter":
            ij_post_params["radius"] = st.slider("Post Median Radius", 1.0, 10.0, 2.0, 0.5)

        lut_name = st.selectbox("ImageJ LUT Overlay", ["None"] + available_luts, index=0)
        lut_channel = "Luminance"
        lut_blend = 100
        if lut_name != "None":
            lut_channel = st.selectbox("LUT Source Channel", ["Luminance", "Red", "Green", "Blue"])
            lut_blend = st.slider("LUT Opacity %", 10, 100, 85, 5)

        final_blend = st.slider("Original ↔ Enhanced Blend %", 0, 100, 100, 5)
        preview_res = st.select_slider(
            "Interactive Preview Max Width",
            options=[600, 900, 1200, 1800, 4096],
            value=1200,
        )

    cfg: Dict[str, object] = {
        "ij_pre": ij_pre,
        "ij_pre_params": ij_pre_params,
        "colorspace": colorspace,
        "scale": scale,
        "use_covariance": matrix_basis == "Covariance",
        "use_roi": use_roi,
        "roi_x1": roi_x1,
        "roi_y1": roi_y1,
        "roi_x2": roi_x2,
        "roi_y2": roi_y2,
        "boost": (b1, b2, b3),
        "rot_deg": (rx, ry, rz),
        "flip_mode": flip_mode,
        "map_back": map_back,
        "mean_offset": (mo_0, mo_1, mo_2),
        "flatten_before": flatten_mode == "Before Stretch",
        "flatten_after": flatten_mode == "After Stretch",
        "flatten_div": flatten_div,
        "auto_contrast": auto_c,
        "ac_frac": ac_frac,
        "color_balance": cb_on,
        "cb_temp": cb_temp,
        "cb_green": cb_green,
        "hue_shift": hue_shift,
        "sat_mul": sat_mul,
        "light_mul": light_mul,
        "cyan_mul": cyan_mul,
        "ysmooth": ysmooth_sz,
        "csmooth": csmooth_sz,
        "invert": invert_out,
        "ij_post": ij_post,
        "ij_post_params": ij_post_params,
        "lut_name": lut_name,
        "lut_channel": lut_channel,
        "lut_blend": lut_blend,
        "final_blend": final_blend,
    }

    # Execute pipeline for interactive preview
    try:
        enhanced_preview, ds_res, roi_px, ij_logs = _run_pipeline(src_img, cfg, preview_max_dim=preview_res)
    except Exception as exc:
        st.error(f"Pipeline error: {exc}")
        return

    # Active Pipeline Summary Bar
    st.markdown(
        f'<div class="studio-card text-xs text-slate-300 mb-3">'
        f'Active Pipeline: <span class="text-sky-300 font-semibold">{colorspace}</span> '
        f'· Scale <span class="text-sky-300 font-semibold">{scale:.1f}</span> '
        f'· Pre: <span class="text-amber-300">{ij_pre}</span> '
        f'· Post: <span class="text-amber-300">{ij_post}</span> '
        f'· LUT: <span class="text-emerald-300">{lut_name}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    tab_workbench, tab_gallery, tab_diag, tab_macro_batch, tab_scopus = st.tabs(
        [
            "🎨 Studio Workbench",
            "🧩 Preset Explorer (Browse 16)",
            "📊 Hue Histogram & ImageJ Stats",
            "⚙️ ImageJ Macro & Batch",
            "📄 Scopus Publication",
        ]
    )

    # TAB 1: WORKBENCH
    with tab_workbench:
        view_mode = st.radio(
            "Comparison View",
            ["Side-by-Side", "Interactive Wipe / Overlay", "Enhanced Only"],
            horizontal=True,
        )
        orig_disp = src_img.resize(enhanced_preview.size, Image.Resampling.LANCZOS)
        orig_with_roi = _draw_roi_overlay(orig_disp, roi_px)

        if view_mode == "Side-by-Side":
            col_l, col_r = st.columns(2)
            col_l.image(orig_with_roi, caption="Original (with ROI if active)", width="stretch")
            col_r.image(enhanced_preview, caption=f"DStretch ({colorspace}) + ImageJ Pipeline", width="stretch")
        elif view_mode == "Interactive Wipe / Overlay":
            split_pct = st.slider("Split Position % (Left = Original, Right = Enhanced)", 0, 100, 50)
            split_x = int(enhanced_preview.width * split_pct / 100.0)
            arr_o = np.asarray(orig_with_roi).copy()
            arr_e = np.asarray(enhanced_preview)
            combined = arr_e.copy()
            if split_x > 0:
                combined[:, :split_x, :] = arr_o[:, :split_x, :]
            if 0 < split_x < enhanced_preview.width - 2:
                combined[:, split_x : split_x + 2, :] = [56, 189, 248]
            st.image(combined, caption=f"Split Comparison ({split_pct}% Original | {100 - split_pct}% Enhanced)", width="stretch")
        else:
            st.image(enhanced_preview, caption=f"DStretch ({colorspace}) Output", width="stretch")

        # Telemetry & Export Row
        m1, m2, m3, m4 = st.columns(4)
        m1.markdown(
            f'<div class="studio-card"><div class="metric-label">Resolution</div>'
            f'<div class="metric-val">{src_img.width} × {src_img.height}</div></div>',
            unsafe_allow_html=True,
        )
        m2.markdown(
            f'<div class="studio-card"><div class="metric-label">Effective cscale</div>'
            f'<div class="metric-val">{ds_res.scale_effective:.2f}</div></div>',
            unsafe_allow_html=True,
        )
        m3.markdown(
            f'<div class="studio-card"><div class="metric-label">Eigenvalues (λ₁, λ₂, λ₃)</div>'
            f'<div class="metric-val text-base">{ds_res.eigenvalues[0]:.1f} / {ds_res.eigenvalues[1]:.1f} / {ds_res.eigenvalues[2]:.1f}</div></div>',
            unsafe_allow_html=True,
        )
        m4.markdown(
            f'<div class="studio-card"><div class="metric-label">Active Engine</div>'
            f'<div class="metric-val text-base text-sky-300">DStretch + ImageJ</div></div>',
            unsafe_allow_html=True,
        )

        st.markdown("#### Full-Resolution Export")
        ex1, ex2, ex3, ex4 = st.columns(4)
        stem = Path(st.session_state.source_name).stem
        out_name_base = f"{stem}_{colorspace}_s{int(scale)}"

        if ex1.button("Prepare Full-Res Exports", width="stretch"):
            with st.spinner("Rendering full-resolution output..."):
                full_out, _, _, _ = _run_pipeline(src_img, cfg, preview_max_dim=None)
                st.session_state.full_res_img = full_out
                st.success(f"Full-resolution {full_out.width}×{full_out.height} ready!")

        export_target = st.session_state.get("full_res_img", enhanced_preview)
        ex2.download_button(
            "Download PNG",
            data=_image_to_bytes(export_target, "PNG"),
            file_name=f"{out_name_base}.png",
            mime="image/png",
            width="stretch",
        )
        ex3.download_button(
            "Download TIFF",
            data=_image_to_bytes(export_target, "TIFF"),
            file_name=f"{out_name_base}.tiff",
            mime="image/tiff",
            width="stretch",
        )
        if ex4.button("Save to exports/ Folder", width="stretch", key="wb_save_exports"):
            export_dir = PROJECT_ROOT / "exports"
            export_dir.mkdir(parents=True, exist_ok=True)
            save_path = export_dir / f"{out_name_base}.png"
            export_target.save(save_path, format="PNG")
            st.toast(f"Saved to {save_path}", icon="💾")

        if ij_logs:
            with st.expander("ImageJ Execution Log"):
                st.code("\n\n".join(ij_logs), language="text")

    # TAB 2: PRESET EXPLORER
    with tab_gallery:
        st.markdown("Compare 16 classic DStretch color spaces at a glance and switch with one click.")
        thumb_src = src_img.copy()
        thumb_src.thumbnail((360, 360), Image.Resampling.LANCZOS)

        if st.button("Generate / Refresh 16-Preset Grid", type="primary"):
            st.session_state.gallery_cache_key = None

        cols = st.columns(4)
        for idx, cs_name in enumerate(QUICK_GALLERY_PRESETS):
            res = apply_dstretch(
                thumb_src,
                colorspace=cs_name,
                scale=scale,
                use_covariance=(matrix_basis == "Covariance"),
            )
            cell = cols[idx % 4]
            cell.image(res.image, caption=f"{cs_name}", width="stretch")
            if cell.button(f"Use {cs_name}", key=f"use_{cs_name}", width="stretch"):
                st.session_state.selected_cs = cs_name
                st.rerun()

    # TAB 3: HUE HISTOGRAM & DIAGNOSTICS
    with tab_diag:
        d1, d2 = st.columns(2)
        with d1:
            st.pyplot(render_hue_histogram_chart(enhanced_preview), width="stretch")
        with d2:
            st.pyplot(render_rgb_histogram_chart(orig_disp, enhanced_preview), width="stretch")

        stats_orig = compute_diagnostics(orig_disp, roi=roi_px)
        stats_enh = compute_diagnostics(enhanced_preview, roi=roi_px)

        st.markdown("#### ImageJ-Style Channel Telemetry")
        df_stats = pd.DataFrame(
            {
                "Metric": ["Red Mean", "Green Mean", "Blue Mean", "Red StdDev", "Green StdDev", "Blue StdDev", "Luminance Mean", "Luminance StdDev"],
                "Original": [
                    stats_orig["rgb_mean"][0], stats_orig["rgb_mean"][1], stats_orig["rgb_mean"][2],
                    stats_orig["rgb_std"][0], stats_orig["rgb_std"][1], stats_orig["rgb_std"][2],
                    stats_orig["lum_mean"], stats_orig["lum_std"],
                ],
                "Enhanced": [
                    stats_enh["rgb_mean"][0], stats_enh["rgb_mean"][1], stats_enh["rgb_mean"][2],
                    stats_enh["rgb_std"][0], stats_enh["rgb_std"][1], stats_enh["rgb_std"][2],
                    stats_enh["lum_mean"], stats_enh["lum_std"],
                ],
            }
        )
        st.dataframe(df_stats.style.format({"Original": "{:.2f}", "Enhanced": "{:.2f}"}), width="stretch")

        mc1, mc2 = st.columns(2)
        with mc1:
            st.markdown("**DStretch 3×3 Transform Matrix**")
            st.dataframe(pd.DataFrame(ds_res.transform_matrix, columns=["Ch0", "Ch1", "Ch2"], index=["Out0", "Out1", "Out2"]).style.format("{:.4f}"), width="stretch")
        with mc2:
            st.markdown("**Input Color-Space Correlation Matrix**")
            st.dataframe(pd.DataFrame(ds_res.correlation, columns=["Ch0", "Ch1", "Ch2"], index=["Ch0", "Ch1", "Ch2"]).style.format("{:.4f}"), width="stretch")

    # TAB 4: IMAGEJ MACRO CONSOLE & BATCH PROCESSOR
    with tab_macro_batch:
        mcol, bcol = st.columns([1, 1])
        with mcol:
            st.markdown("#### Live ImageJ Macro Runner (`ij.jar -batch`)")
            default_macro = 'run("Unsharp Mask...", "radius=2 mask=0.60");\nrun("Enhance Contrast...", "saturated=0.35 normalize");'
            macro_text = st.text_area("ImageJ Macro Code (.ijm)", value=default_macro, height=150)
            target_choice = st.radio("Run Macro On", ["Enhanced Image", "Original Image"], horizontal=True)
            if st.button("Run ImageJ Macro", disabled=not ij_ready, width="stretch"):
                target_img = enhanced_preview if target_choice == "Enhanced Image" else orig_disp
                with st.spinner("Executing macro in bundled ImageJ 1.51j..."):
                    try:
                        m_out, m_log = run_imagej_macro(target_img, macro_text)
                        st.session_state.macro_output = m_out
                        st.session_state.macro_logs = m_log or "Macro completed with exit code 0."
                    except Exception as exc:
                        st.error(f"Macro failed: {exc}")

            if st.session_state.macro_output is not None:
                st.image(st.session_state.macro_output, caption="Macro Output", width="stretch")
                st.download_button(
                    "Download Macro Output PNG",
                    data=_image_to_bytes(st.session_state.macro_output, "PNG"),
                    file_name=f"{Path(st.session_state.source_name).stem}_macro.png",
                    mime="image/png",
                    width="stretch",
                )
            if st.session_state.macro_logs:
                st.code(st.session_state.macro_logs, language="text")

        with bcol:
            st.markdown("#### Batch Processor (DStretch + ImageJ)")
            batch_files = st.file_uploader(
                "Upload Multiple Images for Batch Processing (PNG, JPG, TIFF, BMP, WEBP, HEIC)",
                type=None,
                accept_multiple_files=True,
                key="batch_uploader",
            )
            batch_presets = st.multiselect(
                "Presets to Generate per Image",
                ALL_COLORSPACES,
                default=[colorspace],
            )
            if st.button("Run Batch Pipeline", type="primary", disabled=not batch_files or not batch_presets, width="stretch"):
                zip_buf = io.BytesIO()
                progress = st.progress(0.0)
                total = len(batch_files) * len(batch_presets)
                done = 0
                with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for bf in batch_files:
                        b_img = _open_uploaded_image(bf)
                        b_stem = Path(bf.name).stem
                        for b_cs in batch_presets:
                            b_cfg = dict(cfg)
                            b_cfg["colorspace"] = b_cs
                            out_b, _, _, _ = _run_pipeline(b_img, b_cfg, preview_max_dim=None)
                            zf.writestr(f"{b_stem}_{b_cs}.png", _image_to_bytes(out_b, "PNG"))
                            done += 1
                            progress.progress(done / total)
                st.session_state.batch_zip = zip_buf.getvalue()
                st.success(f"Batch complete: {done} output image(s) packaged!")

            if "batch_zip" in st.session_state:
                st.download_button(
                    "Download Batch Results (.zip)",
                    data=st.session_state.batch_zip,
                    file_name="dstretch_imagej_batch.zip",
                    mime="application/zip",
                    width="stretch",
                )

    # TAB 5: SCOPUS READY PUBLICATION OUTPUT
    with tab_scopus:
        _render_scopus_publication_tab(src_img, enhanced_preview, ds_res, roi_px, cfg)

    st.markdown(
        """
        <div class="studio-card mt-6 text-xs text-slate-400">
          <div class="flex flex-wrap justify-between gap-3">
            <div>
              <span class="text-slate-200 font-semibold">Concept &amp; Design Idea:</span>
              K.S.Chandra, 2026 ·
              <a href="mailto:kavikondalaschandra@gmail.com" class="text-sky-400 hover:underline">kavikondalaschandra@gmail.com</a>
            </div>
            <div>
              <span class="text-slate-200 font-semibold">Original Software Citations:</span>
              DStretch v8.02 by <span class="text-slate-200">Jon Harman</span> (www.DStretch.com) ·
              ImageJ 1.51j8 by <span class="text-slate-200">Wayne Rasband</span>, National Institutes of Health, USA (http://imagej.nih.gov/ij)
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()

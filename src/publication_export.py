"""Scopus-ready scientific publication export engine for DStretch × ImageJ Studio.

Generates high-resolution (300/600 DPI) journal-formatted figures, composite
multi-panel plates, complete pipeline parameter ledgers, quantitative image
telemetry, Materials & Methods drafts, LaTeX tables, BibTeX/RIS bibliographies,
and self-contained printable HTML reports.
"""

from __future__ import annotations

import base64
import csv
import datetime as dt
from dataclasses import asdict, dataclass
import html as html_lib
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np
import pandas as pd
from PIL import Image

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, Pt, RGBColor

from dstretch_engine import (
    COLORSPACE_DESCRIPTIONS,
    FIXED_MATRICES,
    LXX_PRESETS,
    YXX_PRESETS,
    DStretchResult,
    _srgb_to_linear,
    _xyz_f,
    compute_diagnostics,
    compute_hue_histogram,
)
from imagej_bridge import build_imagej_macro, load_lut


JOURNAL_STYLES = [
    "APA 7th",
    "Elsevier (Harvard)",
    "IEEE",
    "Nature (Numbered)",
]

COLUMN_LAYOUTS: Dict[str, float] = {
    "Double-Column (180 mm / 7.09 in)": 7.09,
    "Single-Column (90 mm / 3.54 in)": 3.54,
    "Wide Plate (240 mm / 9.45 in)": 9.45,
}


@dataclass
class PublicationMetadata:
    """User-configurable metadata for Scopus-indexed manuscript exports."""

    title: str = "Decorrelation Stretch and Multi-Stage Image Enhancement Analysis"
    figure_label: str = "Fig. 1"
    sample_id: str = "Sample-01"
    site_context: str = "Laboratory / Field Specimen"
    authors: str = "K. S. Chandra"
    affiliation: str = ""
    journal_style: str = "Elsevier (Harvard)"
    dpi: int = 300
    column_layout: str = "Double-Column (180 mm / 7.09 in)"
    pixel_scale_value: float = 0.0
    pixel_scale_unit: str = "mm/px"
    notes: str = ""
    target_journal: str = "Digital Applications in Archaeology and Cultural Heritage"
    corresponding_email: str = "kavikondalaschandra@gmail.com"
    orcid: str = ""
    keywords: str = "Decorrelation stretch; DStretch; ImageJ; Color space transformation; Quantitative imaging"
    author_biography: str = ""
    word_font_family: str = "Times New Roman"


@dataclass(frozen=True)
class CitationEntry:
    """Verified bibliographic record for BibTeX, RIS, and formatted reference lists."""

    key: str
    entry_type: str
    authors_apa: str
    authors_bibtex: str
    authors_list: Tuple[str, ...]
    year: str
    title: str
    venue: str
    volume: str = ""
    issue: str = ""
    pages: str = ""
    doi: str = ""
    url: str = ""
    publisher: str = ""
    note: str = ""


VERIFIED_CITATIONS: Dict[str, CitationEntry] = {
    "gillespie1986": CitationEntry(
        key="gillespie1986",
        entry_type="article",
        authors_apa="Gillespie, A. R., Kahle, A. B., & Walker, R. E.",
        authors_bibtex="Gillespie, Alan R. and Kahle, Anne B. and Walker, Richard E.",
        authors_list=("Gillespie, A. R.", "Kahle, A. B.", "Walker, R. E."),
        year="1986",
        title="Color enhancement of highly correlated images. I. Decorrelation and HSI contrast stretches",
        venue="Remote Sensing of Environment",
        volume="20",
        issue="3",
        pages="209-235",
        doi="10.1016/0034-4257(86)90044-1",
        url="https://doi.org/10.1016/0034-4257(86)90044-1",
    ),
    "alley1996": CitationEntry(
        key="alley1996",
        entry_type="techreport",
        authors_apa="Alley, R. E.",
        authors_bibtex="Alley, Ronald E.",
        authors_list=("Alley, R. E.",),
        year="1996",
        title="Algorithm Theoretical Basis Document for Decorrelation Stretch (Version 2.2)",
        venue="Jet Propulsion Laboratory, California Institute of Technology",
        publisher="NASA Jet Propulsion Laboratory, Pasadena, CA",
        note="EOS/ASTER Algorithm Theoretical Basis Document",
    ),
    "harman2008": CitationEntry(
        key="harman2008",
        entry_type="inproceedings",
        authors_apa="Harman, J.",
        authors_bibtex="Harman, Jon",
        authors_list=("Harman, J.",),
        year="2008",
        title="Using Decorrelation Stretch to Enhance Rock Art Images",
        venue="American Rock Art Research Association (ARARA) Annual Meeting (2005; updated 2008)",
        url="https://www.dstretch.com/",
    ),
    "harman2015": CitationEntry(
        key="harman2015",
        entry_type="software",
        authors_apa="Harman, J.",
        authors_bibtex="Harman, Jon",
        authors_list=("Harman, J.",),
        year="2015",
        title="DStretch (Version 8.02) [ImageJ plugin]",
        venue="DStretch.com",
        url="https://www.dstretch.com/",
    ),
    "lequellec2015": CitationEntry(
        key="lequellec2015",
        entry_type="article",
        authors_apa="Le Quellec, J.-L., Duquesnoy, F., & Defrasne, C.",
        authors_bibtex="Le Quellec, Jean-Lo{\\\"i}c and Duquesnoy, Fr{\\'e}d{\\'e}rique and Defrasne, Claudia",
        authors_list=("Le Quellec, J.-L.", "Duquesnoy, F.", "Defrasne, C."),
        year="2015",
        title="Digital image enhancement with DStretch®: Is complexity always necessary for efficiency?",
        venue="Digital Applications in Archaeology and Cultural Heritage",
        volume="2",
        issue="2-3",
        pages="55-67",
        doi="10.1016/j.daach.2015.01.003",
        url="https://doi.org/10.1016/j.daach.2015.01.003",
    ),
    "schneider2012": CitationEntry(
        key="schneider2012",
        entry_type="article",
        authors_apa="Schneider, C. A., Rasband, W. S., & Eliceiri, K. W.",
        authors_bibtex="Schneider, Caroline A. and Rasband, Wayne S. and Eliceiri, Kevin W.",
        authors_list=("Schneider, C. A.", "Rasband, W. S.", "Eliceiri, K. W."),
        year="2012",
        title="NIH Image to ImageJ: 25 years of image analysis",
        venue="Nature Methods",
        volume="9",
        issue="7",
        pages="671-675",
        doi="10.1038/nmeth.2089",
        url="https://doi.org/10.1038/nmeth.2089",
    ),
    "rasband2018": CitationEntry(
        key="rasband2018",
        entry_type="software",
        authors_apa="Rasband, W. S.",
        authors_bibtex="Rasband, Wayne S.",
        authors_list=("Rasband, W. S.",),
        year="2018",
        title="ImageJ (Version 1.51j8) [Computer software]",
        venue="U.S. National Institutes of Health, Bethesda, MD",
        url="https://imagej.nih.gov/ij/",
    ),
    "sternberg1983": CitationEntry(
        key="sternberg1983",
        entry_type="article",
        authors_apa="Sternberg, S. R.",
        authors_bibtex="Sternberg, Stanley R.",
        authors_list=("Sternberg, S. R.",),
        year="1983",
        title="Biomedical image processing",
        venue="Computer",
        volume="16",
        issue="1",
        pages="22-34",
        doi="10.1109/MC.1983.1654163",
        url="https://doi.org/10.1109/MC.1983.1654163",
    ),
    "iso11664_4": CitationEntry(
        key="iso11664_4",
        entry_type="techreport",
        authors_apa="ISO/CIE",
        authors_bibtex="{ISO/CIE}",
        authors_list=("ISO/CIE",),
        year="2019",
        title="Colorimetry — Part 4: CIE 1976 L*a*b* colour space (ISO/CIE 11664-4:2019)",
        venue="International Organization for Standardization / International Commission on Illumination",
        publisher="ISO, Geneva",
    ),
    "harris2020": CitationEntry(
        key="harris2020",
        entry_type="article",
        authors_apa="Harris, C. R., Millman, K. J., van der Walt, S. J., Gommers, R., Virtanen, P., Cournapeau, D., ... & Oliphant, T. E.",
        authors_bibtex="Harris, Charles R. and Millman, K. Jarrod and van der Walt, St{\\'e}fan J. and Gommers, Ralf and Virtanen, Pauli and Cournapeau, David and others",
        authors_list=("Harris, C. R.", "Millman, K. J.", "van der Walt, S. J.", "Gommers, R.", "Virtanen, P.", "Oliphant, T. E."),
        year="2020",
        title="Array programming with NumPy",
        venue="Nature",
        volume="585",
        issue="7825",
        pages="357-362",
        doi="10.1038/s41586-020-2649-2",
        url="https://doi.org/10.1038/s41586-020-2649-2",
    ),
    "virtanen2020": CitationEntry(
        key="virtanen2020",
        entry_type="article",
        authors_apa="Virtanen, P., Gommers, R., Oliphant, T. E., Haberland, M., Reddy, T., Cournapeau, D., ... & van Mulbregt, P.",
        authors_bibtex="Virtanen, Pauli and Gommers, Ralf and Oliphant, Travis E. and Haberland, Matt and Reddy, Tyler and Cournapeau, David and others",
        authors_list=("Virtanen, P.", "Gommers, R.", "Oliphant, T. E.", "Haberland, M.", "Reddy, T.", "van Mulbregt, P."),
        year="2020",
        title="SciPy 1.0: fundamental algorithms for scientific computing in Python",
        venue="Nature Methods",
        volume="17",
        issue="3",
        pages="261-272",
        doi="10.1038/s41592-019-0686-2",
        url="https://doi.org/10.1038/s41592-019-0686-2",
    ),
    "hunter2007": CitationEntry(
        key="hunter2007",
        entry_type="article",
        authors_apa="Hunter, J. D.",
        authors_bibtex="Hunter, John D.",
        authors_list=("Hunter, J. D.",),
        year="2007",
        title="Matplotlib: A 2D graphics environment",
        venue="Computing in Science & Engineering",
        volume="9",
        issue="3",
        pages="90-95",
        doi="10.1109/MCSE.2007.55",
        url="https://doi.org/10.1109/MCSE.2007.55",
    ),
    "chandra2026": CitationEntry(
        key="chandra2026",
        entry_type="software",
        authors_apa="Chandra, K. S.",
        authors_bibtex="Chandra, K. S.",
        authors_list=("Chandra, K. S.",),
        year="2026",
        title="DStretch × ImageJ Studio [Computer software]",
        venue="Python / Streamlit Scientific Workbench (kavikondalaschandra@gmail.com)",
    ),
}


def select_active_citations(cfg: Dict[str, Any]) -> List[CitationEntry]:
    """Select verified citations applicable to the active processing pipeline."""
    keys = [
        "gillespie1986",
        "alley1996",
        "harman2008",
        "harman2015",
        "lequellec2015",
        "schneider2012",
        "rasband2018",
    ]
    if cfg.get("ij_pre") == "Subtract Background (Rolling Ball)":
        keys.append("sternberg1983")

    cs = str(cfg.get("colorspace", "")).upper()
    if cs in LXX_PRESETS or cs == "LABI":
        keys.append("iso11664_4")
    else:
        # CIE L*a*b* is also used to compute Delta E*ab telemetry
        keys.append("iso11664_4")

    keys.extend(["harris2020", "virtanen2020", "hunter2007", "chandra2026"])

    seen = set()
    ordered: List[CitationEntry] = []
    for k in keys:
        if k not in seen and k in VERIFIED_CITATIONS:
            seen.add(k)
            ordered.append(VERIFIED_CITATIONS[k])
    return ordered


def format_citation_entry(entry: CitationEntry, style: str, index: Optional[int] = None) -> str:
    """Format a single citation entry in APA 7th, Elsevier (Harvard), IEEE, or Nature style."""
    vol_part = ""
    if entry.volume:
        vol_part = f"{entry.volume}({entry.issue})" if entry.issue else entry.volume
    pages_part = f", {entry.pages}" if entry.pages else ""
    doi_part = f" https://doi.org/{entry.doi}" if entry.doi else (f" {entry.url}" if entry.url else "")

    if style == "IEEE":
        prefix = f"[{index}] " if index is not None else ""
        vol_str = f", vol. {entry.volume}" if entry.volume else ""
        iss_str = f", no. {entry.issue}" if entry.issue else ""
        pp_str = f", pp. {entry.pages}" if entry.pages else ""
        doi_str = f", doi: {entry.doi}" if entry.doi else (f". Available: {entry.url}" if entry.url else "")
        return f'{prefix}{entry.authors_apa}, "{entry.title}," {entry.venue}{vol_str}{iss_str}{pp_str}, {entry.year}{doi_str}.'

    if style == "Nature (Numbered)":
        prefix = f"{index}. " if index is not None else ""
        vol_str = f" {entry.volume}," if entry.volume else ""
        pp_str = f" {entry.pages}" if entry.pages else ""
        return f"{prefix}{entry.authors_apa} {entry.title}. {entry.venue}{vol_str}{pp_str} ({entry.year}).{doi_part}"

    if style == "Elsevier (Harvard)":
        vp = f", {vol_part}{pages_part}" if vol_part else ""
        return f"{entry.authors_apa}, {entry.year}. {entry.title}. {entry.venue}{vp}.{doi_part}"

    # Default: APA 7th
    vp = f", {vol_part}{pages_part}" if vol_part else ""
    return f"{entry.authors_apa} ({entry.year}). {entry.title}. {entry.venue}{vp}.{doi_part}"


def format_references_list(entries: List[CitationEntry], style: str) -> List[str]:
    """Format all active citations according to the chosen journal style."""
    return [format_citation_entry(e, style, index=i + 1) for i, e in enumerate(entries)]


def build_bibtex(entries: List[CitationEntry]) -> str:
    """Generate a standards-compliant BibTeX (.bib) database string."""
    blocks: List[str] = []
    for e in entries:
        btype = "misc" if e.entry_type == "software" else e.entry_type
        lines = [f"@{btype}{{{e.key},", f"  author = {{{e.authors_bibtex}}},", f"  title = {{{{{e.title}}}}},", f"  year = {{{e.year}}},"]
        if e.entry_type == "article":
            lines.append(f"  journal = {{{e.venue}}},")
        elif e.entry_type == "inproceedings":
            lines.append(f"  booktitle = {{{e.venue}}},")
        elif e.entry_type == "techreport":
            lines.append(f"  institution = {{{e.venue}}},")
        else:
            lines.append(f"  howpublished = {{{e.venue}}},")
        if e.volume:
            lines.append(f"  volume = {{{e.volume}}},")
        if e.issue:
            lines.append(f"  number = {{{e.issue}}},")
        if e.pages:
            lines.append(f"  pages = {{{e.pages.replace('-', '--')}}},")
        if e.publisher:
            lines.append(f"  publisher = {{{e.publisher}}},")
        if e.doi:
            lines.append(f"  doi = {{{e.doi}}},")
        if e.url:
            lines.append(f"  url = {{{e.url}}},")
        if e.note:
            lines.append(f"  note = {{{e.note}}},")
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def build_ris(entries: List[CitationEntry]) -> str:
    """Generate a RIS (.ris) citation file for EndNote, Zotero, and Mendeley."""
    type_map = {
        "article": "JOUR",
        "inproceedings": "CONF",
        "techreport": "RPRT",
        "software": "COMP",
    }
    records: List[str] = []
    for e in entries:
        lines = [f"TY  - {type_map.get(e.entry_type, 'GEN')}"]
        for au in e.authors_list:
            lines.append(f"AU  - {au}")
        lines.append(f"PY  - {e.year}")
        lines.append(f"TI  - {e.title}")
        lines.append(f"JO  - {e.venue}")
        if e.volume:
            lines.append(f"VL  - {e.volume}")
        if e.issue:
            lines.append(f"IS  - {e.issue}")
        if e.pages and "-" in e.pages:
            sp, ep = e.pages.split("-", 1)
            lines.append(f"SP  - {sp}")
            lines.append(f"EP  - {ep}")
        if e.doi:
            lines.append(f"DO  - {e.doi}")
        if e.url:
            lines.append(f"UR  - {e.url}")
        lines.append("ER  - ")
        records.append("\n".join(lines))
    return "\n\n".join(records) + "\n"


def _rgb_to_cielab_array(rgb_u8: np.ndarray) -> np.ndarray:
    """Convert uint8 RGB image array to CIE 1976 L*a*b* (D65) for Delta E*ab computation."""
    lin = _srgb_to_linear(rgb_u8.astype(np.float64) / 255.0)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) * 100.0
    y = (0.2126 * r + 0.7152 * g + 0.0722 * b) * 100.0
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) * 100.0
    fx = _xyz_f(x / 95.047)
    fy = _xyz_f(y / 100.000)
    fz = _xyz_f(z / 108.883)
    l_star = 116.0 * fy - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)
    return np.stack([l_star, a_star, b_star], axis=-1)


def _shannon_entropy_rgb(rgb_u8: np.ndarray) -> Tuple[np.ndarray, float]:
    """Compute per-channel and mean Shannon entropy (bits/pixel) of an RGB image."""
    ent = np.zeros(3, dtype=np.float64)
    for c in range(3):
        counts = np.bincount(rgb_u8[..., c].ravel(), minlength=256).astype(np.float64)
        probs = counts / max(counts.sum(), 1.0)
        nz = probs[probs > 0]
        ent[c] = float(-np.sum(nz * np.log2(nz)))
    return ent, float(ent.mean())


def _mean_abs_offdiag_corr(corr: np.ndarray) -> float:
    """Average absolute off-diagonal correlation across R, G, B channels."""
    vals = [abs(float(corr[0, 1])), abs(float(corr[0, 2])), abs(float(corr[1, 2]))]
    return float(np.mean(vals))


def compute_publication_metrics(
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    ds_res: DStretchResult,
    roi_px: Optional[Tuple[int, int, int, int]] = None,
) -> Dict[str, Any]:
    """Compute comprehensive quantitative telemetry comparing original and enhanced images."""
    orig_aligned = orig_img.convert("RGB").resize(enhanced_img.size, Image.Resampling.LANCZOS)
    enh_rgb = enhanced_img.convert("RGB")

    stats_orig = compute_diagnostics(orig_aligned, roi=roi_px)
    stats_enh = compute_diagnostics(enh_rgb, roi=roi_px)

    arr_orig = np.asarray(orig_aligned, dtype=np.uint8)
    arr_enh = np.asarray(enh_rgb, dtype=np.uint8)

    ent_orig, ent_orig_mean = _shannon_entropy_rgb(arr_orig)
    ent_enh, ent_enh_mean = _shannon_entropy_rgb(arr_enh)

    lab_orig = _rgb_to_cielab_array(arr_orig)
    lab_enh = _rgb_to_cielab_array(arr_enh)
    delta_e = np.sqrt(np.sum((lab_enh - lab_orig) ** 2, axis=-1))
    delta_rgb = np.sqrt(np.sum((arr_enh.astype(np.float64) - arr_orig.astype(np.float64)) ** 2, axis=-1))

    eig_sum = float(np.sum(ds_res.eigenvalues)) if float(np.sum(ds_res.eigenvalues)) > 0 else 1.0
    var_explained_pct = (ds_res.eigenvalues / eig_sum) * 100.0

    r_mean_orig = _mean_abs_offdiag_corr(stats_orig["corr_matrix"])  # type: ignore[arg-type]
    r_mean_enh = _mean_abs_offdiag_corr(stats_enh["corr_matrix"])  # type: ignore[arg-type]

    return {
        "orig": stats_orig,
        "enh": stats_enh,
        "entropy_orig_rgb": ent_orig,
        "entropy_orig_mean": ent_orig_mean,
        "entropy_enh_rgb": ent_enh,
        "entropy_enh_mean": ent_enh_mean,
        "delta_e_mean": float(delta_e.mean()),
        "delta_e_std": float(delta_e.std()),
        "delta_e_p95": float(np.percentile(delta_e, 95)),
        "delta_rgb_mean": float(delta_rgb.mean()),
        "mean_abs_corr_orig_rgb": r_mean_orig,
        "mean_abs_corr_enh_rgb": r_mean_enh,
        "decorrelation_reduction_pct": ((r_mean_orig - r_mean_enh) / max(r_mean_orig, 1e-6)) * 100.0,
        "rms_contrast_orig": float(stats_orig["lum_std"]),
        "rms_contrast_enh": float(stats_enh["lum_std"]),
        "contrast_gain_ratio": float(stats_enh["lum_std"]) / max(float(stats_orig["lum_std"]), 1e-6),
        "eigenvalues": ds_res.eigenvalues,
        "var_explained_pct": var_explained_pct,
        "scale_effective": ds_res.scale_effective,
        "transform_matrix": ds_res.transform_matrix,
        "cs_correlation": ds_res.correlation,
        "cs_covariance": ds_res.covariance,
    }


def _describe_colorspace_formula(colorspace: str) -> Tuple[str, str]:
    """Return (family_name, coefficient_string) for the chosen DStretch colorspace."""
    cs = colorspace.upper()
    if cs == "RGB":
        return "Direct RGB", "Identity (R, G, B)"
    if cs in YXX_PRESETS:
        my, mu, mv = YXX_PRESETS[cs]
        return "YXX (Luminance-Chrominance)", f"muly={my}, mulu={mu}, mulv={mv}"
    if cs in LXX_PRESETS:
        m1, m2, ma, mb = LXX_PRESETS[cs]
        return "LXX (CIE L*a*b* Variant)", f"mul1={m1}, mul2={m2}, mula={ma}, mulb={mb}"
    if cs in FIXED_MATRICES:
        base, _ = FIXED_MATRICES[cs]
        return f"Fixed 3×3 Matrix ({base} base)", "Pre-calibrated DStretch v8.02 matrix"
    return "Custom", "-"


def build_parameter_ledger(
    source_name: str,
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    cfg: Dict[str, Any],
    ds_res: DStretchResult,
    roi_px: Optional[Tuple[int, int, int, int]],
    meta: PublicationMetadata,
    timestamp_utc: Optional[str] = None,
) -> pd.DataFrame:
    """Build a complete, ordered DataFrame of every pipeline parameter and execution detail."""
    ts = timestamp_utc or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    cs = str(cfg["colorspace"]).upper()
    cs_family, cs_coeff = _describe_colorspace_formula(cs)

    ij_pre = str(cfg.get("ij_pre", "None"))
    ij_pre_params = cfg.get("ij_pre_params", {}) or {}
    ij_pre_macro = build_imagej_macro(ij_pre, ij_pre_params) if ij_pre != "None" else "None"

    ij_post = str(cfg.get("ij_post", "None"))
    ij_post_params = cfg.get("ij_post_params", {}) or {}
    ij_post_macro = build_imagej_macro(ij_post, ij_post_params) if ij_post != "None" else "None"

    if cfg.get("flatten_before"):
        flat_mode = "Before Stretch"
    elif cfg.get("flatten_after"):
        flat_mode = "After Stretch"
    else:
        flat_mode = "Off"

    roi_str = (
        f"Active: ({cfg['roi_x1']}%, {cfg['roi_y1']}%) to ({cfg['roi_x2']}%, {cfg['roi_y2']}%) -> px {roi_px}"
        if cfg.get("use_roi") and roi_px is not None
        else "Full Frame (Disabled)"
    )

    rows = [
        ("0. Provenance", "Timestamp (UTC)", ts, "ISO-like UTC timestamp of export generation"),
        ("0. Provenance", "Source Image", source_name, f"Input dimensions: {orig_img.width} × {orig_img.height} px"),
        ("0. Provenance", "Output Resolution", f"{enhanced_img.width} × {enhanced_img.height} px", "Exported output spatial resolution"),
        ("0. Provenance", "Sample / Specimen ID", meta.sample_id, meta.site_context),
        ("0. Provenance", "Publication DPI / Layout", f"{meta.dpi} DPI | {meta.column_layout}", f"Citation style: {meta.journal_style}"),
        ("1. ImageJ Pre-Process", "Pre-Filter Operation", ij_pre, "Executed via bundled ImageJ 1.51j8 -batch"),
        ("1. ImageJ Pre-Process", "Pre-Filter Parameters", json.dumps(ij_pre_params) if ij_pre_params else "None", ij_pre_macro),
        ("2. Illumination", "Flatten Illumination", flat_mode, f"Gaussian background divisor={cfg.get('flatten_div', 10.0)}"),
        ("3. DStretch Core", "Color Space / Preset", cs, COLORSPACE_DESCRIPTIONS.get(cs, "")),
        ("3. DStretch Core", "Color Space Family & Constants", cs_family, cs_coeff),
        ("3. DStretch Core", "Stretch Scale (User)", f"{float(cfg['scale']):.2f}", "Nominal DStretch scale slider"),
        ("3. DStretch Core", "Effective Scale (cscale)", f"{ds_res.scale_effective:.4f}", "Normalized per Y/L/RGB space & basis"),
        ("3. DStretch Core", "Matrix Basis", "Covariance" if cfg.get("use_covariance", True) else "Correlation", "Target dispersion matrix for PCA"),
        ("3. DStretch Core", "ROI Sampling", roi_str, "Region used to estimate mean and covariance/correlation"),
        ("3. DStretch Core", "Map Back (V S Vᵀ)", str(bool(cfg.get("map_back", True))), "Inverse rotation back to input color space"),
        ("3. DStretch Core", "Axis Boost (b1, b2, b3)", str(cfg.get("boost", (1.0, 1.0, 1.0))), "Principal-axis gain multipliers"),
        ("3. DStretch Core", "Axis Rotations (Rx, Ry, Rz °)", str(cfg.get("rot_deg", (0.0, 0.0, 0.0))), "3D eigenvector rotation angles in degrees"),
        ("3. DStretch Core", "Axis Flip Mode", str(cfg.get("flip_mode", "No Flip")), "Optional principal axis permutation"),
        ("3. DStretch Core", "Mean Offsets (Ch0, Ch1, Ch2)", str(cfg.get("mean_offset", (0.0, 0.0, 0.0))), "Additive post-stretch channel offsets"),
        ("4. DStretch Post", "Auto Contrast", f"{bool(cfg.get('auto_contrast', False))} (clip={cfg.get('ac_frac', 0.001):.4f})", "Quantile per-channel histogram clipping"),
        ("4. DStretch Post", "Color Balance", f"{bool(cfg.get('color_balance', False))} (T={cfg.get('cb_temp', 6600)} K, G×={cfg.get('cb_green', 1.0):.2f})", "Planckian white-balance + green multiplier"),
        ("4. DStretch Post", "HSL & Cyan Adjustments", f"Hue={cfg.get('hue_shift', 0.0):.1f}°, Sat×={cfg.get('sat_mul', 1.0):.2f}, Light×={cfg.get('light_mul', 1.0):.2f}, Cyan×={cfg.get('cyan_mul', 1.0):.2f}", "Perceptual HSL color tuning"),
        ("4. DStretch Post", "YSmooth / CSmooth Kernels", f"Y={cfg.get('ysmooth', 1)} px, C={cfg.get('csmooth', 1)} px", "Luma / chroma box smoothing kernel sizes"),
        ("4. DStretch Post", "Invert Output", str(bool(cfg.get("invert", False))), "RGB 255-complement inversion"),
        ("5. ImageJ Post & LUT", "Post-Filter Operation", ij_post, "Executed via bundled ImageJ 1.51j8 -batch"),
        ("5. ImageJ Post & LUT", "Post-Filter Parameters", json.dumps(ij_post_params) if ij_post_params else "None", ij_post_macro),
        ("5. ImageJ Post & LUT", "ImageJ LUT Overlay", f"{cfg.get('lut_name', 'None')} (Ch={cfg.get('lut_channel', 'Luminance')}, Opacity={cfg.get('lut_blend', 100)}%)", "Native .lut pseudocolor mapping"),
        ("6. Final Composite", "Original ↔ Enhanced Blend", f"{cfg.get('final_blend', 100)}%", "Linear alpha blend of enhanced output with source"),
    ]
    return pd.DataFrame(rows, columns=["Stage", "Parameter", "Value", "Notes"])


def build_telemetry_dataframe(metrics: Dict[str, Any]) -> pd.DataFrame:
    """Create a comparison DataFrame of quantitative image metrics (Original vs. Enhanced)."""
    o = metrics["orig"]
    e = metrics["enh"]
    rows = [
        ("Red Channel Mean (0-255)", o["rgb_mean"][0], e["rgb_mean"][0], e["rgb_mean"][0] - o["rgb_mean"][0]),
        ("Green Channel Mean (0-255)", o["rgb_mean"][1], e["rgb_mean"][1], e["rgb_mean"][1] - o["rgb_mean"][1]),
        ("Blue Channel Mean (0-255)", o["rgb_mean"][2], e["rgb_mean"][2], e["rgb_mean"][2] - o["rgb_mean"][2]),
        ("Red Channel StdDev", o["rgb_std"][0], e["rgb_std"][0], e["rgb_std"][0] - o["rgb_std"][0]),
        ("Green Channel StdDev", o["rgb_std"][1], e["rgb_std"][1], e["rgb_std"][1] - o["rgb_std"][1]),
        ("Blue Channel StdDev", o["rgb_std"][2], e["rgb_std"][2], e["rgb_std"][2] - o["rgb_std"][2]),
        ("Luminance Mean (ITU-R BT.601)", o["lum_mean"], e["lum_mean"], e["lum_mean"] - o["lum_mean"]),
        ("RMS Contrast (Luminance StdDev)", o["lum_std"], e["lum_std"], e["lum_std"] - o["lum_std"]),
        ("Mean Shannon Entropy (bits/px)", metrics["entropy_orig_mean"], metrics["entropy_enh_mean"], metrics["entropy_enh_mean"] - metrics["entropy_orig_mean"]),
        ("Mean Inter-Channel |r| (RGB)", metrics["mean_abs_corr_orig_rgb"], metrics["mean_abs_corr_enh_rgb"], metrics["mean_abs_corr_enh_rgb"] - metrics["mean_abs_corr_orig_rgb"]),
        ("Mean CIE ΔE*ab Shift", 0.0, metrics["delta_e_mean"], metrics["delta_e_mean"]),
        ("95th Percentile CIE ΔE*ab", 0.0, metrics["delta_e_p95"], metrics["delta_e_p95"]),
    ]
    return pd.DataFrame(rows, columns=["Metric", "Original", "Enhanced", "Delta (Enh - Orig)"])


def _apply_pub_rcparams() -> Dict[str, Any]:
    return {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "axes.edgecolor": "#1e293b",
        "axes.linewidth": 0.9,
        "axes.facecolor": "#ffffff",
        "figure.facecolor": "#ffffff",
        "text.color": "#0f172a",
        "axes.labelcolor": "#0f172a",
        "xtick.color": "#334155",
        "ytick.color": "#334155",
    }


def _draw_scale_bar_on_ax(ax: plt.Axes, img_w: int, img_h: int, meta: PublicationMetadata) -> None:
    """Draw a clean journal-style scale bar in the lower-right corner when calibrated."""
    if meta.pixel_scale_value <= 0:
        return
    target_px = max(20, int(round(img_w * 0.18)))
    phys_len = target_px * meta.pixel_scale_value
    unit = meta.pixel_scale_unit.replace("/px", "").strip() or "units"
    label = f"{phys_len:.2g} {unit}"

    x2 = img_w * 0.95
    x1 = x2 - target_px
    y_bar = img_h * 0.93
    ax.plot([x1, x2], [y_bar, y_bar], color="#ffffff", linewidth=3.5, solid_capstyle="butt")
    ax.plot([x1, x2], [y_bar, y_bar], color="#0f172a", linewidth=2.0, solid_capstyle="butt")
    ax.text(
        0.5 * (x1 + x2),
        y_bar - img_h * 0.03,
        label,
        color="#ffffff",
        fontsize=7.5,
        fontweight="bold",
        ha="center",
        va="bottom",
        bbox=dict(boxstyle="round,pad=0.15", facecolor="#0f172a", edgecolor="none", alpha=0.72),
    )


def render_publication_composite_plate(
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    ds_res: DStretchResult,
    cfg: Dict[str, Any],
    metrics: Dict[str, Any],
    meta: PublicationMetadata,
    roi_px: Optional[Tuple[int, int, int, int]] = None,
) -> plt.Figure:
    """Render a 4-panel (a-d) Scopus journal composite figure on a white background."""
    fig_w = COLUMN_LAYOUTS.get(meta.column_layout, 7.09)
    orig_aligned = orig_img.convert("RGB").resize(enhanced_img.size, Image.Resampling.LANCZOS)
    img_aspect = enhanced_img.height / max(enhanced_img.width, 1)
    top_row_h = (fig_w / 2.0) * min(max(img_aspect, 0.55), 1.25)
    bot_row_h = max(2.2, fig_w * 0.34)
    fig_h = top_row_h + bot_row_h + 0.85

    with plt.rc_context(_apply_pub_rcparams()):
        fig, axes = plt.subplots(
            2,
            2,
            figsize=(fig_w, fig_h),
            dpi=meta.dpi,
            gridspec_kw={"height_ratios": [top_row_h, bot_row_h]},
        )
        ax_a, ax_b = axes[0, 0], axes[0, 1]
        ax_c, ax_d = axes[1, 0], axes[1, 1]

        # Panel (a): Original Input Image (+ ROI if active)
        ax_a.imshow(np.asarray(orig_aligned))
        if roi_px is not None:
            x1, y1, x2, y2 = roi_px
            rect = Rectangle((x1, y1), x2 - x1, y2 - y1, linewidth=1.4, edgecolor="#0284c7", facecolor="none", linestyle="--")
            ax_a.add_patch(rect)
            ax_a.text(
                x1 + 4,
                max(y1 - 6, 10),
                "ROI",
                color="#ffffff",
                fontsize=7,
                fontweight="bold",
                bbox=dict(boxstyle="square,pad=0.15", facecolor="#0284c7", edgecolor="none"),
            )
        _draw_scale_bar_on_ax(ax_a, orig_aligned.width, orig_aligned.height, meta)
        ax_a.set_title("(a) Original Input", fontsize=9.5, fontweight="bold", loc="left", pad=5)
        ax_a.set_xticks([])
        ax_a.set_yticks([])

        # Panel (b): Enhanced Output Image (+ LUT bar if LUT active)
        ax_b.imshow(np.asarray(enhanced_img.convert("RGB")))
        _draw_scale_bar_on_ax(ax_b, enhanced_img.width, enhanced_img.height, meta)
        lut_name = str(cfg.get("lut_name", "None"))
        cs = str(cfg.get("colorspace", "YDS")).upper()
        title_b = f"(b) DStretch ({cs}, s={float(cfg['scale']):.1f})"
        if lut_name != "None":
            title_b += f" + {lut_name} LUT"
        ax_b.set_title(title_b, fontsize=9.5, fontweight="bold", loc="left", pad=5)
        ax_b.set_xticks([])
        ax_b.set_yticks([])

        if lut_name != "None":
            try:
                lut_arr = load_lut(lut_name) / 255.0
                cax = ax_b.inset_axes([0.04, 0.04, 0.36, 0.055])
                cax.imshow(lut_arr[np.newaxis, :, :], aspect="auto")
                cax.set_xticks([0, 255])
                cax.set_xticklabels(["0", "255"], fontsize=6.5, color="#ffffff")
                cax.set_yticks([])
                for sp in cax.spines.values():
                    sp.set_edgecolor("#ffffff")
                    sp.set_linewidth(0.7)
            except Exception:
                pass

        # Panel (c): RGB Channel Intensity Distribution (Original dashed vs Enhanced solid)
        arr_o = np.asarray(orig_aligned)
        arr_e = np.asarray(enhanced_img.convert("RGB"))
        for idx, (col, ch) in enumerate(zip(["#dc2626", "#16a34a", "#2563eb"], ["R", "G", "B"])):
            ho, bins = np.histogram(arr_o[..., idx], bins=64, range=(0, 256), density=True)
            he, _ = np.histogram(arr_e[..., idx], bins=64, range=(0, 256), density=True)
            centers = 0.5 * (bins[:-1] + bins[1:])
            ax_c.plot(centers, ho * 100.0, color=col, linestyle="--", linewidth=1.0, alpha=0.65, label=f"{ch} Orig")
            ax_c.plot(centers, he * 100.0, color=col, linestyle="-", linewidth=1.45, label=f"{ch} Enh")
        ax_c.set_xlim(0, 255)
        ax_c.set_xlabel("Pixel Intensity (8-bit)", fontsize=8.5)
        ax_c.set_ylabel("Density (% / bin)", fontsize=8.5)
        ax_c.set_title("(c) RGB Channel Distributions", fontsize=9.5, fontweight="bold", loc="left", pad=5)
        ax_c.grid(True, linestyle=":", linewidth=0.5, color="#cbd5e1")
        ax_c.tick_params(labelsize=7.5)
        ax_c.legend(ncol=3, fontsize=6.5, frameon=True, facecolor="#ffffff", edgecolor="#cbd5e1", loc="upper right")

        # Panel (d): Saturation-Weighted Hue Histogram + Eigenvalue / Decorrelation Annotation
        centers_h, hist_h = compute_hue_histogram(enhanced_img, bins=90)
        bar_cols = [plt.cm.hsv(c / 360.0) for c in centers_h]
        h_pct = (hist_h / max(float(hist_h.sum()), 1e-9)) * 100.0
        ax_d.bar(centers_h, h_pct, width=360.0 / len(centers_h), color=bar_cols, edgecolor="none", alpha=0.92)
        ax_d.set_xlim(0, 360)
        ax_d.set_xticks([0, 60, 120, 180, 240, 300, 360])
        ax_d.set_xlabel("Hue Angle (degrees)", fontsize=8.5)
        ax_d.set_ylabel("Weighted Share (%)", fontsize=8.5)
        ax_d.set_title("(d) Enhanced Hue Profile & PCA Summary", fontsize=9.5, fontweight="bold", loc="left", pad=5)
        ax_d.grid(True, axis="y", linestyle=":", linewidth=0.5, color="#cbd5e1")
        ax_d.tick_params(labelsize=7.5)

        ve = metrics["var_explained_pct"]
        summary_txt = (
            f"PC Var: {ve[0]:.1f}%, {ve[1]:.1f}%, {ve[2]:.1f}%\n"
            f"|r| mean: {metrics['mean_abs_corr_orig_rgb']:.3f} -> {metrics['mean_abs_corr_enh_rgb']:.3f}\n"
            f"CIE dE*ab: {metrics['delta_e_mean']:.1f} (P95: {metrics['delta_e_p95']:.1f})"
        )
        ax_d.text(
            0.97,
            0.95,
            summary_txt,
            transform=ax_d.transAxes,
            fontsize=6.8,
            ha="right",
            va="top",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#f8fafc", edgecolor="#94a3b8", linewidth=0.7),
        )

        fig.suptitle(
            f"{meta.figure_label}: {meta.title} [{meta.sample_id}]",
            fontsize=10.5,
            fontweight="bold",
            y=0.985,
        )
        fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.955], h_pad=1.2, w_pad=1.1)
    return fig


def render_publication_rgb_chart(
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    metrics: Dict[str, Any],
    dpi: int = 300,
) -> plt.Figure:
    """Render standalone white-background Original vs. Enhanced RGB histogram comparison."""
    orig_aligned = orig_img.convert("RGB").resize(enhanced_img.size, Image.Resampling.LANCZOS)
    with plt.rc_context(_apply_pub_rcparams()):
        fig, axes = plt.subplots(1, 2, figsize=(7.09, 2.9), dpi=dpi, sharey=True)
        for ax, im, subtitle, stats in zip(
            axes,
            [orig_aligned, enhanced_img.convert("RGB")],
            ["(a) Original RGB Distribution", "(b) Enhanced RGB Distribution"],
            [metrics["orig"], metrics["enh"]],
        ):
            arr = np.asarray(im)
            for idx, (col, label) in enumerate(zip(["#dc2626", "#16a34a", "#2563eb"], ["Red", "Green", "Blue"])):
                hist, bins = np.histogram(arr[..., idx], bins=64, range=(0, 256), density=True)
                centers = 0.5 * (bins[:-1] + bins[1:])
                ax.plot(
                    centers,
                    hist * 100.0,
                    color=col,
                    linewidth=1.5,
                    label=f"{label} (μ={stats['rgb_mean'][idx]:.1f}, σ={stats['rgb_std'][idx]:.1f})",
                )
                ax.fill_between(centers, hist * 100.0, color=col, alpha=0.10)
            ax.set_xlim(0, 255)
            ax.set_xlabel("8-bit Intensity", fontsize=8.5)
            ax.set_title(subtitle, fontsize=9.5, fontweight="bold", loc="left")
            ax.grid(True, linestyle=":", linewidth=0.5, color="#cbd5e1")
            ax.tick_params(labelsize=7.5)
            ax.legend(fontsize=6.8, frameon=True, facecolor="#ffffff", edgecolor="#cbd5e1")
        axes[0].set_ylabel("Density (% / bin)", fontsize=8.5)
        fig.tight_layout()
    return fig


def render_publication_hue_chart(enhanced_img: Image.Image, dpi: int = 300) -> plt.Figure:
    """Render standalone white-background saturation-weighted Hue Histogram."""
    centers, hist = compute_hue_histogram(enhanced_img, bins=120)
    h_pct = (hist / max(float(hist.sum()), 1e-9)) * 100.0
    with plt.rc_context(_apply_pub_rcparams()):
        fig, ax = plt.subplots(figsize=(7.09, 2.7), dpi=dpi)
        colors = [plt.cm.hsv(c / 360.0) for c in centers]
        ax.bar(centers, h_pct, width=360.0 / len(centers), color=colors, edgecolor="none", alpha=0.92)
        ax.set_xlim(0, 360)
        ax.set_xticks([0, 30, 60, 120, 180, 240, 300, 360])
        ax.set_xlabel("Hue Angle (degrees)", fontsize=8.5)
        ax.set_ylabel("Saturation-Weighted Share (%)", fontsize=8.5)
        ax.set_title("Saturation-Weighted Hue Distribution (Enhanced Output)", fontsize=9.5, fontweight="bold", loc="left")
        ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color="#cbd5e1")
        ax.tick_params(labelsize=8)
        fig.tight_layout()
    return fig


def render_publication_pca_matrix_chart(
    ds_res: DStretchResult,
    metrics: Dict[str, Any],
    dpi: int = 300,
) -> plt.Figure:
    """Render PCA eigenvalue variance-explained bar chart + 3x3 DStretch matrix heatmap."""
    with plt.rc_context(_apply_pub_rcparams()):
        fig, axes = plt.subplots(1, 2, figsize=(7.09, 2.95), dpi=dpi)
        ax_eig, ax_mat = axes

        pcs = [r"PC1 ($\lambda_1$)", r"PC2 ($\lambda_2$)", r"PC3 ($\lambda_3$)"]
        eigs = metrics["eigenvalues"]
        ve = metrics["var_explained_pct"]
        bars = ax_eig.bar(pcs, ve, color=["#0284c7", "#0ea5e9", "#7dd3fc"], edgecolor="#0f172a", linewidth=0.7)
        for bar, val_e, val_pct in zip(bars, eigs, ve):
            ax_eig.text(
                bar.get_x() + bar.get_width() / 2.0,
                bar.get_height() + 1.5,
                f"{val_pct:.1f}%\n(λ={val_e:.1f})",
                ha="center",
                va="bottom",
                fontsize=7.2,
            )
        ax_eig.set_ylim(0, max(ve) * 1.28 + 5.0)
        ax_eig.set_ylabel("Variance Explained (%)", fontsize=8.5)
        ax_eig.set_title(f"(a) Principal Component Spectrum ({ds_res.colorspace})", fontsize=9.2, fontweight="bold", loc="left")
        ax_eig.grid(True, axis="y", linestyle=":", linewidth=0.5, color="#cbd5e1")
        ax_eig.tick_params(labelsize=8)

        mat = ds_res.transform_matrix
        vmax = max(float(np.max(np.abs(mat))), 1e-3)
        im = ax_mat.imshow(mat, cmap="RdBu_r", vmin=-vmax, vmax=vmax, aspect="auto")
        ax_mat.set_xticks([0, 1, 2])
        ax_mat.set_yticks([0, 1, 2])
        ax_mat.set_xticklabels(["In Ch0", "In Ch1", "In Ch2"], fontsize=8)
        ax_mat.set_yticklabels(["Out Ch0", "Out Ch1", "Out Ch2"], fontsize=8)
        for i in range(3):
            for j in range(3):
                val = mat[i, j]
                txt_col = "#ffffff" if abs(val) > 0.55 * vmax else "#0f172a"
                ax_mat.text(j, i, f"{val:.3f}", ha="center", va="center", color=txt_col, fontsize=8, fontweight="bold")
        ax_mat.set_title("(b) 3×3 Decorrelation Transform Matrix", fontsize=9.2, fontweight="bold", loc="left")
        cbar = fig.colorbar(im, ax=ax_mat, fraction=0.046, pad=0.04)
        cbar.ax.tick_params(labelsize=7)
        fig.tight_layout()
    return fig


def render_publication_channel_stats_chart(metrics: Dict[str, Any], dpi: int = 300) -> plt.Figure:
    """Render grouped bar chart of Channel Means ± SD and decorrelation / contrast summary."""
    o = metrics["orig"]
    e = metrics["enh"]
    labels = ["Red", "Green", "Blue", "Luminance"]
    orig_means = [o["rgb_mean"][0], o["rgb_mean"][1], o["rgb_mean"][2], o["lum_mean"]]
    orig_stds = [o["rgb_std"][0], o["rgb_std"][1], o["rgb_std"][2], o["lum_std"]]
    enh_means = [e["rgb_mean"][0], e["rgb_mean"][1], e["rgb_mean"][2], e["lum_mean"]]
    enh_stds = [e["rgb_std"][0], e["rgb_std"][1], e["rgb_std"][2], e["lum_std"]]

    x = np.arange(len(labels))
    width = 0.36
    with plt.rc_context(_apply_pub_rcparams()):
        fig, ax = plt.subplots(figsize=(7.09, 2.85), dpi=dpi)
        ax.bar(x - width / 2, orig_means, width, yerr=orig_stds, capsize=3, label="Original (Mean ± SD)", color="#94a3b8", edgecolor="#334155", linewidth=0.7)
        ax.bar(x + width / 2, enh_means, width, yerr=enh_stds, capsize=3, label="Enhanced (Mean ± SD)", color="#0284c7", edgecolor="#0f172a", linewidth=0.7)
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8.5)
        ax.set_ylim(0, 295)
        ax.set_ylabel("8-bit Intensity (0–255)", fontsize=8.5)
        ax.set_title(
            f"Channel Intensity & Dispersion (Contrast Gain: {metrics['contrast_gain_ratio']:.2f}x | "
            f"|r| mean: {metrics['mean_abs_corr_orig_rgb']:.3f} -> {metrics['mean_abs_corr_enh_rgb']:.3f})",
            fontsize=9.0,
            fontweight="bold",
            loc="left",
        )
        ax.grid(True, axis="y", linestyle=":", linewidth=0.5, color="#cbd5e1")
        ax.legend(fontsize=7.8, frameon=True, facecolor="#ffffff", edgecolor="#cbd5e1", loc="upper right")
        ax.tick_params(labelsize=8)
        fig.tight_layout()
    return fig


def _fig_to_bytes(fig: plt.Figure, fmt: str, dpi: int) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format=fmt, dpi=dpi, bbox_inches="tight", facecolor="#ffffff")
    return buf.getvalue()


def _img_to_bytes(img: Image.Image, fmt: str, dpi: int = 300) -> bytes:
    buf = io.BytesIO()
    save_img = img.convert("RGB")
    if fmt.upper() == "TIFF":
        save_img.save(buf, format="TIFF", compression="tiff_lzw", dpi=(dpi, dpi))
    else:
        save_img.save(buf, format=fmt.upper(), dpi=(dpi, dpi))
    return buf.getvalue()


def _in_text_cite(keys: List[str], entries: List[CitationEntry], style: str) -> str:
    """Format an inline citation string matching the chosen journal style."""
    idx_map = {e.key: i + 1 for i, e in enumerate(entries)}
    if style == "IEEE":
        nums = [f"[{idx_map[k]}]" for k in keys if k in idx_map]
        return ", ".join(nums)
    if style == "Nature (Numbered)":
        nums = [str(idx_map[k]) for k in keys if k in idx_map]
        return f"[{','.join(nums)}]"

    # Author-year for APA 7th & Elsevier (Harvard)
    parts: List[str] = []
    entry_map = {e.key: e for e in entries}
    for k in keys:
        e = entry_map.get(k)
        if not e:
            continue
        if len(e.authors_list) == 1:
            surname = e.authors_list[0].split(",")[0]
        elif len(e.authors_list) == 2:
            s1 = e.authors_list[0].split(",")[0]
            s2 = e.authors_list[1].split(",")[0]
            amp = "&" if style == "APA 7th" else "and"
            surname = f"{s1} {amp} {s2}"
        else:
            surname = f"{e.authors_list[0].split(',')[0]} et al."
        parts.append(f"{surname}, {e.year}")
    return "(" + "; ".join(parts) + ")"


def _df_to_markdown(df: pd.DataFrame, floatfmt: Optional[str] = None) -> str:
    """Render a DataFrame as a GitHub-flavored Markdown table without external dependencies."""
    headers = [str(c).replace("|", "\\|") for c in df.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in df.itertuples(index=False):
        cells: List[str] = []
        for val in row:
            if floatfmt and isinstance(val, (float, np.floating)):
                s = format(float(val), floatfmt.lstrip(".")) if floatfmt.startswith(".") else format(float(val), floatfmt)
            else:
                s = str(val)
            cells.append(s.replace("|", "\\|").replace("\n", " "))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def build_methods_and_captions_markdown(
    source_name: str,
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    cfg: Dict[str, Any],
    ds_res: DStretchResult,
    metrics: Dict[str, Any],
    params_df: pd.DataFrame,
    telemetry_df: pd.DataFrame,
    citations: List[CitationEntry],
    meta: PublicationMetadata,
    roi_px: Optional[Tuple[int, int, int, int]] = None,
) -> str:
    """Generate publication-ready Materials & Methods, Captions, Tables, and References in Markdown."""
    style = meta.journal_style
    cs = str(cfg["colorspace"]).upper()
    cs_family, cs_coeff = _describe_colorspace_formula(cs)

    cite_dstretch = _in_text_cite(["gillespie1986", "harman2008", "harman2015", "lequellec2015"], citations, style)
    cite_alley = _in_text_cite(["alley1996"], citations, style)
    cite_ij = _in_text_cite(["schneider2012", "rasband2018"], citations, style)
    cite_cie = _in_text_cite(["iso11664_4"], citations, style)
    cite_py = _in_text_cite(["harris2020", "virtanen2020", "hunter2007", "chandra2026"], citations, style)

    # Dynamic pipeline narration reflecting ONLY active steps and exact observed values
    steps_prose: List[str] = []
    if cfg.get("ij_pre", "None") != "None":
        pre_op = str(cfg["ij_pre"])
        pre_p = cfg.get("ij_pre_params", {})
        extra_rb = f" {_in_text_cite(['sternberg1983'], citations, style)}" if "Rolling Ball" in pre_op else ""
        steps_prose.append(
            f"Prior to decorrelation stretching, the image underwent ImageJ {cite_ij} pre-processing "
            f"using `{pre_op}` (parameters: `{json.dumps(pre_p)}`){extra_rb}."
        )
    if cfg.get("flatten_before"):
        steps_prose.append(
            f"Uneven spatial illumination was attenuated prior to stretching via low-frequency Gaussian "
            f"background subtraction (divisor = {float(cfg['flatten_div']):.1f})."
        )

    basis_txt = "covariance" if cfg.get("use_covariance", True) else "correlation"
    roi_txt = (
        f"an explicit region of interest (ROI) spanning pixel bounds `{roi_px}`"
        if cfg.get("use_roi") and roi_px is not None
        else "the full image frame"
    )
    steps_prose.append(
        f"Decorrelation stretching was performed following the Karhunen–Loève principal component framework "
        f"{cite_dstretch} and the JPL Algorithm Theoretical Basis formulation {cite_alley} within "
        f"DStretch × ImageJ Studio {cite_py}. Specifically, RGB values were transformed into the `{cs}` "
        f"color space ({cs_family}; constants: `{cs_coeff}`), and the 3×3 {basis_txt} matrix was estimated "
        f"over {roi_txt}. Eigen-decomposition yielded principal component eigenvalues "
        f"$\\lambda_1 = {ds_res.eigenvalues[0]:.2f}$ ({metrics['var_explained_pct'][0]:.1f}%), "
        f"$\\lambda_2 = {ds_res.eigenvalues[1]:.2f}$ ({metrics['var_explained_pct'][1]:.1f}%), and "
        f"$\\lambda_3 = {ds_res.eigenvalues[2]:.2f}$ ({metrics['var_explained_pct'][2]:.1f}%). "
        f"Channels were equalized and scaled with user scale $s = {float(cfg['scale']):.2f}$ "
        f"(effective $c_{{\\text{{scale}}}} = {ds_res.scale_effective:.4f}$), axis boost {cfg['boost']}, "
        f"axis rotations {cfg['rot_deg']}°, flip mode `{cfg['flip_mode']}`, and "
        f"{'mapped back ($V S V^\\top$)' if cfg.get('map_back', True) else 'retained in rotated PC space'}."
    )

    post_bits: List[str] = []
    if cfg.get("flatten_after"):
        post_bits.append(f"post-stretch illumination flattening (divisor = {float(cfg['flatten_div']):.1f})")
    if int(cfg.get("ysmooth", 1)) > 1:
        post_bits.append(f"YSmooth luminance filtering ($k = {cfg['ysmooth']}$ px)")
    if int(cfg.get("csmooth", 1)) > 1:
        post_bits.append(f"CSmooth chrominance filtering ($k = {cfg['csmooth']}$ px)")
    if cfg.get("auto_contrast"):
        post_bits.append(f"per-channel auto-contrast clipping ($f = {float(cfg['ac_frac']):.4f}$)")
    if cfg.get("color_balance"):
        post_bits.append(f"color-balance normalization ($T = {cfg['cb_temp']}$ K, green× = {float(cfg['cb_green']):.2f})")
    if cfg.get("hue_shift", 0.0) != 0.0 or cfg.get("sat_mul", 1.0) != 1.0 or cfg.get("light_mul", 1.0) != 1.0 or cfg.get("cyan_mul", 1.0) != 1.0:
        post_bits.append(
            f"HSL adjustments (hue = {float(cfg['hue_shift']):.1f}°, sat× = {float(cfg['sat_mul']):.2f}, "
            f"light× = {float(cfg['light_mul']):.2f}, cyan× = {float(cfg['cyan_mul']):.2f})"
        )
    if cfg.get("invert"):
        post_bits.append("8-bit RGB inversion")
    if cfg.get("ij_post", "None") != "None":
        post_bits.append(f"ImageJ `{cfg['ij_post']}` ({json.dumps(cfg.get('ij_post_params', {}))})")
    if cfg.get("lut_name", "None") != "None":
        post_bits.append(
            f"ImageJ `{cfg['lut_name']}` LUT mapping on the `{cfg['lut_channel']}` channel "
            f"at {cfg['lut_blend']}% opacity"
        )
    if float(cfg.get("final_blend", 100)) < 100.0:
        post_bits.append(f"final original-to-enhanced linear blending at {cfg['final_blend']}%")

    if post_bits:
        steps_prose.append("Post-stretch refinement comprised " + "; ".join(post_bits) + ".")

    steps_prose.append(
        f"Quantitative image quality and color-separation evaluation was conducted in RGB and CIE 1976 "
        f"$L^*a^*b^*$ color space {cite_cie}. Across the processed frame ({enhanced_img.width} × "
        f"{enhanced_img.height} px), mean absolute inter-channel RGB correlation shifted from "
        f"$|\\bar{{r}}| = {metrics['mean_abs_corr_orig_rgb']:.3f}$ (original) to "
        f"$|\\bar{{r}}| = {metrics['mean_abs_corr_enh_rgb']:.3f}$ (enhanced), RMS luminance contrast "
        f"changed from {metrics['rms_contrast_orig']:.2f} to {metrics['rms_contrast_enh']:.2f} "
        f"({metrics['contrast_gain_ratio']:.2f}×), mean Shannon entropy changed from "
        f"{metrics['entropy_orig_mean']:.3f} to {metrics['entropy_enh_mean']:.3f} bits/pixel, and the "
        f"mean perceptual color displacement was $\\Delta E^*_{{ab}} = {metrics['delta_e_mean']:.2f} "
        f"\\pm {metrics['delta_e_std']:.2f}$ (95th percentile = {metrics['delta_e_p95']:.2f})."
    )

    refs_formatted = format_references_list(citations, style)
    refs_md = "\n".join(f"- {r}" for r in refs_formatted)

    params_md = _df_to_markdown(params_df)
    telemetry_md = _df_to_markdown(telemetry_df, floatfmt=".3f")

    fig_caption = (
        f"**{meta.figure_label}.** {meta.title} for specimen `{meta.sample_id}` (`{source_name}`, "
        f"{orig_img.width} × {orig_img.height} px; {meta.site_context}). "
        f"**(a)** Unprocessed RGB input image"
        f"{' with dashed cyan region of interest (ROI) used for covariance/correlation sampling' if roi_px is not None else ''}. "
        f"**(b)** Enhanced output generated using DStretch `{cs}` decorrelation stretch "
        f"($s = {float(cfg['scale']):.1f}$, $c_{{\\text{{scale}}}} = {ds_res.scale_effective:.3f}$, "
        f"{basis_txt} basis)"
        f"{' overlaid with the ' + str(cfg['lut_name']) + ' ImageJ LUT' if cfg.get('lut_name', 'None') != 'None' else ''}. "
        f"**(c)** Comparison of 8-bit R, G, and B pixel intensity density distributions between original (dashed) "
        f"and enhanced (solid) images. "
        f"**(d)** Saturation-weighted hue angle distribution (0°–360°) of the enhanced output with principal "
        f"component variance explained ($\\lambda_1$: {metrics['var_explained_pct'][0]:.1f}%, "
        f"$\\lambda_2$: {metrics['var_explained_pct'][1]:.1f}%, "
        f"$\\lambda_3$: {metrics['var_explained_pct'][2]:.1f}%), inter-channel decorrelation "
        f"($|\\bar{{r}}|$: {metrics['mean_abs_corr_orig_rgb']:.3f} $\\rightarrow$ {metrics['mean_abs_corr_enh_rgb']:.3f}), "
        f"and mean CIE $\\Delta E^*_{{ab}} = {metrics['delta_e_mean']:.1f}$."
    )

    md = f"""# {meta.title}

- **Sample / Specimen ID:** {meta.sample_id}
- **Context:** {meta.site_context}
- **Author(s):** {meta.authors}{f" ({meta.affiliation})" if meta.affiliation else ""}
- **Citation Style:** {meta.journal_style}
- **Export Resolution:** {meta.dpi} DPI ({meta.column_layout})

---

## Materials and Methods (Draft Section)

{" ".join(steps_prose)}

---

## Figure Captions

{fig_caption}

- **Supplementary Fig. S1 (`chart_rgb_histogram`):** Paired 8-bit RGB channel intensity probability densities for the original input and enhanced output, annotated with per-channel means ($\\mu$) and standard deviations ($\\sigma$).
- **Supplementary Fig. S2 (`chart_hue_histogram`):** Saturation-weighted hue angle histogram (0°–360°, 120 bins) quantifying chromatic separation after decorrelation stretching.
- **Supplementary Fig. S3 (`chart_pca_eigenvalues`):** Principal component eigenvalue variance-explained spectrum ($\\lambda_1, \\lambda_2, \\lambda_3$) alongside the resulting 3×3 decorrelation transformation matrix $T$.
- **Supplementary Fig. S4 (`chart_channel_comparison`):** Per-channel (R, G, B, Luminance) mean $\\pm$ SD intensity comparison, RMS contrast gain ({metrics['contrast_gain_ratio']:.2f}×), and mean absolute inter-channel correlation reduction.

---

## Table 1. Complete Processing Pipeline Parameter Ledger

{params_md}

---

## Table 2. Quantitative Image Telemetry (Original vs. Enhanced)

{telemetry_md}

---

## References ({meta.journal_style})

{refs_md}
"""
    return md


def build_latex_section(
    source_name: str,
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    cfg: Dict[str, Any],
    ds_res: DStretchResult,
    metrics: Dict[str, Any],
    params_df: pd.DataFrame,
    telemetry_df: pd.DataFrame,
    meta: PublicationMetadata,
) -> str:
    """Generate ready-to-compile LaTeX section, booktabs tables, and figure environment."""
    def esc(val: Any) -> str:
        s = str(val)
        for a, b in [("\\", "\\textbackslash{}"), ("_", "\\_"), ("%", "\\%"), ("&", "\\&"), ("#", "\\#"), ("$", "\\$")]:
            s = s.replace(a, b)
        return s

    cs = str(cfg["colorspace"]).upper()
    tmat = ds_res.transform_matrix
    param_rows = "\n".join(
        f"    {esc(r.Stage)} & {esc(r.Parameter)} & {esc(r.Value)} \\\\"
        for r in params_df.itertuples(index=False)
    )
    telem_rows = "\n".join(
        f"    {esc(r.Metric)} & {r.Original:.3f} & {r.Enhanced:.3f} & {r[3]:+.3f} \\\\"
        for r in telemetry_df.itertuples(index=False)
    )

    return f"""% Scopus-Ready LaTeX Section generated by DStretch x ImageJ Studio
% Requires: \\usepackage{{graphicx,booktabs,amsmath}} and bibliography file references.bib

\\section{{Decorrelation Stretch Image Enhancement}}

Digital color enhancement of \\texttt{{{esc(source_name)}}} ({orig_img.width}$\\times${orig_img.height}~px) was performed using the Karhunen--Lo\\`eve decorrelation stretch framework \\cite{{gillespie1986,alley1996,harman2008,harman2015,lequellec2015}} integrated with ImageJ~1.51j8 \\cite{{schneider2012,rasband2018}} and CIE~$L^*a^*b^*$ colorimetry \\cite{{iso11664_4}}. In the \\texttt{{{esc(cs)}}} color space (user scale $s={float(cfg['scale']):.2f}$, effective $c_{{\\text{{scale}}}}={ds_res.scale_effective:.4f}$), pixel vectors $\\mathbf{{x}}$ were transformed via
\\begin{{equation}}
  \\mathbf{{x}}' = \\mathbf{{T}}(\\mathbf{{x}} - \\boldsymbol{{\\mu}}) + \\boldsymbol{{\\mu}} + \\boldsymbol{{\\delta}},
  \\quad
  \\mathbf{{T}} = \\begin{{bmatrix}}
    {tmat[0,0]:.4f} & {tmat[0,1]:.4f} & {tmat[0,2]:.4f} \\\\
    {tmat[1,0]:.4f} & {tmat[1,1]:.4f} & {tmat[1,2]:.4f} \\\\
    {tmat[2,0]:.4f} & {tmat[2,1]:.4f} & {tmat[2,2]:.4f}
  \\end{{bmatrix}}.
\\end{{equation}}

\\begin{{figure*}}[t]
  \\centering
  \\includegraphics[width=\\textwidth]{{figures/figure_composite_plate.pdf}}
  \\caption{{{esc(meta.title)} ({esc(meta.sample_id)}). (a) Original input; (b) DStretch \\texttt{{{esc(cs)}}} enhanced output; (c) RGB channel distributions; (d) saturation-weighted hue profile and PCA summary ($|\\bar{{r}}|$: {metrics['mean_abs_corr_orig_rgb']:.3f} $\\rightarrow$ {metrics['mean_abs_corr_enh_rgb']:.3f}, mean $\\Delta E^*_{{ab}}={metrics['delta_e_mean']:.2f}$).}}
  \\label{{fig:dstretch_plate}}
\\end{{figure*}}

\\begin{{table*}}[t]
  \\centering
  \\caption{{Complete processing pipeline parameter ledger for {esc(meta.sample_id)}.}}
  \\label{{tab:dstretch_params}}
  \\begin{{tabular}}{{lll}}
    \\toprule
    Stage & Parameter & Value \\\\
    \\midrule
{param_rows}
    \\bottomrule
  \\end{{tabular}}
\\end{{table*}}

\\begin{{table}}[t]
  \\centering
  \\caption{{Quantitative image telemetry comparing original and enhanced outputs.}}
  \\label{{tab:dstretch_telemetry}}
  \\begin{{tabular}}{{lrrr}}
    \\toprule
    Metric & Original & Enhanced & $\\Delta$ \\\\
    \\midrule
{telem_rows}
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""


def _b64_png(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def build_html_publication_report(
    meta: PublicationMetadata,
    params_df: pd.DataFrame,
    telemetry_df: pd.DataFrame,
    ds_res: DStretchResult,
    metrics: Dict[str, Any],
    citations: List[CitationEntry],
    methods_md: str,
    figure_pngs: Dict[str, bytes],
) -> str:
    """Build a self-contained, print/PDF-ready white-background HTML publication dossier."""
    refs = format_references_list(citations, meta.journal_style)
    refs_html = "\n".join(f"<li>{html_lib.escape(r)}</li>" for r in refs)

    param_rows = "\n".join(
        f"<tr><td>{html_lib.escape(str(r.Stage))}</td><td><strong>{html_lib.escape(str(r.Parameter))}</strong></td>"
        f"<td><code>{html_lib.escape(str(r.Value))}</code></td><td>{html_lib.escape(str(r.Notes))}</td></tr>"
        for r in params_df.itertuples(index=False)
    )
    telem_rows = "\n".join(
        f"<tr><td>{html_lib.escape(str(r.Metric))}</td><td>{r.Original:.3f}</td>"
        f"<td>{r.Enhanced:.3f}</td><td>{r[3]:+.3f}</td></tr>"
        for r in telemetry_df.itertuples(index=False)
    )

    def mat_html(mat: np.ndarray, row_labels: List[str], col_labels: List[str]) -> str:
        head = "".join(f"<th>{html_lib.escape(c)}</th>" for c in [""] + col_labels)
        body = ""
        for i, rl in enumerate(row_labels):
            cells = "".join(f"<td>{mat[i, j]:.4f}</td>" for j in range(3))
            body += f"<tr><th>{html_lib.escape(rl)}</th>{cells}</tr>"
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    t_mat_html = mat_html(ds_res.transform_matrix, ["Out 0", "Out 1", "Out 2"], ["In 0", "In 1", "In 2"])
    c_mat_html = mat_html(ds_res.correlation, ["Ch 0", "Ch 1", "Ch 2"], ["Ch 0", "Ch 1", "Ch 2"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html_lib.escape(meta.figure_label)} — {html_lib.escape(meta.title)}</title>
<style>
  @page {{ size: A4; margin: 16mm; }}
  body {{ font-family: Arial, Helvetica, sans-serif; color: #0f172a; background: #ffffff; max-width: 960px; margin: 24px auto; padding: 0 20px; line-height: 1.5; font-size: 10.5pt; }}
  h1 {{ font-size: 16pt; margin-bottom: 4px; border-bottom: 2px solid #0f172a; padding-bottom: 6px; }}
  h2 {{ font-size: 12.5pt; margin-top: 22px; border-bottom: 1px solid #cbd5e1; padding-bottom: 3px; color: #1e293b; }}
  .meta {{ font-size: 9.5pt; color: #334155; margin-bottom: 14px; }}
  .fig-box {{ border: 1px solid #cbd5e1; padding: 10px; margin: 12px 0; background: #ffffff; page-break-inside: avoid; }}
  .fig-box img {{ width: 100%; height: auto; display: block; }}
  .caption {{ font-size: 9.2pt; color: #1e293b; margin-top: 6px; }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 9pt; page-break-inside: avoid; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 5px 7px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; font-weight: 700; }}
  code {{ font-family: Consolas, monospace; font-size: 8.5pt; background: #f8fafc; padding: 1px 3px; }}
  ol.refs, ul.refs {{ font-size: 9pt; padding-left: 20px; }}
  .kpi-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 10px 0; }}
  .kpi {{ border: 1px solid #cbd5e1; padding: 8px; background: #f8fafc; }}
  .kpi .lbl {{ font-size: 7.5pt; text-transform: uppercase; color: #475569; }}
  .kpi .val {{ font-size: 11.5pt; font-weight: 700; color: #0f172a; }}
</style>
</head>
<body>
  <h1>{html_lib.escape(meta.title)}</h1>
  <div class="meta">
    <strong>Figure:</strong> {html_lib.escape(meta.figure_label)} &nbsp;|&nbsp;
    <strong>Sample ID:</strong> {html_lib.escape(meta.sample_id)} &nbsp;|&nbsp;
    <strong>Context:</strong> {html_lib.escape(meta.site_context)} &nbsp;|&nbsp;
    <strong>Author(s):</strong> {html_lib.escape(meta.authors)} &nbsp;|&nbsp;
    <strong>Style:</strong> {html_lib.escape(meta.journal_style)} ({meta.dpi} DPI)
  </div>

  <div class="kpi-row">
    <div class="kpi"><div class="lbl">Effective cscale</div><div class="val">{ds_res.scale_effective:.3f}</div></div>
    <div class="kpi"><div class="lbl">Decorrelation |r̄|</div><div class="val">{metrics['mean_abs_corr_orig_rgb']:.3f} → {metrics['mean_abs_corr_enh_rgb']:.3f}</div></div>
    <div class="kpi"><div class="lbl">Contrast Gain</div><div class="val">{metrics['contrast_gain_ratio']:.2f}×</div></div>
    <div class="kpi"><div class="lbl">Mean CIE ΔE*ab</div><div class="val">{metrics['delta_e_mean']:.2f}</div></div>
  </div>

  <h2>1. Composite Publication Plate ({html_lib.escape(meta.figure_label)})</h2>
  <div class="fig-box">
    <img src="{_b64_png(figure_pngs['composite_plate'])}" alt="Composite Plate" />
    <div class="caption"><strong>{html_lib.escape(meta.figure_label)}.</strong> {html_lib.escape(meta.title)} ({html_lib.escape(meta.sample_id)}). Panels (a)–(d) show the original input, DStretch ({html_lib.escape(ds_res.colorspace)}) + ImageJ output, RGB intensity distributions, and saturation-weighted hue profile with PCA metrics.</div>
  </div>

  <h2>2. Supplementary Analytical Charts</h2>
  <div class="grid-2">
    <div class="fig-box">
      <img src="{_b64_png(figure_pngs['chart_rgb'])}" alt="RGB Histograms" />
      <div class="caption"><strong>Fig. S1.</strong> Paired 8-bit RGB channel distributions.</div>
    </div>
    <div class="fig-box">
      <img src="{_b64_png(figure_pngs['chart_hue'])}" alt="Hue Histogram" />
      <div class="caption"><strong>Fig. S2.</strong> Saturation-weighted hue histogram (0°–360°).</div>
    </div>
    <div class="fig-box">
      <img src="{_b64_png(figure_pngs['chart_pca'])}" alt="PCA and Matrix" />
      <div class="caption"><strong>Fig. S3.</strong> Principal component variance explained &amp; 3×3 transform matrix.</div>
    </div>
    <div class="fig-box">
      <img src="{_b64_png(figure_pngs['chart_stats'])}" alt="Channel Statistics" />
      <div class="caption"><strong>Fig. S4.</strong> Channel mean ± SD comparison &amp; contrast gain.</div>
    </div>
  </div>

  <h2>3. Materials &amp; Methods (Auto-Generated Manuscript Draft)</h2>
  <pre style="white-space: pre-wrap; font-family: Arial, sans-serif; font-size: 9.5pt; background: #f8fafc; padding: 10px; border: 1px solid #cbd5e1;">{html_lib.escape(methods_md)}</pre>

  <h2>4. Table 1 — Complete Pipeline Parameter Ledger</h2>
  <table>
    <thead><tr><th>Stage</th><th>Parameter</th><th>Value</th><th>Notes</th></tr></thead>
    <tbody>{param_rows}</tbody>
  </table>

  <h2>5. Table 2 — Quantitative Image Telemetry</h2>
  <table>
    <thead><tr><th>Metric</th><th>Original</th><th>Enhanced</th><th>Delta (Enh - Orig)</th></tr></thead>
    <tbody>{telem_rows}</tbody>
  </table>

  <div class="grid-2">
    <div><h2>6a. 3×3 DStretch Transform Matrix</h2>{t_mat_html}</div>
    <div><h2>6b. Input Color-Space Correlation Matrix</h2>{c_mat_html}</div>
  </div>

  <h2>7. References ({html_lib.escape(meta.journal_style)})</h2>
  <ol class="refs">{refs_html}</ol>
</body>
</html>
"""


def render_graphical_abstract(
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    ds_res: DStretchResult,
    cfg: Dict[str, Any],
    metrics: Dict[str, Any],
    meta: PublicationMetadata,
    roi_px: Optional[Tuple[int, int, int, int]] = None,
) -> plt.Figure:
    """Render a 3-stage Scopus/Elsevier Graphical Abstract figure on a crisp white canvas."""
    orig_aligned = orig_img.convert("RGB").resize(enhanced_img.size, Image.Resampling.LANCZOS)
    cs = str(cfg.get("colorspace", "YDS")).upper()
    basis_lbl = "Covariance" if cfg.get("use_covariance", True) else "Correlation"

    with plt.rc_context(_apply_pub_rcparams()):
        fig = plt.figure(figsize=(9.2, 3.85), dpi=meta.dpi)
        gs = fig.add_gridspec(1, 3, width_ratios=[1.1, 1.05, 1.15], wspace=0.16)
        ax1 = fig.add_subplot(gs[0, 0])
        ax2 = fig.add_subplot(gs[0, 1])
        ax3 = fig.add_subplot(gs[0, 2])

        # Stage 1: Input Specimen
        ax1.imshow(np.asarray(orig_aligned))
        if roi_px is not None:
            x1, y1, x2, y2 = roi_px
            ax1.add_patch(Rectangle((x1, y1), x2 - x1, y2 - y1, linewidth=1.4, edgecolor="#0284c7", facecolor="none", linestyle="--"))
        ax1.set_title("1. Input Specimen", fontsize=9.5, fontweight="bold", pad=6)
        ax1.set_xlabel(f"{meta.sample_id} ({orig_img.width}x{orig_img.height} px)", fontsize=8)
        ax1.set_xticks([])
        ax1.set_yticks([])

        # Stage 2: Processing Engine Summary Card
        ax2.set_xlim(0, 1)
        ax2.set_ylim(0, 1)
        ax2.axis("off")
        ax2.add_patch(
            Rectangle((0.02, 0.06), 0.96, 0.88, facecolor="#f8fafc", edgecolor="#0284c7", linewidth=1.3)
        )
        ax2.text(0.50, 0.86, "2. DStretch x ImageJ Pipeline", ha="center", va="center", fontsize=9.2, fontweight="bold", color="#0f172a")
        ve = metrics["var_explained_pct"]
        pipeline_lines = (
            f"Color Space: {cs}\n"
            f"Scale s={float(cfg['scale']):.1f} (cscale={ds_res.scale_effective:.2f})\n"
            f"PCA Basis: {basis_lbl}\n"
            f"Pre-Filter: {cfg.get('ij_pre', 'None')}\n"
            f"Post-Filter: {cfg.get('ij_post', 'None')}\n"
            f"LUT: {cfg.get('lut_name', 'None')}\n"
            f"PC Var: {ve[0]:.1f}% / {ve[1]:.1f}% / {ve[2]:.1f}%"
        )
        ax2.text(0.50, 0.48, pipeline_lines, ha="center", va="center", fontsize=7.6, color="#1e293b", linespacing=1.45)

        # Stage 3: Enhanced Output + Quantitative Impact
        ax3.imshow(np.asarray(enhanced_img.convert("RGB")))
        ax3.set_title("3. Decorrelated Output", fontsize=9.5, fontweight="bold", pad=6)
        ax3.set_xlabel(
            f"|r| mean: {metrics['mean_abs_corr_orig_rgb']:.3f} -> {metrics['mean_abs_corr_enh_rgb']:.3f} | "
            f"Gain: {metrics['contrast_gain_ratio']:.2f}x | dE*ab: {metrics['delta_e_mean']:.1f}",
            fontsize=7.6,
            fontweight="bold",
            color="#0369a1",
        )
        ax3.set_xticks([])
        ax3.set_yticks([])

        fig.suptitle(f"Graphical Abstract: {meta.title}", fontsize=10.2, fontweight="bold", y=0.96)
        fig.subplots_adjust(left=0.03, right=0.97, top=0.84, bottom=0.14, wspace=0.16)
    return fig


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def _set_cell_margins(cell: Any, top: int = 80, bottom: int = 80, left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _new_a4_document(font_family: str = "Times New Roman", header_title: str = "") -> Document:
    """Create a blank MS Word document formatted on A4 (210x297 mm) with Heading 14pt and Body 12pt."""
    doc = Document()
    section = doc.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = Mm(25.4)
    section.bottom_margin = Mm(25.4)
    section.left_margin = Mm(25.4)
    section.right_margin = Mm(25.4)

    normal = doc.styles["Normal"]
    normal.font.name = font_family
    normal.font.size = Pt(12)
    normal.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
    normal.paragraph_format.line_spacing = 1.15
    normal.paragraph_format.space_after = Pt(6)

    for h_style_name in ("Heading 1", "Heading 2"):
        h_style = doc.styles[h_style_name]
        h_style.font.name = font_family
        h_style.font.size = Pt(14)
        h_style.font.bold = True
        h_style.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    if header_title:
        hdr = section.header.paragraphs[0]
        hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = hdr.add_run(header_title[:90])
        r.font.name = font_family
        r.font.size = Pt(10)
        r.font.italic = True
        r.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    return doc


def _add_h14(doc: Document, text: str, font_family: str, align: Optional[int] = None, space_before: int = 12, space_after: int = 6) -> Any:
    """Add a 14 pt bold heading paragraph."""
    p = doc.add_heading(level=1)
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    if align is not None:
        p.alignment = align
    run = p.add_run(text)
    run.font.name = font_family
    run.font.size = Pt(14)
    run.font.bold = True
    run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
    return p


def _add_p12(
    doc: Document,
    text: str,
    font_family: str,
    bold: bool = False,
    italic: bool = False,
    align: Optional[int] = None,
    space_after: int = 6,
) -> Any:
    """Add a 12 pt body paragraph."""
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if align is not None:
        p.alignment = align
    run = p.add_run(text)
    run.font.name = font_family
    run.font.size = Pt(12)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
    return p


def _add_bullet12(doc: Document, text: str, font_family: str, lead_bold: str = "") -> Any:
    """Add a 12 pt bulleted list paragraph."""
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    if lead_bold:
        rb = p.add_run(lead_bold)
        rb.font.name = font_family
        rb.font.size = Pt(12)
        rb.font.bold = True
    r = p.add_run(text)
    r.font.name = font_family
    r.font.size = Pt(12)
    return p


def _add_table12(
    doc: Document,
    headers: List[str],
    rows: List[List[str]],
    font_family: str,
    col_widths_mm: Optional[List[float]] = None,
) -> Any:
    """Add a bordered table with shaded header and 12 pt font across all cells."""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    hdr_cells = table.rows[0].cells
    for j, h_text in enumerate(headers):
        _set_cell_shading(hdr_cells[j], "E2E8F0")
        _set_cell_margins(hdr_cells[j])
        p = hdr_cells[j].paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(h_text)
        run.font.name = font_family
        run.font.size = Pt(12)
        run.font.bold = True
        if col_widths_mm and j < len(col_widths_mm):
            hdr_cells[j].width = Mm(col_widths_mm[j])

    for i, row_vals in enumerate(rows):
        row_cells = table.rows[i + 1].cells
        bg = "F8FAFC" if i % 2 == 1 else "FFFFFF"
        for j, val in enumerate(row_vals):
            _set_cell_shading(row_cells[j], bg)
            _set_cell_margins(row_cells[j])
            p = row_cells[j].paragraphs[0]
            p.paragraph_format.space_after = Pt(2)
            run = p.add_run(str(val))
            run.font.name = font_family
            run.font.size = Pt(12)
            if col_widths_mm and j < len(col_widths_mm):
                row_cells[j].width = Mm(col_widths_mm[j])

    doc.add_paragraph().paragraph_format.space_after = Pt(4)
    return table


def _add_figure12(doc: Document, img_bytes: bytes, caption: str, font_family: str, width_inches: float = 6.0) -> None:
    """Embed a high-resolution image centered on A4 with a 12 pt figure caption."""
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(6)
    p_img.paragraph_format.space_after = Pt(4)
    p_img.add_run().add_picture(io.BytesIO(img_bytes), width=Inches(width_inches))
    _add_p12(doc, caption, font_family=font_family, italic=False, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_after=10)


def _docx_to_bytes(doc: Document) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _plain_methods_narrative(
    source_name: str,
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    cfg: Dict[str, Any],
    ds_res: DStretchResult,
    metrics: Dict[str, Any],
    citations: List[CitationEntry],
    style: str,
    roi_px: Optional[Tuple[int, int, int, int]],
) -> List[str]:
    """Build clean plain-text Materials & Methods paragraphs suitable for MS Word."""
    cs = str(cfg["colorspace"]).upper()
    cs_family, cs_coeff = _describe_colorspace_formula(cs)
    cite_dstretch = _in_text_cite(["gillespie1986", "harman2008", "harman2015", "lequellec2015"], citations, style)
    cite_alley = _in_text_cite(["alley1996"], citations, style)
    cite_ij = _in_text_cite(["schneider2012", "rasband2018"], citations, style)
    cite_cie = _in_text_cite(["iso11664_4"], citations, style)
    cite_py = _in_text_cite(["harris2020", "virtanen2020", "hunter2007", "chandra2026"], citations, style)

    paragraphs: List[str] = []
    if cfg.get("ij_pre", "None") != "None":
        pre_op = str(cfg["ij_pre"])
        pre_p = cfg.get("ij_pre_params", {})
        rb_cite = f" {_in_text_cite(['sternberg1983'], citations, style)}" if "Rolling Ball" in pre_op else ""
        paragraphs.append(
            f"Prior to decorrelation stretching, the input specimen image ({source_name}, {orig_img.width} x "
            f"{orig_img.height} px) underwent pre-processing in ImageJ 1.51j8 {cite_ij} using {pre_op} "
            f"(parameters: {json.dumps(pre_p)}){rb_cite}."
        )
    if cfg.get("flatten_before"):
        paragraphs.append(
            f"Uneven spatial illumination was attenuated prior to stretching via low-frequency Gaussian "
            f"background subtraction (divisor = {float(cfg['flatten_div']):.1f})."
        )

    basis_txt = "covariance" if cfg.get("use_covariance", True) else "correlation"
    roi_txt = (
        f"an explicit region of interest (ROI) spanning pixel coordinates {roi_px}"
        if cfg.get("use_roi") and roi_px is not None
        else "the full image frame"
    )
    ve = metrics["var_explained_pct"]
    paragraphs.append(
        f"Decorrelation stretching was performed according to the Karhunen-Loeve principal component framework "
        f"{cite_dstretch} and the NASA JPL Algorithm Theoretical Basis formulation {cite_alley} implemented in "
        f"DStretch x ImageJ Studio {cite_py}. RGB pixel values were transformed into the {cs} color space "
        f"({cs_family}; constants: {cs_coeff}), and the 3 x 3 {basis_txt} matrix was estimated across {roi_txt}. "
        f"Eigendecomposition yielded principal component eigenvalues lambda_1 = {ds_res.eigenvalues[0]:.2f} "
        f"({ve[0]:.1f}%), lambda_2 = {ds_res.eigenvalues[1]:.2f} ({ve[1]:.1f}%), and "
        f"lambda_3 = {ds_res.eigenvalues[2]:.2f} ({ve[2]:.1f}%). Principal axes were equalized with user scale "
        f"s = {float(cfg['scale']):.2f} (effective c_scale = {ds_res.scale_effective:.4f}), axis boost "
        f"{cfg['boost']}, rotations {cfg['rot_deg']} deg, flip mode '{cfg['flip_mode']}', and "
        f"{'mapped back (V S V^T) to the input coordinate basis' if cfg.get('map_back', True) else 'retained in rotated PC space'}."
    )

    post_bits: List[str] = []
    if cfg.get("flatten_after"):
        post_bits.append(f"post-stretch illumination flattening (divisor = {float(cfg['flatten_div']):.1f})")
    if int(cfg.get("ysmooth", 1)) > 1:
        post_bits.append(f"YSmooth luminance box filtering (kernel = {cfg['ysmooth']} px)")
    if int(cfg.get("csmooth", 1)) > 1:
        post_bits.append(f"CSmooth chrominance box filtering (kernel = {cfg['csmooth']} px)")
    if cfg.get("auto_contrast"):
        post_bits.append(f"per-channel quantile auto-contrast clipping (fraction = {float(cfg['ac_frac']):.4f})")
    if cfg.get("color_balance"):
        post_bits.append(f"Planckian white balance (T = {cfg['cb_temp']} K, green multiplier = {float(cfg['cb_green']):.2f})")
    if (
        cfg.get("hue_shift", 0.0) != 0.0
        or cfg.get("sat_mul", 1.0) != 1.0
        or cfg.get("light_mul", 1.0) != 1.0
        or cfg.get("cyan_mul", 1.0) != 1.0
    ):
        post_bits.append(
            f"HSL adjustments (hue = {float(cfg['hue_shift']):.1f} deg, sat = {float(cfg['sat_mul']):.2f}x, "
            f"light = {float(cfg['light_mul']):.2f}x, cyan = {float(cfg['cyan_mul']):.2f}x)"
        )
    if cfg.get("invert"):
        post_bits.append("8-bit RGB channel inversion")
    if cfg.get("ij_post", "None") != "None":
        post_bits.append(f"ImageJ {cfg['ij_post']} ({json.dumps(cfg.get('ij_post_params', {}))})")
    if cfg.get("lut_name", "None") != "None":
        post_bits.append(
            f"ImageJ {cfg['lut_name']} LUT mapping on the {cfg['lut_channel']} channel at {cfg['lut_blend']}% opacity"
        )
    if float(cfg.get("final_blend", 100)) < 100.0:
        post_bits.append(f"final original-to-enhanced linear blending at {cfg['final_blend']}%")
    if post_bits:
        paragraphs.append("Post-stretch refinement consisted of " + "; ".join(post_bits) + ".")

    paragraphs.append(
        f"Quantitative image quality and color separation were evaluated in RGB and CIE 1976 L*a*b* color space "
        f"{cite_cie} across the full {enhanced_img.width} x {enhanced_img.height} px output. Every parameter, "
        f"transformation matrix, and diagnostic metric is logged in Table 1 and Table 2 to guarantee full "
        f"computational reproducibility."
    )
    return paragraphs


def build_docx_manuscript(
    source_name: str,
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    cfg: Dict[str, Any],
    ds_res: DStretchResult,
    metrics: Dict[str, Any],
    params_df: pd.DataFrame,
    telemetry_df: pd.DataFrame,
    citations: List[CitationEntry],
    meta: PublicationMetadata,
    figure_pngs: Dict[str, bytes],
    orig_png: bytes,
    enh_png: bytes,
    roi_px: Optional[Tuple[int, int, int, int]] = None,
) -> bytes:
    """Generate the complete Scopus-ready MS Word manuscript (A4, Heading 14pt, Text 12pt)."""
    ff = meta.word_font_family
    doc = _new_a4_document(font_family=ff, header_title=f"{meta.title} ({meta.sample_id})")
    cs = str(cfg["colorspace"]).upper()
    style = meta.journal_style

    # Title & Author Block
    _add_h14(doc, meta.title, ff, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=0, space_after=8)
    _add_p12(doc, meta.authors, ff, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    if meta.affiliation:
        _add_p12(doc, meta.affiliation, ff, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
    _add_p12(
        doc,
        f"Corresponding Author: {meta.corresponding_email} | Target Journal: {meta.target_journal}",
        ff,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=4,
    )
    _add_p12(
        doc,
        f"Sample ID: {meta.sample_id} ({source_name}, {orig_img.width} x {orig_img.height} px) | Context: {meta.site_context}",
        ff,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_after=10,
    )

    # Abstract
    _add_h14(doc, "Abstract", ff)
    _add_p12(
        doc,
        f"Subtle chromatic variations in weathered or low-contrast specimens ({meta.sample_id}; {meta.site_context}) "
        f"often remain obscured under standard RGB visualization due to high inter-channel correlation. Here, we apply "
        f"a reproducible multi-stage decorrelation stretch and ImageJ enhancement pipeline in DStretch x ImageJ Studio "
        f"using the {cs} color space (scale s = {float(cfg['scale']):.1f}, effective c_scale = {ds_res.scale_effective:.3f}). "
        f"Across the {enhanced_img.width} x {enhanced_img.height} px specimen image, mean absolute inter-channel RGB "
        f"correlation decreased from |r| = {metrics['mean_abs_corr_orig_rgb']:.3f} to {metrics['mean_abs_corr_enh_rgb']:.3f}, "
        f"root-mean-square (RMS) luminance contrast increased by {metrics['contrast_gain_ratio']:.2f}x "
        f"({metrics['rms_contrast_orig']:.2f} to {metrics['rms_contrast_enh']:.2f}), Shannon entropy shifted from "
        f"{metrics['entropy_orig_mean']:.3f} to {metrics['entropy_enh_mean']:.3f} bits/pixel, and mean perceptual "
        f"CIE Delta E*ab separation reached {metrics['delta_e_mean']:.2f} +/- {metrics['delta_e_std']:.2f} "
        f"(95th percentile = {metrics['delta_e_p95']:.2f}). All processing parameters, matrices, high-resolution "
        f"figures, and bibliographic citations are documented for full Scopus-compliant reproducibility.",
        ff,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    )
    _add_p12(doc, f"Keywords: {meta.keywords}", ff, italic=True, space_after=10)

    # 1. Introduction
    _add_h14(doc, "1. Introduction", ff)
    cite_intro = _in_text_cite(["gillespie1986", "harman2008", "lequellec2015"], citations, style)
    cite_ij = _in_text_cite(["schneider2012", "rasband2018"], citations, style)
    _add_p12(
        doc,
        f"Digital decorrelation stretching enhances subtle spectral and chromatic differences in highly correlated "
        f"imagery by diagonalizing the inter-channel covariance or correlation matrix via principal component "
        f"analysis (PCA), equalizing component variances, and rotating the stretched data back into the original "
        f"color coordinate system {cite_intro}. Originally formulated for multispectral remote sensing, Jon Harman's "
        f"DStretch plugin for ImageJ {cite_ij} established this approach as a standard non-destructive tool in "
        f"archaeology, rock art documentation, cultural heritage conservation, and geo/bio-imaging. However, "
        f"peer-reviewed reproducibility requires reporting exact transformation parameters, pre/post-filtering "
        f"operations, color-space constants, and quantitative separation metrics rather than qualitative visual "
        f"inspection alone.",
        ff,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    )

    # 2. Materials and Methods
    _add_h14(doc, "2. Materials and Methods", ff)
    for para_txt in _plain_methods_narrative(
        source_name, orig_img, enhanced_img, cfg, ds_res, metrics, citations, style, roi_px
    ):
        _add_p12(doc, para_txt, ff, align=WD_ALIGN_PARAGRAPH.JUSTIFY)

    # Table 1: Complete Parameter Ledger
    _add_h14(doc, "Table 1. Complete Processing Pipeline Parameter Ledger", ff)
    param_rows = [[str(r.Stage), str(r.Parameter), str(r.Value), str(r.Notes)] for r in params_df.itertuples(index=False)]
    _add_table12(doc, ["Stage", "Parameter", "Value", "Notes"], param_rows, ff, col_widths_mm=[30, 38, 45, 46])

    # 3. Results and Quantitative Telemetry
    _add_h14(doc, "3. Results and Quantitative Evaluation", ff)
    _add_p12(
        doc,
        f"The {cs} decorrelation pipeline substantially decoupled correlated RGB channels while preserving structural "
        f"clarity. Mean absolute inter-channel correlation changed from {metrics['mean_abs_corr_orig_rgb']:.3f} to "
        f"{metrics['mean_abs_corr_enh_rgb']:.3f} ({metrics['decorrelation_reduction_pct']:+.1f}% change), and RMS "
        f"luminance contrast increased from {metrics['rms_contrast_orig']:.2f} to {metrics['rms_contrast_enh']:.2f} "
        f"({metrics['contrast_gain_ratio']:.2f}x). Detailed channel-level statistics, entropy, and perceptual CIE "
        f"Delta E*ab displacements are reported in Table 2, and the derived 3 x 3 matrices are listed in Table 3.",
        ff,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    )

    _add_h14(doc, "Table 2. Quantitative Image Telemetry (Original vs. Enhanced)", ff)
    telem_rows = [
        [str(r.Metric), f"{r.Original:.3f}", f"{r.Enhanced:.3f}", f"{r[3]:+.3f}"]
        for r in telemetry_df.itertuples(index=False)
    ]
    _add_table12(doc, ["Metric", "Original", "Enhanced", "Delta (Enh - Orig)"], telem_rows, ff, col_widths_mm=[69, 30, 30, 30])

    _add_h14(doc, "Table 3. 3 x 3 DStretch Transform Matrix and Input Color-Space Correlation Matrix", ff)
    tmat = ds_res.transform_matrix
    cmat = ds_res.correlation
    mat_rows = [
        ["DStretch Transform T", f"Out {i}", f"{tmat[i,0]:.4f}", f"{tmat[i,1]:.4f}", f"{tmat[i,2]:.4f}"]
        for i in range(3)
    ] + [
        ["Input Color-Space Corr", f"Ch {i}", f"{cmat[i,0]:.4f}", f"{cmat[i,1]:.4f}", f"{cmat[i,2]:.4f}"]
        for i in range(3)
    ]
    _add_table12(doc, ["Matrix", "Row", "Col 0", "Col 1", "Col 2"], mat_rows, ff, col_widths_mm=[50, 22, 29, 29, 29])

    # Embedded Figures & Images
    _add_h14(doc, "Figures and Analytical Charts", ff)
    _add_figure12(
        doc,
        figure_pngs["composite_plate"],
        f"{meta.figure_label}. {meta.title} ({meta.sample_id}; {source_name}). (a) Original input; "
        f"(b) DStretch ({cs}, s = {float(cfg['scale']):.1f}) + ImageJ output; (c) RGB channel density distributions; "
        f"(d) saturation-weighted hue profile and PCA summary.",
        ff,
        width_inches=6.1,
    )
    _add_figure12(
        doc,
        orig_png,
        f"Fig. 2a. Full unprocessed input image ({source_name}, {orig_img.width} x {orig_img.height} px).",
        ff,
        width_inches=5.4,
    )
    _add_figure12(
        doc,
        enh_png,
        f"Fig. 2b. Full enhanced output image generated with DStretch {cs} + ImageJ pipeline ({enhanced_img.width} x {enhanced_img.height} px).",
        ff,
        width_inches=5.4,
    )
    _add_figure12(
        doc,
        figure_pngs["chart_rgb"],
        "Fig. 3. Paired 8-bit RGB channel intensity probability densities for original and enhanced images.",
        ff,
        width_inches=6.0,
    )
    _add_figure12(
        doc,
        figure_pngs["chart_hue"],
        "Fig. 4. Saturation-weighted hue angle histogram (0-360 deg, 120 bins) of the enhanced output.",
        ff,
        width_inches=6.0,
    )
    _add_figure12(
        doc,
        figure_pngs["chart_pca"],
        f"Fig. 5. Principal component eigenvalue spectrum ({cs}) and 3 x 3 decorrelation transform matrix heatmap.",
        ff,
        width_inches=6.0,
    )
    _add_figure12(
        doc,
        figure_pngs["chart_stats"],
        f"Fig. 6. Per-channel (R, G, B, Luminance) mean +/- SD comparison and contrast gain ({metrics['contrast_gain_ratio']:.2f}x).",
        ff,
        width_inches=6.0,
    )

    # 4. Conclusion
    _add_h14(doc, "4. Conclusion", ff)
    _add_p12(
        doc,
        f"The integrated DStretch ({cs}) and ImageJ 1.51j8 workflow provides a transparent, non-destructive, and "
        f"quantitatively verifiable enhancement of {meta.sample_id}. Reporting the complete parameter ledger (Table 1), "
        f"matrix coefficients (Table 3), and perceptual separation metrics (Table 2) establishes a reproducible "
        f"standard suitable for peer-reviewed Scopus-indexed archival publication.",
        ff,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    )

    # References
    _add_h14(doc, f"References ({meta.journal_style})", ff)
    for ref in format_references_list(citations, meta.journal_style):
        _add_p12(doc, ref, ff, space_after=4)

    return _docx_to_bytes(doc)


def build_docx_highlights(
    cfg: Dict[str, Any],
    ds_res: DStretchResult,
    metrics: Dict[str, Any],
    meta: PublicationMetadata,
) -> bytes:
    """Generate a separate Scopus Research Highlights MS Word document (A4, Heading 14pt, Text 12pt)."""
    ff = meta.word_font_family
    doc = _new_a4_document(font_family=ff, header_title="Research Highlights")
    cs = str(cfg["colorspace"]).upper()

    _add_h14(doc, "Research Highlights", ff, space_before=0, space_after=8)
    _add_p12(doc, f"Manuscript: {meta.title} ({meta.sample_id})", ff, italic=True, space_after=10)

    bullets = [
        f"Reproducible DStretch ({cs}) and ImageJ 1.51j8 enhancement workflow applied to {meta.sample_id}.",
        f"Mean inter-channel RGB correlation shifted from |r| = {metrics['mean_abs_corr_orig_rgb']:.3f} to {metrics['mean_abs_corr_enh_rgb']:.3f}.",
        f"RMS luminance contrast improved by {metrics['contrast_gain_ratio']:.2f}x with mean CIE Delta E*ab = {metrics['delta_e_mean']:.2f}.",
        f"Principal component variance explained: {metrics['var_explained_pct'][0]:.1f}%, {metrics['var_explained_pct'][1]:.1f}%, and {metrics['var_explained_pct'][2]:.1f}%.",
        "Complete parameter ledger, 3 x 3 transform matrices, and 300/600 DPI figures exported for full auditability.",
    ]
    for b in bullets:
        _add_bullet12(doc, b, ff)

    return _docx_to_bytes(doc)


def build_docx_graphical_abstract(
    cfg: Dict[str, Any],
    metrics: Dict[str, Any],
    meta: PublicationMetadata,
    ga_png: bytes,
) -> bytes:
    """Generate a separate Graphical Abstract MS Word document (A4, Heading 14pt, Text 12pt)."""
    ff = meta.word_font_family
    doc = _new_a4_document(font_family=ff, header_title="Graphical Abstract")
    cs = str(cfg["colorspace"]).upper()

    _add_h14(doc, "Graphical Abstract", ff, space_before=0, space_after=8)
    _add_p12(doc, meta.title, ff, bold=True, space_after=4)
    _add_p12(doc, f"Authors: {meta.authors}", ff, italic=True, space_after=10)

    _add_figure12(
        doc,
        ga_png,
        f"Graphical Abstract. Three-stage workflow combining specimen acquisition ({meta.sample_id}), "
        f"DStretch ({cs}, scale s = {float(cfg['scale']):.1f}) and ImageJ 1.51j8 processing, and quantitative "
        f"decorrelation verification (|r|: {metrics['mean_abs_corr_orig_rgb']:.3f} -> "
        f"{metrics['mean_abs_corr_enh_rgb']:.3f}; contrast gain: {metrics['contrast_gain_ratio']:.2f}x; "
        f"mean CIE Delta E*ab: {metrics['delta_e_mean']:.2f}).",
        ff,
        width_inches=6.2,
    )
    _add_p12(doc, f"Keywords: {meta.keywords}", ff, italic=True)
    return _docx_to_bytes(doc)


def build_docx_author_biography(meta: PublicationMetadata) -> bytes:
    """Generate a separate Author Biography MS Word document (A4, Heading 14pt, Text 12pt)."""
    ff = meta.word_font_family
    doc = _new_a4_document(font_family=ff, header_title="Author Biography")

    _add_h14(doc, "Author Biography", ff, space_before=0, space_after=10)
    _add_p12(doc, meta.authors, ff, bold=True, space_after=4)
    if meta.affiliation:
        _add_p12(doc, f"Affiliation: {meta.affiliation}", ff, space_after=4)
    _add_p12(doc, f"Email: {meta.corresponding_email}", ff, space_after=4)
    if meta.orcid:
        _add_p12(doc, f"ORCID: {meta.orcid}", ff, space_after=8)

    bio_text = meta.author_biography.strip()
    if not bio_text:
        aff_clause = f" at {meta.affiliation}" if meta.affiliation else ""
        bio_text = (
            f"{meta.authors} is a researcher{aff_clause} focusing on computational imaging, decorrelation "
            f"stretching, scientific visualization, and reproducible digital documentation of archaeological, "
            f"cultural heritage, and geological specimens. As the concept and design architect of DStretch x ImageJ "
            f"Studio, their work integrates Jon Harman's DStretch v8.02 color-space transformations with ImageJ "
            f"1.51j8 quantitative analytics to deliver transparent, peer-review-ready image enhancement workflows. "
            f"Contact: {meta.corresponding_email}."
        )
    _add_p12(doc, bio_text, ff, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
    return _docx_to_bytes(doc)


def build_docx_covering_letter(
    source_name: str,
    cfg: Dict[str, Any],
    metrics: Dict[str, Any],
    meta: PublicationMetadata,
) -> bytes:
    """Generate a separate Editorial Covering Letter MS Word document (A4, Heading 14pt, Text 12pt)."""
    ff = meta.word_font_family
    doc = _new_a4_document(font_family=ff, header_title="Covering Letter")
    today_str = dt.datetime.now().strftime("%B %d, %Y")
    cs = str(cfg["colorspace"]).upper()

    _add_h14(doc, "Covering Letter", ff, space_before=0, space_after=10)
    _add_p12(doc, f"Date: {today_str}", ff, space_after=8)
    _add_p12(doc, "To,", ff, space_after=2)
    _add_p12(doc, "The Editor-in-Chief,", ff, bold=True, space_after=2)
    _add_p12(doc, meta.target_journal, ff, italic=True, space_after=10)

    _add_p12(doc, f"Subject: Submission of Manuscript — \"{meta.title}\"", ff, bold=True, space_after=8)
    _add_p12(doc, "Dear Editor-in-Chief,", ff, space_after=8)

    _add_p12(
        doc,
        f"We are pleased to submit our manuscript entitled \"{meta.title}\" for consideration for publication in "
        f"{meta.target_journal}. This work presents a quantitative, fully reproducible decorrelation stretch and "
        f"ImageJ image enhancement study applied to specimen {meta.sample_id} ({source_name}; {meta.site_context}).",
        ff,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    )
    _add_p12(
        doc,
        f"Using the {cs} color space (scale s = {float(cfg['scale']):.1f}) within an integrated DStretch v8.02 and "
        f"ImageJ 1.51j8 pipeline, the workflow reduced mean inter-channel RGB correlation from "
        f"|r| = {metrics['mean_abs_corr_orig_rgb']:.3f} to {metrics['mean_abs_corr_enh_rgb']:.3f}, achieved a "
        f"{metrics['contrast_gain_ratio']:.2f}x RMS luminance contrast gain, and produced a mean CIE Delta E*ab "
        f"separation of {metrics['delta_e_mean']:.2f}. All processing parameters, 3 x 3 transformation matrices, "
        f"high-resolution figures ({meta.dpi} DPI), and primary software/methodological citations are provided in full.",
        ff,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    )
    _add_p12(
        doc,
        "We confirm that this manuscript is original, has not been published previously, and is not under "
        "consideration for publication elsewhere. All authors have approved the manuscript and declare no "
        "competing financial or non-financial conflicts of interest.",
        ff,
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    )
    _add_p12(doc, "Thank you for your time and consideration.", ff, space_after=12)
    _add_p12(doc, "Sincerely,", ff, space_after=10)
    _add_p12(doc, meta.authors, ff, bold=True, space_after=2)
    if meta.affiliation:
        _add_p12(doc, meta.affiliation, ff, space_after=2)
    _add_p12(doc, f"Corresponding Email: {meta.corresponding_email}", ff, space_after=2)
    if meta.orcid:
        _add_p12(doc, f"ORCID: {meta.orcid}", ff, space_after=2)

    return _docx_to_bytes(doc)


@dataclass
class PublicationPackage:
    """Container holding all generated Scopus publication artifacts in memory."""

    zip_bytes: bytes
    composite_plate_png: bytes
    graphical_abstract_png: bytes
    chart_rgb_png: bytes
    chart_hue_png: bytes
    chart_pca_png: bytes
    chart_stats_png: bytes
    manuscript_docx: bytes
    highlights_docx: bytes
    graphical_abstract_docx: bytes
    author_biography_docx: bytes
    covering_letter_docx: bytes
    methods_markdown: str
    latex_section: str
    html_report: str
    bibtex: str
    ris: str
    references_formatted: List[str]
    params_df: pd.DataFrame
    telemetry_df: pd.DataFrame
    metrics: Dict[str, Any]
    file_manifest: List[str]


def build_scopus_publication_package(
    source_name: str,
    orig_img: Image.Image,
    enhanced_img: Image.Image,
    cfg: Dict[str, Any],
    ds_res: DStretchResult,
    roi_px: Optional[Tuple[int, int, int, int]],
    meta: PublicationMetadata,
    include_pdf: bool = True,
    include_tiff: bool = True,
) -> PublicationPackage:
    """Generate the complete Scopus-ready publication bundle (figures, Word A4 docs, tables, citations, ZIP)."""
    metrics = compute_publication_metrics(orig_img, enhanced_img, ds_res, roi_px=roi_px)
    params_df = build_parameter_ledger(source_name, orig_img, enhanced_img, cfg, ds_res, roi_px, meta)
    telemetry_df = build_telemetry_dataframe(metrics)
    citations = select_active_citations(cfg)

    fig_plate = render_publication_composite_plate(orig_img, enhanced_img, ds_res, cfg, metrics, meta, roi_px=roi_px)
    fig_ga = render_graphical_abstract(orig_img, enhanced_img, ds_res, cfg, metrics, meta, roi_px=roi_px)
    fig_rgb = render_publication_rgb_chart(orig_img, enhanced_img, metrics, dpi=meta.dpi)
    fig_hue = render_publication_hue_chart(enhanced_img, dpi=meta.dpi)
    fig_pca = render_publication_pca_matrix_chart(ds_res, metrics, dpi=meta.dpi)
    fig_stats = render_publication_channel_stats_chart(metrics, dpi=meta.dpi)

    figs_map = {
        "figure_composite_plate": fig_plate,
        "graphical_abstract": fig_ga,
        "chart_rgb_histogram": fig_rgb,
        "chart_hue_histogram": fig_hue,
        "chart_pca_eigenvalues": fig_pca,
        "chart_channel_comparison": fig_stats,
    }

    png_bytes = {k: _fig_to_bytes(f, "png", meta.dpi) for k, f in figs_map.items()}
    pdf_bytes = {k: _fig_to_bytes(f, "pdf", meta.dpi) for k, f in figs_map.items()} if include_pdf else {}
    tiff_bytes = {k: _fig_to_bytes(f, "tiff", meta.dpi) for k, f in figs_map.items()} if include_tiff else {}

    for f in figs_map.values():
        plt.close(f)

    orig_aligned = orig_img.convert("RGB")
    orig_png_bytes = _img_to_bytes(orig_aligned, "PNG", meta.dpi)
    enh_png_bytes = _img_to_bytes(enhanced_img, "PNG", meta.dpi)

    methods_md = build_methods_and_captions_markdown(
        source_name, orig_img, enhanced_img, cfg, ds_res, metrics, params_df, telemetry_df, citations, meta, roi_px=roi_px
    )
    latex_tex = build_latex_section(
        source_name, orig_img, enhanced_img, cfg, ds_res, metrics, params_df, telemetry_df, meta
    )
    bibtex_str = build_bibtex(citations)
    ris_str = build_ris(citations)
    refs_list = format_references_list(citations, meta.journal_style)

    fig_pngs_dict = {
        "composite_plate": png_bytes["figure_composite_plate"],
        "chart_rgb": png_bytes["chart_rgb_histogram"],
        "chart_hue": png_bytes["chart_hue_histogram"],
        "chart_pca": png_bytes["chart_pca_eigenvalues"],
        "chart_stats": png_bytes["chart_channel_comparison"],
    }

    html_str = build_html_publication_report(
        meta=meta,
        params_df=params_df,
        telemetry_df=telemetry_df,
        ds_res=ds_res,
        metrics=metrics,
        citations=citations,
        methods_md=methods_md,
        figure_pngs=fig_pngs_dict,
    )

    manuscript_docx = build_docx_manuscript(
        source_name=source_name,
        orig_img=orig_img,
        enhanced_img=enhanced_img,
        cfg=cfg,
        ds_res=ds_res,
        metrics=metrics,
        params_df=params_df,
        telemetry_df=telemetry_df,
        citations=citations,
        meta=meta,
        figure_pngs=fig_pngs_dict,
        orig_png=orig_png_bytes,
        enh_png=enh_png_bytes,
        roi_px=roi_px,
    )
    highlights_docx = build_docx_highlights(cfg, ds_res, metrics, meta)
    ga_docx = build_docx_graphical_abstract(cfg, metrics, meta, png_bytes["graphical_abstract"])
    bio_docx = build_docx_author_biography(meta)
    cover_docx = build_docx_covering_letter(source_name, cfg, metrics, meta)

    json_payload = {
        "metadata": asdict(meta),
        "source_name": source_name,
        "parameters": params_df.to_dict(orient="records"),
        "telemetry": telemetry_df.to_dict(orient="records"),
        "eigenvalues": ds_res.eigenvalues.tolist(),
        "variance_explained_pct": metrics["var_explained_pct"].tolist(),
        "transform_matrix": ds_res.transform_matrix.tolist(),
        "input_colorspace_correlation": ds_res.correlation.tolist(),
        "input_colorspace_covariance": ds_res.covariance.tolist(),
        "output_rgb_correlation": metrics["enh"]["corr_matrix"].tolist(),
        "citations": [asdict(c) for c in citations],
    }

    zip_buf = io.BytesIO()
    manifest: List[str] = []
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        def add_bytes(rel_path: str, data: bytes) -> None:
            zf.writestr(rel_path, data)
            manifest.append(rel_path)

        # Raw & Processed Images (full input/output)
        add_bytes("images/image_original.png", orig_png_bytes)
        add_bytes("images/image_enhanced_output.png", enh_png_bytes)
        if include_tiff:
            add_bytes("images/image_original.tiff", _img_to_bytes(orig_aligned, "TIFF", meta.dpi))
            add_bytes("images/image_enhanced_output.tiff", _img_to_bytes(enhanced_img, "TIFF", meta.dpi))

        # Publication Figures & Charts
        for name, data in png_bytes.items():
            add_bytes(f"figures/{name}_{meta.dpi}dpi.png", data)
        for name, data in pdf_bytes.items():
            add_bytes(f"figures/{name}.pdf", data)
        for name, data in tiff_bytes.items():
            add_bytes(f"figures/{name}_{meta.dpi}dpi.tiff", data)

        # MS Word A4 Submission Documents (Heading 14pt, Body 12pt)
        add_bytes("word/manuscript_scopus_a4.docx", manuscript_docx)
        add_bytes("word/highlights.docx", highlights_docx)
        add_bytes("word/graphical_abstract.docx", ga_docx)
        add_bytes("word/author_biography.docx", bio_docx)
        add_bytes("word/covering_letter.docx", cover_docx)

        # Tables & JSON
        add_bytes("tables/parameters_ledger.csv", params_df.to_csv(index=False).encode("utf-8"))
        add_bytes("tables/telemetry_metrics.csv", telemetry_df.to_csv(index=False).encode("utf-8"))

        mat_buf = io.StringIO()
        writer = csv.writer(mat_buf)
        writer.writerow(["Matrix", "Row", "Col0", "Col1", "Col2"])
        for r_idx in range(3):
            writer.writerow(["DStretch_Transform_3x3", f"Out{r_idx}", *ds_res.transform_matrix[r_idx].tolist()])
        for r_idx in range(3):
            writer.writerow(["Input_ColorSpace_Correlation_3x3", f"Ch{r_idx}", *ds_res.correlation[r_idx].tolist()])
        for r_idx in range(3):
            writer.writerow(["Output_RGB_Correlation_3x3", f"Ch{r_idx}", *metrics["enh"]["corr_matrix"][r_idx].tolist()])
        writer.writerow(["Eigenvalues", "Lambda", *ds_res.eigenvalues.tolist()])
        writer.writerow(["Variance_Explained_Pct", "Pct", *metrics["var_explained_pct"].tolist()])
        add_bytes("tables/matrices_and_eigenvalues.csv", mat_buf.getvalue().encode("utf-8"))
        add_bytes("tables/parameters_and_metrics.json", json.dumps(json_payload, indent=2).encode("utf-8"))

        # Manuscript & Report
        add_bytes("manuscript/manuscript_methods_and_captions.md", methods_md.encode("utf-8"))
        add_bytes("manuscript/manuscript_section.tex", latex_tex.encode("utf-8"))
        add_bytes("manuscript/publication_report.html", html_str.encode("utf-8"))

        # Bibliography
        add_bytes("bibliography/references.bib", bibtex_str.encode("utf-8"))
        add_bytes("bibliography/references.ris", ris_str.encode("utf-8"))
        add_bytes("bibliography/references_formatted.txt", ("\n".join(refs_list) + "\n").encode("utf-8"))

    return PublicationPackage(
        zip_bytes=zip_buf.getvalue(),
        composite_plate_png=png_bytes["figure_composite_plate"],
        graphical_abstract_png=png_bytes["graphical_abstract"],
        chart_rgb_png=png_bytes["chart_rgb_histogram"],
        chart_hue_png=png_bytes["chart_hue_histogram"],
        chart_pca_png=png_bytes["chart_pca_eigenvalues"],
        chart_stats_png=png_bytes["chart_channel_comparison"],
        manuscript_docx=manuscript_docx,
        highlights_docx=highlights_docx,
        graphical_abstract_docx=ga_docx,
        author_biography_docx=bio_docx,
        covering_letter_docx=cover_docx,
        methods_markdown=methods_md,
        latex_section=latex_tex,
        html_report=html_str,
        bibtex=bibtex_str,
        ris=ris_str,
        references_formatted=refs_list,
        params_df=params_df,
        telemetry_df=telemetry_df,
        metrics=metrics,
        file_manifest=manifest,
    )


def save_publication_package_to_folder(pkg: PublicationPackage, target_dir: Path) -> Path:
    """Extract a PublicationPackage ZIP directly to a folder on disk for immediate inspection."""
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(pkg.zip_bytes), "r") as zf:
        zf.extractall(target_dir)
    return target_dir

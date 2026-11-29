"""Pure-Python vectorized DStretch v8.02 decorrelation stretch and enhancement engine.

Implements Jon Harman's DStretch color spaces (Y-spaces, L-spaces, RGB, CRGB, RGB0, LABI),
decorrelation stretch (covariance/correlation, ROI statistics, axis rotations & flips),
and DStretch post-processing utilities using NumPy, SciPy, and Pillow.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
from typing import Dict, Optional, Tuple
import numpy as np
from PIL import Image, ImageOps
from scipy.ndimage import gaussian_filter, uniform_filter

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIC_SUPPORTED = True
except ImportError:
    pillow_heif = None  # type: ignore[assignment]
    HEIC_SUPPORTED = False


# YXX color-space multiplier presets (muly, mulu, mulv) from DStretch v8.02
YXX_PRESETS: Dict[str, Tuple[float, float, float]] = {
    "YDS": (1.0, 0.5, 1.0),
    "YBR": (1.0, 0.8, 0.4),
    "YBK": (1.5, 0.2, 1.6),
    "YRE": (8.0, 1.0, 0.4),
    "YRD": (2.0, 1.0, 0.4),
    "YYE": (2.0, 2.0, 1.0),
    "YWE": (1.5, 1.6, 0.2),
    "YBL": (1.5, 0.4, 2.0),
    "YBG": (2.0, 1.0, 1.7),
    "YDT": (1.75, 0.6, 1.0),
    "YUV": (0.7, 1.0, 1.0),
}

# LXX color-space multiplier presets (mul1, mul2, mula, mulb) from DStretch v8.02
LXX_PRESETS: Dict[str, Tuple[float, float, float, float]] = {
    "LAB": (0.5, 0.5, 1.0, 1.0),
    "LDS": (0.5, 0.5, 0.9, 0.5),
    "LRE": (0.5, 0.5, 0.5, 1.0),
    "LRD": (0.5, 0.5, 0.8, 1.2),
    "LBK": (0.5, 0.5, 1.1, 0.6),
    "LYE": (0.2, 0.2, 1.0, 2.0),
    "LBL": (0.5, 0.5, 1.2, 1.0),
    "LWE": (0.5, 0.5, 1.0, 1.4),
}

# Built-in fixed 3x3 matrices from DStretch v8.02
FIXED_MATRICES: Dict[str, Tuple[str, np.ndarray]] = {
    "CRGB": (
        "RGB",
        np.array(
            [
                [0.37, 0.34, 0.30],
                [-3.80, 7.70, -4.00],
                [-1.80, 0.22, 2.00],
            ],
            dtype=np.float64,
        ),
    ),
    "RGB0": (
        "RGB",
        np.array(
            [
                [0.38, 0.32, 0.33],
                [-2.30, 3.20, -0.42],
                [-0.47, -0.76, 2.43],
            ],
            dtype=np.float64,
        ),
    ),
    "LABI": (
        "LAB",
        np.array(
            [
                [0.21, 4.64, -0.64],
                [-0.85, 0.05, 0.09],
                [0.34, 0.42, 3.13],
            ],
            dtype=np.float64,
        ),
    ),
}

COLORSPACE_DESCRIPTIONS: Dict[str, str] = {
    "YDS": "General purpose YUV-based stretch (balanced, great starting point)",
    "YRE": "Strong red pigment enhancement (pictographs, ochre)",
    "YRD": "Moderate red pigment enhancement with natural contrast",
    "YBR": "Yellow & blue-red separation",
    "YBK": "Black / charcoal & dark pigment enhancement",
    "YYE": "Yellow & white pigment enhancement",
    "YWE": "White / pale pigment enhancement",
    "YBL": "Blue & dark mineral pigment enhancement",
    "YBG": "Blue-green / cyan pigment enhancement",
    "YDT": "Deep tones & faint dark-red enhancement",
    "YUV": "Standard YUV decorrelation stretch",
    "LAB": "CIE L*a*b* perceptual decorrelation stretch",
    "LDS": "L*a*b* general-purpose variant (high detail, low noise)",
    "LRE": "L*a*b* red-tuned perceptual stretch",
    "LRD": "L*a*b* subtle red & magenta stretch",
    "LBK": "L*a*b* black / charcoal stretch",
    "LYE": "L*a*b* yellow pigment stretch",
    "LBL": "L*a*b* blue pigment stretch",
    "LWE": "L*a*b* white pigment stretch",
    "RGB": "Direct RGB principal-component decorrelation",
    "CRGB": "Fixed RGB matrix tuned for red pictographs",
    "RGB0": "Fixed general-purpose RGB enhancement matrix",
    "LABI": "Fixed L*a*b* red/ochre enhancement matrix",
}

ALL_COLORSPACES = list(COLORSPACE_DESCRIPTIONS.keys())
QUICK_GALLERY_PRESETS = [
    "YDS", "YRE", "YRD", "YBR", "YBK", "YYE",
    "YWE", "YBL", "LAB", "LDS", "LRE", "LRD",
    "RGB", "CRGB", "RGB0", "LABI",
]


@dataclass
class DStretchResult:
    """Container for a DStretch output image and diagnostic telemetry."""

    image: Image.Image
    colorspace: str
    mean: np.ndarray
    covariance: np.ndarray
    correlation: np.ndarray
    eigenvalues: np.ndarray
    eigenvectors: np.ndarray
    transform_matrix: np.ndarray
    scale_effective: float


def _srgb_to_linear(arr01: np.ndarray) -> np.ndarray:
    """Convert sRGB [0, 1] to linear RGB."""
    return np.where(arr01 > 0.04045, ((arr01 + 0.055) / 1.055) ** 2.4, arr01 / 12.92)


def _linear_to_srgb(arr01: np.ndarray) -> np.ndarray:
    """Convert linear RGB [0, 1] to sRGB [0, 1]."""
    clipped = np.clip(arr01, 0.0, 1.0)
    return np.where(clipped > 0.0031308, 1.055 * (clipped ** (1.0 / 2.4)) - 0.055, 12.92 * clipped)


def _xyz_f(t: np.ndarray) -> np.ndarray:
    """CIE Lab nonlinear transfer function."""
    return np.where(t > 0.008856, np.cbrt(np.maximum(t, 0.0)), 7.787 * t + 16.0 / 116.0)


def _xyz_finv(f: np.ndarray) -> np.ndarray:
    """Inverse CIE Lab nonlinear transfer function."""
    f3 = f ** 3
    return np.where(f3 > 0.008856, f3, (f - 16.0 / 116.0) / 7.787)


def rgb_to_yxx(rgb: np.ndarray, muly: float, mulu: float, mulv: float) -> np.ndarray:
    """Convert RGB [0..255] float array (..., 3) into DStretch YXX coordinates."""
    r = rgb[..., 0]
    g = rgb[..., 1]
    b = rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    c1 = muly * (b - mulu * y)
    c2 = muly * (r - mulv * y)
    return np.stack([y, c1, c2], axis=-1)


def yxx_to_rgb(yxx: np.ndarray, muly: float, mulu: float, mulv: float) -> np.ndarray:
    """Convert DStretch YXX coordinates back to RGB [0..255] float array."""
    y = yxx[..., 0]
    c1 = yxx[..., 1]
    c2 = yxx[..., 2]
    r = c2 / muly + mulv * y
    b = c1 / muly + mulu * y
    g = (y - 0.299 * r - 0.114 * b) / 0.587
    return np.stack([r, g, b], axis=-1)


def rgb_to_lxx(rgb: np.ndarray, mul1: float, mul2: float, mula: float, mulb: float) -> np.ndarray:
    """Convert RGB [0..255] float array into DStretch LXX (CIE Lab variant) coordinates."""
    lin = _srgb_to_linear(np.clip(rgb, 0.0, 255.0) / 255.0)
    # Standard D65 sRGB -> XYZ (scaled 0..100)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) * 100.0
    y = (0.2126 * r + 0.7152 * g + 0.0722 * b) * 100.0
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) * 100.0

    fx = _xyz_f(x / 95.047)
    fy = _xyz_f(y / 100.000)
    fz = _xyz_f(z / 108.883)

    l_star = 116.0 * fy - 16.0
    a_star = (250.0 / mul1) * (fx - mula * fy)
    b_star = (100.0 / mul2) * (mulb * fy - fz)
    return np.stack([l_star, a_star, b_star], axis=-1)


def lxx_to_rgb(lxx: np.ndarray, mul1: float, mul2: float, mula: float, mulb: float) -> np.ndarray:
    """Convert DStretch LXX coordinates back to RGB [0..255] float array."""
    l_star = lxx[..., 0]
    a_star = lxx[..., 1]
    b_star = lxx[..., 2]

    fy = (l_star + 16.0) / 116.0
    fx = mula * fy + mul1 * a_star * 0.004
    fz = mulb * fy - mul2 * b_star * 0.01

    x = 95.047 * _xyz_finv(fx)
    y = 100.000 * _xyz_finv(fy)
    z = 108.883 * _xyz_finv(fz)

    # XYZ (0..100) -> linear RGB (0..1)
    r_lin = (3.2406 * x - 1.5372 * y - 0.4986 * z) / 100.0
    g_lin = (-0.9689 * x + 1.8758 * y + 0.0415 * z) / 100.0
    b_lin = (0.0557 * x - 0.2040 * y + 1.0570 * z) / 100.0
    lin = np.stack([r_lin, g_lin, b_lin], axis=-1)
    return _linear_to_srgb(lin) * 255.0


def _to_colorspace(rgb: np.ndarray, colorspace: str) -> np.ndarray:
    cs = colorspace.upper()
    if cs == "RGB":
        return rgb.copy()
    if cs in YXX_PRESETS:
        return rgb_to_yxx(rgb, *YXX_PRESETS[cs])
    if cs in LXX_PRESETS:
        return rgb_to_lxx(rgb, *LXX_PRESETS[cs])
    if cs in FIXED_MATRICES:
        base, _ = FIXED_MATRICES[cs]
        return _to_colorspace(rgb, base)
    raise ValueError(f"Unsupported DStretch colorspace: {colorspace}")


def _from_colorspace(data: np.ndarray, colorspace: str) -> np.ndarray:
    cs = colorspace.upper()
    if cs == "RGB":
        return data
    if cs in YXX_PRESETS:
        return yxx_to_rgb(data, *YXX_PRESETS[cs])
    if cs in LXX_PRESETS:
        return lxx_to_rgb(data, *LXX_PRESETS[cs])
    if cs in FIXED_MATRICES:
        base, _ = FIXED_MATRICES[cs]
        return _from_colorspace(data, base)
    raise ValueError(f"Unsupported DStretch colorspace: {colorspace}")


def _effective_cscale(colorspace: str, scale: float, use_covariance: bool) -> float:
    """Match DStretch adjustScale() normalization across Y, L, and RGB spaces."""
    cs = colorspace.upper()
    is_l_space = cs in LXX_PRESETS
    if use_covariance:
        cscale = 3.0 * scale
        if is_l_space:
            cscale /= 2.0
    else:
        cscale = scale / 10.0
        if is_l_space:
            cscale *= 2.0
    return float(cscale)


def _rotation_matrix_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    """Build 3D rotation matrix matching DStretch Boost Stretch X/Y/Z rot angles."""
    mat = np.eye(3, dtype=np.float64)
    if rx_deg != 0.0:
        rad = np.deg2rad(rx_deg)
        c, s = np.cos(rad), np.sin(rad)
        rx = np.array([[1.0, 0.0, 0.0], [0.0, c, s], [0.0, -s, c]], dtype=np.float64)
        mat = mat @ rx
    if ry_deg != 0.0:
        rad = np.deg2rad(ry_deg)
        c, s = np.cos(rad), np.sin(rad)
        ry = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)
        mat = mat @ ry
    if rz_deg != 0.0:
        rad = np.deg2rad(rz_deg)
        c, s = np.cos(rad), np.sin(rad)
        rz = np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        mat = mat @ rz
    return mat


def apply_dstretch(
    image: Image.Image,
    colorspace: str = "YDS",
    scale: float = 10.0,
    use_covariance: bool = True,
    map_back: bool = True,
    roi: Optional[Tuple[int, int, int, int]] = None,
    boost: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    rot_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    flip_mode: str = "No Flip",
    mean_offset: Tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> DStretchResult:
    """Apply DStretch decorrelation stretch to a PIL Image and return result + telemetry."""
    rgb_img = image.convert("RGB")
    rgb = np.asarray(rgb_img, dtype=np.float64)
    h, w, _ = rgb.shape
    cs = colorspace.upper()

    cs_full = _to_colorspace(rgb, cs)

    if roi is not None:
        x1, y1, x2, y2 = roi
        x1 = max(0, min(w - 1, int(x1)))
        y1 = max(0, min(h - 1, int(y1)))
        x2 = max(x1 + 1, min(w, int(x2)))
        y2 = max(y1 + 1, min(h, int(y2)))
        sample = cs_full[y1:y2, x1:x2, :].reshape(-1, 3)
    else:
        sample = cs_full.reshape(-1, 3)

    mean = sample.mean(axis=0)
    if sample.shape[0] > 1:
        cov = np.cov(sample, rowvar=False, ddof=1)
    else:
        cov = np.eye(3, dtype=np.float64)

    stds = np.sqrt(np.maximum(np.diag(cov), 1e-12))
    corr = cov / np.outer(stds, stds)

    cscale = _effective_cscale(cs, scale, use_covariance)

    if cs in FIXED_MATRICES:
        _, rot = FIXED_MATRICES[cs]
        eigvals = np.maximum(np.diag(cov), 1e-8)
        eigvecs = np.eye(3, dtype=np.float64)
        # Apply fixed matrix centered around 128 in RGB or LAB offset
        if cs in ("CRGB", "RGB0"):
            center = np.array([128.0, 128.0, 128.0])
            out_cs = (cs_full - mean) @ rot.T + center + np.asarray(mean_offset, dtype=np.float64)
        else:
            out_cs = (cs_full - mean) @ rot.T + mean + np.asarray(mean_offset, dtype=np.float64)
    else:
        target_mat = cov if use_covariance else corr
        eigvals, eigvecs = np.linalg.eigh(target_mat)
        # Sort descending like DStretch Eigen solver
        order = np.argsort(eigvals)[::-1]
        eigvals = np.maximum(np.abs(eigvals[order]), 1e-8)
        eigvecs = eigvecs[:, order]

        b = np.array(boost, dtype=np.float64)
        rx, ry, rz = rot_deg
        if flip_mode == "X-Y flip":
            rx, ry, rz = 0.0, 0.0, -90.0
            b = np.array([np.sqrt(eigvals[0] / eigvals[1]), np.sqrt(eigvals[1] / eigvals[0]), 1.0])
        elif flip_mode == "Y-Z flip":
            rx, ry, rz = 90.0, 0.0, 0.0
            b = np.array([1.0, np.sqrt(eigvals[1] / eigvals[2]), np.sqrt(eigvals[2] / eigvals[1])])
        elif flip_mode == "X-Z flip":
            rx, ry, rz = 0.0, 90.0, 0.0
            b = np.array([np.sqrt(eigvals[0] / eigvals[2]), 1.0, np.sqrt(eigvals[2] / eigvals[0])])

        v_rot = eigvecs @ _rotation_matrix_xyz(rx, ry, rz)
        stretch_diag = (cscale * b) / np.sqrt(eigvals)
        if not use_covariance:
            stretch_diag = stretch_diag / stds
        s_mat = np.diag(stretch_diag)
        if map_back:
            rot = v_rot @ s_mat @ v_rot.T
        else:
            rot = s_mat @ v_rot.T

        target_mean = mean + np.asarray(mean_offset, dtype=np.float64)
        out_cs = (cs_full - mean) @ rot.T + target_mean

    out_rgb = _from_colorspace(out_cs, cs)
    out_u8 = np.clip(np.rint(out_rgb), 0, 255).astype(np.uint8)
    return DStretchResult(
        image=Image.fromarray(out_u8, mode="RGB"),
        colorspace=cs,
        mean=mean,
        covariance=cov,
        correlation=corr,
        eigenvalues=eigvals,
        eigenvectors=eigvecs,
        transform_matrix=rot,
        scale_effective=cscale,
    )


def flatten_illumination(image: Image.Image, divisor: float = 10.0, sigma: Optional[float] = None) -> Image.Image:
    """DStretch Flatten: suppress uneven illumination using low-frequency background subtraction."""
    arr = np.asarray(image.convert("RGB"), dtype=np.float64)
    h, w, _ = arr.shape
    if sigma is None:
        sigma = max(4.0, min(h, w) / max(divisor, 1.0))
    bg = np.stack([gaussian_filter(arr[..., c], sigma=sigma) for c in range(3)], axis=-1)
    mean_bg = bg.mean(axis=(0, 1), keepdims=True)
    flat = arr - bg + mean_bg
    return Image.fromarray(np.clip(np.rint(flat), 0, 255).astype(np.uint8), mode="RGB")


def auto_contrast(image: Image.Image, clip_frac: float = 0.001) -> Image.Image:
    """DStretch Auto Contrast: stretch each channel between lower and upper quantiles."""
    arr = np.asarray(image.convert("RGB"), dtype=np.float64)
    q_low = np.clip(clip_frac * 100.0, 0.0, 20.0)
    q_high = 100.0 - q_low
    out = np.empty_like(arr)
    for c in range(3):
        lo, hi = np.percentile(arr[..., c], [q_low, q_high])
        if hi > lo:
            out[..., c] = (arr[..., c] - lo) * (255.0 / (hi - lo))
        else:
            out[..., c] = arr[..., c]
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8), mode="RGB")


def _kelvin_to_rgb_gains(temp_k: float) -> Tuple[float, float, float]:
    """Approximate Planckian locus color temperature RGB multipliers (Tanner Helland curve)."""
    t = np.clip(temp_k, 1500.0, 15000.0) / 100.0
    if t <= 66.0:
        r = 255.0
        g = 99.4708025861 * np.log(t) - 161.1195681661
        b = 0.0 if t <= 19.0 else 138.5177312231 * np.log(t - 10.0) - 305.0447927307
    else:
        r = 329.698727446 * ((t - 60.0) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60.0) ** -0.0755148492)
        b = 255.0
    rgb = np.clip(np.array([r, g, b]), 1.0, 255.0) / 255.0
    # Normalize around neutral white 6500K reference
    return float(1.0 / rgb[0]), float(1.0 / rgb[1]), float(1.0 / rgb[2])


def color_balance(image: Image.Image, temp_k: float = 6600.0, green_mul: float = 1.0) -> Image.Image:
    """DStretch Color Balance: white balance by color temperature (K) and green tint multiplier."""
    arr = np.asarray(image.convert("RGB"), dtype=np.float64)
    gr, gg, gb = _kelvin_to_rgb_gains(temp_k)
    r_ref, g_ref, b_ref = _kelvin_to_rgb_gains(6600.0)
    gains = np.array([gr / r_ref, (gg / g_ref) * green_mul, gb / b_ref], dtype=np.float64)
    balanced = arr * gains
    # Preserve average luminance
    orig_lum = (0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]).mean() + 1e-6
    new_lum = (0.299 * balanced[..., 0] + 0.587 * balanced[..., 1] + 0.114 * balanced[..., 2]).mean() + 1e-6
    balanced *= orig_lum / new_lum
    return Image.fromarray(np.clip(np.rint(balanced), 0, 255).astype(np.uint8), mode="RGB")


def _rgb_to_hsl(arr01: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    r, g, b = arr01[..., 0], arr01[..., 1], arr01[..., 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin
    l = (cmax + cmin) * 0.5

    s = np.zeros_like(l)
    mask = delta > 1e-8
    denom = 1.0 - np.abs(2.0 * l - 1.0)
    s[mask] = np.clip(delta[mask] / np.maximum(denom[mask], 1e-8), 0.0, 1.0)

    h = np.zeros_like(l)
    rm = mask & (cmax == r)
    gm = mask & (cmax == g)
    bm = mask & (cmax == b)
    h[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6.0
    h[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2.0
    h[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4.0
    h = (h * 60.0) % 360.0
    return h, s, l


def _hsl_to_rgb(h: np.ndarray, s: np.ndarray, l: np.ndarray) -> np.ndarray:
    c = (1.0 - np.abs(2.0 * l - 1.0)) * s
    hp = (h % 360.0) / 60.0
    x = c * (1.0 - np.abs((hp % 2.0) - 1.0))
    m = l - c * 0.5

    z = np.zeros_like(c)
    r = np.zeros_like(c)
    g = np.zeros_like(c)
    b = np.zeros_like(c)

    conds = [
        (hp >= 0) & (hp < 1),
        (hp >= 1) & (hp < 2),
        (hp >= 2) & (hp < 3),
        (hp >= 3) & (hp < 4),
        (hp >= 4) & (hp < 5),
        (hp >= 5) & (hp < 6),
    ]
    vals = [(c, x, z), (x, c, z), (z, c, x), (z, x, c), (x, z, c), (c, z, x)]
    for cond, (rv, gv, bv) in zip(conds, vals):
        r[cond] = rv[cond]
        g[cond] = gv[cond]
        b[cond] = bv[cond]

    return np.clip(np.stack([r + m, g + m, b + m], axis=-1), 0.0, 1.0)


def adjust_colors(
    image: Image.Image,
    hue_shift_deg: float = 0.0,
    sat_mul: float = 1.0,
    light_mul: float = 1.0,
    cyan_mul: float = 1.0,
) -> Image.Image:
    """DStretch Hue Shift & Adj Colors (HSL + cyan channel attenuation/boost)."""
    arr01 = np.asarray(image.convert("RGB"), dtype=np.float64) / 255.0
    h, s, l = _rgb_to_hsl(arr01)
    h = (h + hue_shift_deg) % 360.0
    s = np.clip(s * sat_mul, 0.0, 1.0)
    l = np.clip(l * light_mul, 0.0, 1.0)
    out = _hsl_to_rgb(h, s, l)
    if cyan_mul != 1.0:
        # Adjust cyan hues (150..210 deg) saturation selectively
        cyan_weight = np.exp(-0.5 * (((h - 180.0 + 180.0) % 360.0 - 180.0) / 30.0) ** 2)
        s_adj = np.clip(s * (1.0 + (cyan_mul - 1.0) * cyan_weight), 0.0, 1.0)
        out = _hsl_to_rgb(h, s_adj, l)
    return Image.fromarray(np.clip(np.rint(out * 255.0), 0, 255).astype(np.uint8), mode="RGB")


def ysmooth(image: Image.Image, size: int = 3) -> Image.Image:
    """DStretch YSmooth: smooth luminance channel while preserving chrominance."""
    arr = np.asarray(image.convert("RGB"), dtype=np.float64)
    yxx = rgb_to_yxx(arr, 1.0, 0.5, 1.0)
    yxx[..., 0] = uniform_filter(yxx[..., 0], size=max(1, int(size)))
    rgb = yxx_to_rgb(yxx, 1.0, 0.5, 1.0)
    return Image.fromarray(np.clip(np.rint(rgb), 0, 255).astype(np.uint8), mode="RGB")


def csmooth(image: Image.Image, size: int = 5) -> Image.Image:
    """DStretch CSmooth: smooth chrominance channels while preserving sharp luminance."""
    arr = np.asarray(image.convert("RGB"), dtype=np.float64)
    yxx = rgb_to_yxx(arr, 1.0, 0.5, 1.0)
    k = max(1, int(size))
    yxx[..., 1] = uniform_filter(yxx[..., 1], size=k)
    yxx[..., 2] = uniform_filter(yxx[..., 2], size=k)
    rgb = yxx_to_rgb(yxx, 1.0, 0.5, 1.0)
    return Image.fromarray(np.clip(np.rint(rgb), 0, 255).astype(np.uint8), mode="RGB")


def invert_image(image: Image.Image) -> Image.Image:
    """Invert RGB channels (DStretch Invert)."""
    arr = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return Image.fromarray(255 - arr, mode="RGB")


def compute_hue_histogram(image: Image.Image, bins: int = 180) -> Tuple[np.ndarray, np.ndarray]:
    """Compute saturation-weighted hue histogram matching ImageJ Hue_Histogram plugin."""
    arr01 = np.asarray(image.convert("RGB"), dtype=np.float64) / 255.0
    h, s, _ = _rgb_to_hsl(arr01)
    mask = s > 0.05
    hist, edges = np.histogram(h[mask], bins=bins, range=(0.0, 360.0), weights=s[mask])
    centers = 0.5 * (edges[:-1] + edges[1:])
    return centers, hist


def compute_diagnostics(image: Image.Image, roi: Optional[Tuple[int, int, int, int]] = None) -> Dict[str, object]:
    """Compute ImageJ-style summary statistics and RGB correlation matrix."""
    arr = np.asarray(image.convert("RGB"), dtype=np.float64)
    h, w, _ = arr.shape
    if roi is not None:
        x1, y1, x2, y2 = roi
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, max(x1 + 1, x2)), min(h, max(y1 + 1, y2))
        sample = arr[y1:y2, x1:x2, :].reshape(-1, 3)
    else:
        sample = arr.reshape(-1, 3)

    lum = 0.299 * sample[:, 0] + 0.587 * sample[:, 1] + 0.114 * sample[:, 2]
    cov = np.cov(sample, rowvar=False, ddof=1) if sample.shape[0] > 1 else np.eye(3)
    stds = np.sqrt(np.maximum(np.diag(cov), 1e-12))
    corr = cov / np.outer(stds, stds)

    return {
        "width": w,
        "height": h,
        "pixel_count": int(sample.shape[0]),
        "rgb_mean": sample.mean(axis=0),
        "rgb_std": sample.std(axis=0),
        "rgb_min": sample.min(axis=0),
        "rgb_max": sample.max(axis=0),
        "lum_mean": float(lum.mean()),
        "lum_std": float(lum.std()),
        "corr_matrix": corr,
    }


_HEIF_BRANDS = {
    b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1",
    b"heim", b"heis", b"hevm", b"hevs",
}


def _is_heif_payload(raw_bytes: bytes, filename: str = "") -> bool:
    ext = Path(filename).suffix.lower() if filename else ""
    if ext in {".heic", ".heif", ".hif"}:
        return True
    return len(raw_bytes) >= 12 and raw_bytes[4:8] == b"ftyp" and raw_bytes[8:12] in _HEIF_BRANDS


def decode_image_bytes(raw_bytes: bytes, filename: str = "") -> Image.Image:
    """Decode uploaded image bytes (PNG, JPG, TIFF, BMP, WEBP, HEIC/HEIF/HIF) into an oriented RGB Image."""
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    img: Optional[Image.Image] = None
    is_heif = _is_heif_payload(raw_bytes, filename)

    if is_heif:
        if pillow_heif is None:
            raise RuntimeError("HEIC/HEIF support requires `pillow-heif`. Install with: pip install pillow-heif")
        heif_file = pillow_heif.open_heif(io.BytesIO(raw_bytes), convert_hdr_to_8bit=True)
        img = heif_file.to_pillow()

    if img is None:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as opened:
                img = opened.copy()
        except Exception as pil_err:
            if pillow_heif is not None:
                try:
                    heif_file = pillow_heif.open_heif(io.BytesIO(raw_bytes), convert_hdr_to_8bit=True)
                    img = heif_file.to_pillow()
                except Exception:
                    raise pil_err
            else:
                raise

    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass

    if img.mode in ("I;16", "I;16B", "I;16L", "I"):
        arr16 = np.asarray(img, dtype=np.float64)
        max_val = float(arr16.max()) if arr16.size else 1.0
        scale = 255.0 / (65535.0 if max_val > 255.0 else max(max_val, 1.0))
        u8 = np.clip(np.rint(arr16 * scale), 0, 255).astype(np.uint8)
        return Image.fromarray(u8, mode="L").convert("RGB")

    return img.convert("RGB")

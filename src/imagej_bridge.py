"""Bridge to the bundled ImageJ 1.51j + DStretch v8.02 Java runtime and native LUT library."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np
from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGEJ_DIR = PROJECT_ROOT / "engine" / "ImageJ"
JAVA_EXE = IMAGEJ_DIR / "jre" / "bin" / "java.exe"
JAVAW_EXE = IMAGEJ_DIR / "jre" / "bin" / "javaw.exe"
IMAGEJ_EXE = IMAGEJ_DIR / "ImageJ.exe"
IJ_JAR = IMAGEJ_DIR / "ij.jar"
LUTS_DIR = IMAGEJ_DIR / "luts"


def is_imagej_available() -> bool:
    """Return True if the bundled ImageJ runtime and ij.jar are present."""
    return JAVA_EXE.exists() and IJ_JAR.exists()


def list_luts() -> List[str]:
    """Return sorted list of available ImageJ .lut names (without extension)."""
    if not LUTS_DIR.exists():
        return []
    return sorted(p.stem for p in LUTS_DIR.glob("*.lut"))


def load_lut(lut_name: str) -> np.ndarray:
    """Load an ImageJ .lut file (768-byte raw, 800-byte NIH, or text table) as (256, 3) uint8."""
    lut_path = LUTS_DIR / f"{lut_name}.lut"
    if not lut_path.exists():
        raise FileNotFoundError(f"LUT not found: {lut_path}")

    raw = lut_path.read_bytes()
    if len(raw) == 768:
        # Planar 256R, 256G, 256B
        arr = np.frombuffer(raw, dtype=np.uint8).reshape(3, 256).T
        return arr.copy()
    if len(raw) == 800:
        # 32-byte NIH Image header + 256R, 256G, 256B
        arr = np.frombuffer(raw[32:], dtype=np.uint8).reshape(3, 256).T
        return arr.copy()

    # Text LUT format: either 3 columns (R G B) or 4 columns (Index R G B)
    text = raw.decode("utf-8", errors="ignore").strip().splitlines()
    rows = []
    for line in text:
        parts = line.strip().split()
        if not parts:
            continue
        try:
            nums = [int(float(x)) for x in parts]
        except ValueError:
            continue
        if len(nums) >= 4:
            rows.append(nums[1:4])
        elif len(nums) == 3:
            rows.append(nums[:3])
    if len(rows) >= 256:
        return np.clip(np.array(rows[:256], dtype=np.int32), 0, 255).astype(np.uint8)
    raise ValueError(f"Unrecognized LUT format in {lut_path} ({len(raw)} bytes)")


def apply_lut(image: Image.Image, lut_name: str, channel: str = "Luminance") -> Image.Image:
    """Map an image channel (Luminance, Red, Green, Blue) through an ImageJ LUT."""
    lut = load_lut(lut_name)
    arr = np.asarray(image.convert("RGB"), dtype=np.float64)
    if channel == "Red":
        idx = arr[..., 0]
    elif channel == "Green":
        idx = arr[..., 1]
    elif channel == "Blue":
        idx = arr[..., 2]
    else:
        idx = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    idx_u8 = np.clip(np.rint(idx), 0, 255).astype(np.uint8)
    mapped = lut[idx_u8]
    return Image.fromarray(mapped, mode="RGB")


def build_imagej_macro(
    operation: str,
    params: Optional[Dict[str, float]] = None,
    custom_code: str = "",
) -> str:
    """Generate clean ImageJ macro body for common ImageJ operations."""
    p = params or {}
    if operation == "Gaussian Blur":
        sigma = p.get("sigma", 2.0)
        return f'run("Gaussian Blur...", "sigma={sigma:.2f}");'
    if operation == "Median Filter":
        radius = p.get("radius", 2.0)
        return f'run("Median...", "radius={radius:.1f}");'
    if operation == "Unsharp Mask":
        radius = p.get("radius", 2.0)
        weight = p.get("weight", 0.6)
        return f'run("Unsharp Mask...", "radius={radius:.1f} mask={weight:.2f}");'
    if operation == "Subtract Background (Rolling Ball)":
        rolling = p.get("rolling", 50.0)
        light = " light" if p.get("light_bg", 0) else ""
        return f'run("Subtract Background...", "rolling={rolling:.1f}{light}");'
    if operation == "Find Edges":
        return 'run("Find Edges");'
    if operation == "Sharpen":
        return 'run("Sharpen");'
    if operation == "Smooth":
        return 'run("Smooth");'
    if operation == "Despeckle":
        return 'run("Despeckle");'
    if operation == "Enhance Contrast (Equalize)":
        sat = p.get("saturated", 0.35)
        return f'run("Enhance Contrast...", "saturated={sat:.2f} equalize");'
    if operation == "Enhance Contrast (Normalize)":
        sat = p.get("saturated", 0.35)
        return f'run("Enhance Contrast...", "saturated={sat:.2f} normalize");'
    if operation == "Grayscale (8-bit)":
        return 'run("8-bit");'
    if operation == "Custom Macro":
        return custom_code.strip()
    raise ValueError(f"Unknown ImageJ operation: {operation}")


def run_imagej_macro(
    image: Image.Image,
    macro_body: str,
    timeout_sec: int = 30,
) -> Tuple[Image.Image, str]:
    """Execute an ImageJ macro headlessly via bundled JRE + ij.jar (-batch) and return result + log."""
    if not is_imagej_available():
        raise RuntimeError(f"Bundled ImageJ runtime not found at {IMAGEJ_DIR}")

    with tempfile.TemporaryDirectory(prefix="ij_studio_") as tmp_dir:
        tmp = Path(tmp_dir)
        in_path = tmp / "input.png"
        out_path = tmp / "output.png"
        macro_path = tmp / "pipeline.ijm"

        image.convert("RGB").save(in_path, format="PNG")
        in_s = str(in_path).replace("\\", "/")
        out_s = str(out_path).replace("\\", "/")

        script = (
            f'open("{in_s}");\n'
            f'{macro_body}\n'
            f'if (bitDepth() == 8 || bitDepth() == 16 || bitDepth() == 32) {{ run("RGB Color"); }}\n'
            f'saveAs("PNG", "{out_s}");\n'
            f'print("IMAGEJ_BATCH_COMPLETE");\n'
        )
        macro_path.write_text(script, encoding="utf-8")

        proc = subprocess.run(
            [str(JAVA_EXE), "-Xmx2048m", "-cp", "ij.jar", "ij.ImageJ", "-batch", str(macro_path)],
            cwd=str(IMAGEJ_DIR),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        logs = "\n".join(part for part in [proc.stdout.strip(), proc.stderr.strip()] if part)
        if not out_path.exists():
            raise RuntimeError(f"ImageJ did not produce output image.\nExit code: {proc.returncode}\nLogs:\n{logs}")

        with Image.open(out_path) as out_img:
            result_img = out_img.convert("RGB").copy()

        return result_img, logs


def launch_classic_imagej(image: Optional[Image.Image] = None, auto_dstretch: bool = False) -> Tuple[bool, str]:
    """Launch the bundled ImageJ + DStretch desktop GUI directly, optionally pre-loading an image."""
    if not IMAGEJ_EXE.exists() and not JAVAW_EXE.exists():
        return False, f"ImageJ executable not found in {IMAGEJ_DIR}"

    exe = str(IMAGEJ_EXE if IMAGEJ_EXE.exists() else JAVAW_EXE)
    args = [exe] if IMAGEJ_EXE.exists() else [exe, "-Xmx4096m", "-cp", "ij.jar", "ij.ImageJ"]

    if image is not None:
        handoff_dir = PROJECT_ROOT / "exports" / "_handoff"
        handoff_dir.mkdir(parents=True, exist_ok=True)
        img_path = handoff_dir / "active_workspace_image.png"
        image.convert("RGB").save(img_path, format="PNG")

        macro_path = handoff_dir / "open_in_ij.ijm"
        img_s = str(img_path).replace("\\", "/")
        lines = [f'open("{img_s}");']
        if auto_dstretch:
            lines.append('run("DStretch...Run");')
        macro_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        args.extend(["-macro", str(macro_path)])

    subprocess.Popen(
        args,
        cwd=str(IMAGEJ_DIR),
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
    )
    return True, f"Launched ImageJ from {IMAGEJ_DIR}"

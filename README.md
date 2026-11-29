# DStretch × ImageJ Studio

Unified scientific decorrelation stretch and image processing suite combining **Jon Harman's DStretch v8.02** and **ImageJ 1.51j** into a ready-to-use Streamlit + Tailwind CSS application with direct launchers.

## Quick Launch

- **Double-click** `Launch_DStretch_ImageJ_Studio.bat` (starts the Streamlit + Tailwind CSS workbench and opens your browser automatically)
- **Double-click** `Launch_Studio_Silent.vbs` (starts the workbench cleanly in the background without a console window)
- **Double-click** `Launch_Classic_ImageJ_DStretch.bat` (launches the bundled classic `ImageJ.exe` desktop GUI with `DStretch_` pre-installed)

## Project Structure

- `src/app.py` — Unified Streamlit + Tailwind CSS UI (Workbench, 16-Preset Explorer, Hue Histogram & Diagnostics, Live ImageJ Macro Runner, Batch ZIP Processor, HEIC/HEIF Support)
- `src/dstretch_engine.py` — Vectorized Python implementation of DStretch v8.02 color spaces (`YDS`, `YRE`, `YRD`, `YBR`, `YBK`, `YYE`, `YWE`, `YBL`, `YBG`, `YDT`, `YUV`, `LAB`, `LDS`, `LRE`, `LRD`, `LBK`, `LYE`, `LBL`, `LWE`, `RGB`, `CRGB`, `RGB0`, `LABI`), HEIC/HEIF decoding, and post-processing utilities
- `src/imagej_bridge.py` — Headless `-batch` bridge to the bundled `engine/ImageJ` runtime and 28 native `.lut` readers/appliers
- `src/launcher.py` — Auto-port detection, health-check polling, and browser auto-open launcher
- `engine/ImageJ/` — Self-contained ImageJ 1.51j + bundled Java 8 JRE + `plugins/DStretch_` + 28 `.lut` files
- `tests/test_studio.py` — Automated pytest suite covering DStretch math, HEIC decoding, LUT formats, and ImageJ `-batch` execution

## Credits & Original Software Citations

- **Concept & Design Idea**: K.S.Chandra, 2026 (`kavikondalaschandra@gmail.com`)
- **Original DStretch Plugin**: Jon Harman — *DStretch* v8.02 (November 2015), `www.DStretch.com` (`dstretch@prodigy.net`)
- **Original ImageJ Software**: Wayne Rasband — *ImageJ* (v1.51j8), National Institutes of Health, USA (`http://imagej.nih.gov/ij`, public domain)

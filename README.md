# DStretch × ImageJ Studio

Unified scientific decorrelation stretch and image processing suite combining **Jon Harman's DStretch v8.02** and **ImageJ 1.51j** into a ready-to-use Streamlit + Tailwind CSS application with direct launchers.

## Quick Launch

- **Double-click** `DStretch_ImageJ_Studio.exe` *(Recommended)* — Direct user-friendly Windows launcher (starts the Studio silently, checks dependencies, opens your browser automatically, supports Minimize to Tray, Desktop Shortcut creation, and clean Stop & Exit)
- **Double-click** `Launch_DStretch_ImageJ_Studio.bat` — Console-based launcher (kept as a lightweight CLI fallback)
- **Double-click** `Launch_Studio_Silent.vbs` — Silent VBScript launcher (starts the workbench in the background without a console window)
- **Double-click** `Launch_Classic_ImageJ_DStretch.bat` — Launches the bundled classic `ImageJ.exe` desktop GUI with `DStretch_` pre-installed

## Project Structure

- `DStretch_ImageJ_Studio.exe` — Direct standalone Windows GUI launcher compiled from `launcher_src/StudioLauncher.cs` (rebuild anytime with `launcher_src/build_launcher.bat`)
- `launcher_src/` — Native C# launcher source (`StudioLauncher.cs`), custom icon generator (`make_icon.py`), and zero-dependency build script (`build_launcher.bat`)

- `src/app.py` — Unified Streamlit + Tailwind CSS UI (Workbench, 16-Preset Explorer, Hue Histogram & Diagnostics, Live ImageJ Macro Runner, Batch ZIP Processor, HEIC/HEIF Support, Scopus-Ready Publication Output)
- `src/dstretch_engine.py` — Vectorized Python implementation of DStretch v8.02 color spaces (`YDS`, `YRE`, `YRD`, `YBR`, `YBK`, `YYE`, `YWE`, `YBL`, `YBG`, `YDT`, `YUV`, `LAB`, `LDS`, `LRE`, `LRD`, `LBK`, `LYE`, `LBL`, `LWE`, `RGB`, `CRGB`, `RGB0`, `LABI`), HEIC/HEIF decoding, and post-processing utilities
- `src/imagej_bridge.py` — Headless `-batch` bridge to the bundled `engine/ImageJ` runtime and 28 native `.lut` readers/appliers
- `src/publication_export.py` — Scopus-ready publication generator producing MS Word A4 submission documents (Heading 14 pt / Body Text 12 pt: Main Manuscript, Highlights, Graphical Abstract, Author Biography, Covering Letter), 300/600 DPI composite plates, graphical abstract & analytical charts (PNG, LZW TIFF, vector PDF), full pipeline parameter ledgers, quantitative image telemetry (RGB, CIE $\Delta E^*_{ab}$, Shannon entropy, $|\bar{r}|$, PCA spectrum), LaTeX tables, HTML dossiers, and BibTeX/RIS citations
- `src/launcher.py` — Auto-port detection, health-check polling, and browser auto-open launcher
- `engine/ImageJ/` — Self-contained ImageJ 1.51j + bundled Java 8 JRE + `plugins/DStretch_` + 28 `.lut` files
- `tests/test_studio.py` — Automated pytest suite covering DStretch math, HEIC decoding, LUT formats, ImageJ `-batch` execution, and Scopus publication packaging

## Credits & Verified Citations

- **Concept & Design Idea**: K.S.Chandra, 2026 (`kavikondalaschandra@gmail.com`)
- **Decorrelation Stretch Theory**: Gillespie, A. R., Kahle, A. B., & Walker, R. E. (1986). *Color enhancement of highly correlated images. I. Decorrelation and HSI contrast stretches*. Remote Sensing of Environment, 20(3), 209–235. DOI: `10.1016/0034-4257(86)90044-1`; Alley, R. E. (1996). *Algorithm Theoretical Basis Document for Decorrelation Stretch* (v2.2), NASA JPL.
- **Original DStretch Plugin & Archaeology Validation**: Harman, J. (2008). *Using Decorrelation Stretch to Enhance Rock Art Images*, ARARA / `https://www.dstretch.com/` (*DStretch* v8.02, 2015); Le Quellec, J.-L., Duquesnoy, F., & Defrasne, C. (2015). *Digital image enhancement with DStretch®: Is complexity always necessary for efficiency?* Digital Applications in Archaeology and Cultural Heritage, 2(2–3), 55–67. DOI: `10.1016/j.daach.2015.01.003`.
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25750314.svg)](https://doi.org/10.5281/zenodo.25750314)
- **Original ImageJ Software**: Schneider, C. A., Rasband, W. S., & Eliceiri, K. W. (2012). *NIH Image to ImageJ: 25 years of image analysis*. Nature Methods, 9(7), 671–675. DOI: `10.1038/nmeth.2089`; Rasband, W. S. (1997–2018). *ImageJ* (v1.51j8), National Institutes of Health, USA (`https://imagej.nih.gov/ij/`).
- **Rolling Ball Background Subtraction**: Sternberg, S. R. (1983). *Biomedical image processing*. Computer, 16(1), 22–34. DOI: `10.1109/MC.1983.1654163`.
- **Colorimetry & Scientific Python Stack**: ISO/CIE 11664-4:2019 (CIE 1976 $L^*a^*b^*$); Harris et al. (2020), *Nature*, 585, 357–362 (NumPy); Virtanen et al. (2020), *Nature Methods*, 17, 261–272 (SciPy); Hunter (2007), *Comput. Sci. Eng.*, 9(3), 90–95 (Matplotlib).

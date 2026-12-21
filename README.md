# XRD Viewer

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25333110.svg)](https://doi.org/10.5281/zenodo.25333110)

**A desktop application to view and compare powder X-ray diffraction patterns and to
simulate the powder pattern of a crystal structure (CIF) — designed for people who are not
diffraction specialists.**

![Measured silicon and quartz patterns overlaid with the patterns simulated from their CIF files](docs/images/main_overlay.png)

- Opens **PANalytical / Malvern Panalytical `.xrdml`** files and two-column text patterns
  (`.xy`, `.xye`, `.dat`, `.txt`, `.csv`), and shows the instrument settings stored in the file
  (wavelength, anode, tube voltage and current, geometry, step, counting time, detector).
- Opens **`.cif`** crystal structures: 3D unit cell, cell parameters, space group — and
  **simulates the powder pattern**, overlaid automatically on your measured patterns, with hkl
  labels and reflection markers.
- A **guided assistant** explains each step, checks what you select and tells you what the file
  contains before opening it.
- **Compare** patterns: overlay, stack, normalise, log scale, 2θ / d / 1/d / Q axes (each pattern
  converted with its own wavelength), film strip view.
- **Find peaks** with d-spacing, FWHM and Scherrer size, and see which simulated reflection each
  peak matches (quick phase identification, Kα2 shoulders recognised).
- **Export** publication-quality graphics (PNG, TIFF, PDF, SVG), **XY** and CSV data, reflection
  and peak lists, XYZ coordinates; save and reopen whole **sessions**.

Runs on **macOS** (primary target), Windows and Linux. Pure Python: PyQt6, pyqtgraph, NumPy,
matplotlib, gemmi.

---

## Installation

Short version (macOS / Linux, with [Anaconda or Miniconda](https://docs.conda.io/en/latest/miniconda.html)):

```bash
git clone https://github.com/yrousselin/xrd-viewer.git
cd xrd-viewer
conda create -n xrd python=3.12 -y
conda activate xrd
pip install -r requirements.txt
python main.py
```

Without conda, use a virtual environment:

```bash
git clone https://github.com/yrousselin/xrd-viewer.git
cd xrd-viewer
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

➡️ **Step-by-step instructions for each system, updating, creating a double-clickable Mac app and
troubleshooting: [docs/INSTALLATION.md](docs/INSTALLATION.md).**

Requirements: Python 3.10 or newer, and the packages in [`requirements.txt`](requirements.txt).

---

## Quick start

1. Launch `python main.py`.
2. Click **Open a measurement (guided assistant)** — or drag and drop files onto the window.
3. Choose **X-ray diffraction** and select a `.xrdml` or `.xy` file.
4. Open a **Crystal structure** (`.cif`): its simulated pattern appears next to your measurement.
5. Click a peak to read 2θ, d-spacing and hkl; use **Stack**, **Log**, **Labels** in the toolbar.
6. **File ▸ Export Graphics…** (⌘E) for a figure, **File ▸ Export Diffraction ▸** for XY data.

To try it without your own data, click **Try with the example files** on the welcome screen:
the `examples/` folder holds synthetic silicon and quartz patterns (`.xrdml`), a NaCl `.xy`
pattern and the Si, quartz and NaCl structures (`.cif`). Recreate them at any time with
`python tools/make_examples.py`.

➡️ **Full documentation: [User Manual](docs/USER_MANUAL.md).**

| Guided assistant | Stacked patterns, d-spacing axis, film strip | Crystal structure |
|---|---|---|
| ![](docs/images/assistant_step1.png) | ![](docs/images/stacked_film.png) | ![](docs/images/structure.png) |

---

## How the powder pattern is simulated

For every reflection with d ≥ d<sub>min</sub>, the structure factor is computed over all atoms of
the unit cell (symmetry applied by gemmi), with gemmi's scattering tables — IT92 for X-rays,
neutron scattering lengths, or electron scattering factors — and isotropic displacement
parameters from the CIF. Equivalent reflections are merged into powder lines
(multiplicity × |F|² × Lorentz-polarisation factor), and each line is given a Gaussian,
Lorentzian or pseudo-Voigt profile whose width combines the instrumental width, crystallite size
(Scherrer) and microstrain. The Kα2 doublet can be added.

Not modelled: preferred orientation, absorption, anisotropic displacement. Intensities are
relative. Details in the [User Manual](docs/USER_MANUAL.md#8-simulated-powder-patterns-from-cif).

---

## Project layout

```
xrd-viewer/
├── main.py                    entry point
├── requirements.txt
├── gui/                       user interface (PyQt6)
│   ├── main_window.py         window, menus, toolbar, patterns list, exports, sessions
│   ├── open_assistant.py      guided open assistant
│   ├── plot_widget.py         interactive plot (pyqtgraph) and graphics export
│   ├── inspector.py           Inspector panel (Format / Parameters / Info)
│   ├── peak_table.py          peak list and phase matching
│   ├── structure_view.py      CIF tables and 3D unit cell
│   ├── params_panel.py        file metadata panel
│   ├── dialogs.py             menu dialogs
│   ├── updates.py             update check (GitHub releases)
│   ├── version.py             version number
│   └── model.py               patterns, styles, view settings
├── parsers/                   file reading and computations (no GUI dependency)
│   ├── xrdml_parser.py        .xrdml
│   ├── xrd_text_parser.py     .xy / .xye / .dat / .txt / .csv
│   ├── cif_parser.py          .cif (gemmi)
│   ├── xrd_simulation.py      powder pattern simulation
│   ├── processing.py          unit conversion, smoothing, background, peak search
│   ├── exporters.py           XY, CSV, reflection list, peak list, XYZ
│   ├── detection.py           file type detection
│   └── base.py                shared data classes
├── tools/make_examples.py     creates synthetic example files
└── docs/                      installation guide, user manual, screenshots
```

The `parsers` package can be used from a script or a notebook:

```python
from parsers import analyze_path, load_candidate
from parsers.xrd_simulation import PowderSimulator, SimulationSettings

ds = load_candidate(analyze_path("quartz.cif").best)
two_theta, intensity, reflections = PowderSimulator().simulate(
    ds.structure, SimulationSettings(wavelength=0.70930, two_theta_max=50))   # Mo Kα1
for r in reflections[:5]:
    print(r.hkl, round(r.d, 4), round(r.two_theta, 3), round(r.rel, 1))
```

---

## Limitations

- `.xy` / text files do not store the wavelength: Cu Kα1 is assumed unless a header line states
  it (change it with **Pattern ▸ Set Wavelength…**).
- Scherrer sizes from the peak list are order-of-magnitude estimates.
- The example files made by `tools/make_examples.py` are synthetic.

Bug reports and suggestions are welcome in the
[Issues](https://github.com/yrousselin/xrd-viewer/issues) tab.

---

## How to cite

If you use XRD Viewer in work leading to a publication, please cite it:

> Rousselin, Y. (2026). *XRD Viewer* (Version 1.1.0) [Computer software]. Zenodo.
> https://doi.org/10.5281/zenodo.25333110

```bibtex
@software{rousselin_xrd_viewer_2026,
  author  = {Rousselin, Yoann},
  title   = {{XRD Viewer}},
  version = {1.1.0},
  year    = {2026},
  publisher = {Zenodo},
  doi     = {10.5281/zenodo.25333110},
  url     = {https://doi.org/10.5281/zenodo.25333110}
}
```

The **Cite this repository** button on the GitHub page gives the same reference in other formats
(from [`CITATION.cff`](CITATION.cff)).

---

## License

Released under the [MIT License](LICENSE).

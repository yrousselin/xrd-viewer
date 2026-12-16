"""
Reader for diffraction patterns stored as plain text: .xy, .xye, .dat, .csv,
.txt with two (or three) columns 2θ, intensity [, error].

Such files carry no wavelength. Cu Kα1 is assumed (shown as a warning) and can
be changed with Pattern ▸ Set Wavelength…
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import numpy as np

from .base import KIND_XRD, Candidate, Curve, Dataset, ParamGroup, UserFacingError, fmt_num

# Extensions read as two-column diffraction patterns
XRD_TEXT_EXTENSIONS = {".xy", ".xye", ".xrdtxt", ".txt", ".dat", ".csv", ".asc", ".tsv"}
DEFAULT_WAVELENGTH = 1.540598

_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def split_numbers(line: str) -> Optional[list[float]]:
    """Split a line into numbers (handles a comma used as decimal separator)."""
    line = line.strip()
    if not line or line[0] in "#;!%/'\"":
        return None
    if ";" in line or "\t" in line:
        tokens = [t.strip().replace(",", ".") for t in re.split(r"[;\t]+", line)]
    elif "," in line:
        parts = [t.strip() for t in line.split(",")]
        if len(parts) >= 2 and all(_NUM.match(p) for p in parts if p):
            tokens = parts
        else:
            tokens = line.replace(",", ".").split()
    else:
        tokens = line.split()
    tokens = [t for t in tokens if t]
    if not tokens or not all(_NUM.match(t) for t in tokens[:2]):
        return None
    return [float(t) for t in tokens[:2]]


def read_xrd_text(path: Path) -> tuple[np.ndarray, np.ndarray, float | None]:
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise UserFacingError("Cannot read file", f"“{Path(path).name}”: {exc}")
    rows = [r for r in (split_numbers(l) for l in lines) if r and len(r) == 2]
    if len(rows) < 10:
        raise UserFacingError(
            "Unrecognised text file",
            f"“{Path(path).name}” does not contain two columns of numbers (2θ and intensity).",
            "Each line must hold at least two numbers, e.g. “28.44  1520”.")
    arr = np.array(rows)
    # Optional wavelength in a header comment, e.g. "# wavelength = 1.5406"
    wl = None
    m = re.search(r"(?:lambda|wavelength|λ)\s*[=:]\s*([0-9.]+)", "\n".join(lines[:30]), re.I)
    if m:
        try:
            wl = float(m.group(1))
        except ValueError:
            wl = None
    return arr[:, 0], arr[:, 1], wl


def quick_check(path: Path) -> Candidate:
    x, y, wl = read_xrd_text(path)
    desc = (f"Diffraction pattern (text): {len(x)} points, 2θ from {fmt_num(x.min(), 2)}° to "
            f"{fmt_num(x.max(), 2)}°.")
    return Candidate(kind=KIND_XRD, path=path, display_name=path.name, description=desc,
                     recommended=True, loader="xrd_text",
                     reason="Two-column text file (2θ, intensity). The wavelength is not "
                            "stored in such files: Cu Kα1 is assumed unless stated in a "
                            "header line.")


def load_xrd_text(path: Path) -> Dataset:
    path = Path(path)
    x, y, wl = read_xrd_text(path)
    ds = Dataset(kind=KIND_XRD, source_path=path, title=path.stem, x_label="2θ (°)",
                 y_label="Intensity (counts)", instrument="Text file")
    ds.curves.append(Curve(x=x, y=y, label=path.stem))
    ds.extra.update(wavelength=wl or DEFAULT_WAVELENGTH, wavelength_assumed=wl is None)
    if wl is None:
        ds.warnings.append("The file does not give the wavelength: Cu Kα1 (1.5406 Å) is "
                           "assumed. Change it with Pattern ▸ Set Wavelength… if needed.")
    g = ParamGroup("File")
    g.add("Name", path.name)
    g.add("Number of points", len(x))
    g.add("Range", f"{fmt_num(x.min(), 3)} → {fmt_num(x.max(), 3)} ° 2θ")
    g.add("Wavelength", f"{fmt_num(wl or DEFAULT_WAVELENGTH, 5)} Å" + ("" if wl else " (assumed)"))
    ds.param_groups.append(g)
    return ds

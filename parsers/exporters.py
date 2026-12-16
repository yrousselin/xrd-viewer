"""
Writers for exported data: XY, multi-column CSV, reflection and peak lists,
XYZ coordinates.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from .base import CrystalStructure


def write_xy(path: str | Path, x: np.ndarray, y: np.ndarray, header: Optional[str] = None) -> None:
    """Two space-separated columns, no header by default (read by HighScore,
    FullProf, Match!, GSAS-II, Origin, Excel...). Lines with NaN are skipped."""
    ok = np.isfinite(x) & np.isfinite(y)
    order = np.argsort(x[ok])
    data = np.column_stack([x[ok][order], y[ok][order]])
    np.savetxt(path, data, fmt="%.6f", header=header or "", comments="# " if header else "")


def write_csv_columns(path: str | Path, series: Iterable[tuple[str, np.ndarray, np.ndarray]],
                      x_name: str = "x", y_name: str = "y") -> None:
    """Several patterns side by side: name_x, name_y, name2_x, name2_y..."""
    series = list(series)
    n = max(len(s[1]) for s in series)
    cols, head = [], []
    for name, x, y in series:
        clean = name.replace(",", " ")
        head += [f"{clean} {x_name}", f"{clean} {y_name}"]
        for arr in (x, y):
            col = np.full(n, np.nan)
            col[:len(arr)] = arr
            cols.append(col)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(",".join(head) + "\n")
        for row in np.column_stack(cols):
            fh.write(",".join("" if not np.isfinite(v) else f"{v:.6g}" for v in row) + "\n")


def write_reflections_csv(path: str | Path, reflections, wavelength: float, radiation: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Simulated reflections, radiation = {radiation}, wavelength = {wavelength} A\n")
        fh.write("h,k,l,d (A),2theta (deg),multiplicity,|F|^2,I (integrated),I rel (%)\n")
        for r in reflections:
            fh.write(f"{r.h},{r.k},{r.l},{r.d:.5f},{r.two_theta:.4f},{r.multiplicity},"
                     f"{r.f2:.4g},{r.intensity:.6g},{r.rel:.2f}\n")


def write_peaks_csv(path: str | Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys = list(rows[0].keys())
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(",".join(keys) + "\n")
        for r in rows:
            fh.write(",".join("" if r[k] is None else str(r[k]) for k in keys) + "\n")


def write_xyz(path: str | Path, st: CrystalStructure, title: str = "") -> None:
    """Cartesian coordinates (Å) of all atoms in the unit cell (XYZ format,
    readable by Avogadro, VESTA, Mercury, Jmol...)."""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"{len(st.cell_atoms)}\n")
        fh.write(f"{title} a={st.a:.4f} b={st.b:.4f} c={st.c:.4f} "
                 f"alpha={st.alpha:.3f} beta={st.beta:.3f} gamma={st.gamma:.3f}\n")
        for a in st.cell_atoms:
            x, y, z = a.cart
            fh.write(f"{a.element:<3s} {x:12.6f} {y:12.6f} {z:12.6f}\n")

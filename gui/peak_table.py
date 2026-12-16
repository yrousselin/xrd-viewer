"""
"Peak List" panel (bottom dock).

* Experimental diffraction pattern: peaks found by Pattern ▸ Find Peaks…, with
  d-spacing, relative intensity, FWHM, Scherrer crystallite size, and the
  simulated reflection (phase + hkl) each peak matches, if any — a quick
  phase-identification aid.
* Simulated pattern: its list of reflections (hkl, d, 2θ, multiplicity, |F|², I).

Double-click a row to zoom on that peak.
"""

from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView,
                             QLabel, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from parsers.base import fmt_num
from parsers.processing import d_spacing, scherrer_size_nm

from .model import Pattern


def match_peaks(pattern: Pattern, simulated: list[Pattern], wavelength2: Optional[float] = None,
                tolerance_deg: float = 0.12) -> None:
    """Give each experimental peak the closest simulated reflection (same d-spacing,
    compared at the experimental wavelength) within ``tolerance_deg``.

    With a Kα2 wavelength, the Kα2 shoulders of strong peaks are recognised too
    (shown as "Phase Kα2")."""
    lam = pattern.wavelength
    lams = [(lam, "")] + ([(wavelength2, " Kα2")] if wavelength2 else [])
    for pk in pattern.peaks:
        pk.hkl, pk.phase = "", ""
        if not lam:
            continue
        best = None
        for wl, tag in lams:
            for sp in simulated:
                for r in sp.reflections:
                    s = wl / (2 * r.d)
                    if s >= 1:
                        continue
                    tt = math.degrees(2 * math.asin(s)) + sp.x_offset
                    diff = abs(tt - (pk.x + pattern.x_offset))
                    # Kα1 matches are preferred over Kα2 ones at equal distance
                    score = (diff + (0.02 if tag else 0.0), -r.rel)
                    if diff <= tolerance_deg and (best is None or score < best[0]):
                        best = (score, sp, r, tag)
        if best:
            _, sp, r, tag = best
            pk.hkl, pk.phase = r.hkl, sp.name.replace(" (simulated)", "") + tag


class PeakTable(QWidget):
    goTo = pyqtSignal(float)          # 2θ (°) to zoom on
    exportRequested = pyqtSignal()
    findRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pattern: Optional[Pattern] = None
        self.rows: list[dict] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        top = QHBoxLayout()
        self.title = QLabel("Select a pattern. For a measured pattern, use Pattern ▸ Find Peaks…")
        self.title.setObjectName("Hint")
        top.addWidget(self.title, 1)
        self.btn_find = QPushButton("🔍 Find Peaks…")
        self.btn_find.clicked.connect(self.findRequested.emit)
        self.btn_export = QPushButton("Export CSV…")
        self.btn_export.clicked.connect(self.exportRequested.emit)
        top.addWidget(self.btn_find)
        top.addWidget(self.btn_export)
        lay.addLayout(top)
        self.table = QTableWidget(0, 0)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setSortingEnabled(False)
        self.table.cellDoubleClicked.connect(self._double)
        lay.addWidget(self.table, 1)

    def show_pattern(self, p: Optional[Pattern], instrumental_fwhm: float = 0.0) -> None:
        self.pattern = p
        self.rows = []
        if p is None:
            self._fill([], [])
            self.title.setText("Select a pattern in the Patterns list.")
            self.btn_find.setEnabled(False)
            return
        self.btn_find.setEnabled(not p.simulated)
        if p.simulated:
            for r in p.reflections:
                self.rows.append({"h": r.h, "k": r.k, "l": r.l, "d (A)": round(r.d, 5),
                                  "2theta (deg)": round(r.two_theta + p.x_offset, 4),
                                  "multiplicity": r.multiplicity, "|F|^2": float(f"{r.f2:.4g}"),
                                  "I rel (%)": round(r.rel, 2), "_x": r.two_theta})
            heads = ["hkl", "d (Å)", "2θ (°)", "Multiplicity", "|F|²", "I rel (%)"]
            cells = [[r.hkl, fmt_num(r.d, 4), fmt_num(r.two_theta + p.x_offset, 3),
                      str(r.multiplicity), f"{r.f2:.4g}", fmt_num(r.rel, 1)] for r in p.reflections]
            self.title.setText(f"{p.name}: {len(p.reflections)} reflections at λ = "
                               f"{fmt_num(p.wavelength, 5)} Å. Double-click a row to zoom on it.")
        else:
            heads = ["#", "2θ (°)", "d (Å)", "I rel (%)", "FWHM (°)", "Size (nm)", "Match (phase hkl)"]
            cells = []
            for i, pk in enumerate(p.peaks, 1):
                x = pk.x + p.x_offset
                d = d_spacing(x, p.wavelength)
                size = scherrer_size_nm(x, pk.fwhm, p.wavelength, instrumental_fwhm)
                match = f"{pk.phase} ({pk.hkl})" if pk.hkl else ""
                cells.append([str(i), fmt_num(x, 3), fmt_num(d, 4), fmt_num(pk.rel, 1),
                              fmt_num(pk.fwhm, 3), fmt_num(size, 0), match])
                self.rows.append({"peak": i, "2theta (deg)": round(x, 4),
                                  "d (A)": round(d, 5) if d else None, "I rel (%)": round(pk.rel, 2),
                                  "FWHM (deg)": round(pk.fwhm, 4) if pk.fwhm else None,
                                  "size Scherrer (nm)": round(size, 1) if size else None,
                                  "match": match, "_x": pk.x})
            self.title.setText(
                f"{p.name}: {len(p.peaks)} peaks. Size = Scherrer estimate (K = 0.9, instrumental "
                f"width {fmt_num(instrumental_fwhm, 3)}° removed) — order of magnitude only."
                if p.peaks else f"{p.name}: no peaks yet — click “Find Peaks…”.")
        self._fill(heads, cells)

    def _fill(self, heads, cells) -> None:
        self.table.clear()
        self.table.setColumnCount(len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.setRowCount(len(cells))
        for i, row in enumerate(cells):
            for j, v in enumerate(row):
                it = QTableWidgetItem(v)
                text_col = heads[j] == "hkl" or heads[j].startswith("Match")
                it.setTextAlignment((Qt.AlignmentFlag.AlignLeft if text_col else Qt.AlignmentFlag.AlignRight)
                                    | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i, j, it)
        self.btn_export.setEnabled(bool(cells))

    def export_rows(self) -> list[dict]:
        return [{k: v for k, v in r.items() if not k.startswith("_")} for r in self.rows]

    def _double(self, row: int, _col: int) -> None:
        if 0 <= row < len(self.rows):
            self.goTo.emit(float(self.rows[row]["_x"]))

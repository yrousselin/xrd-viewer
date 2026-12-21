# -*- coding: utf-8 -*-
"""
"Structure" view for CIF files.

  * left: unit cell parameters (a, b, c, α, β, γ, volume, space group) and the
    atoms of the asymmetric unit;
  * right: 3D unit cell (matplotlib) with cell edges, atoms coloured by
    element, bonds and an element legend.

Mouse in the 3D view: drag = rotate, wheel = zoom.
"""

from __future__ import annotations

import itertools
from typing import Optional

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout,
                             QHeaderView, QLabel, QPushButton, QSplitter,
                             QTableWidget, QTableWidgetItem, QVBoxLayout,
                             QWidget)

from parsers import Dataset
from parsers.base import fmt_num

# Usual Jmol colours and covalent radii (Å) of common elements
ELEMENT_COLORS = {
    "H": "#d9d9d9", "He": "#d9ffff", "Li": "#cc80ff", "Be": "#c2ff00", "B": "#ffb5b5",
    "C": "#909090", "N": "#3050f8", "O": "#ff0d0d", "F": "#90e050", "Ne": "#b3e3f5",
    "Na": "#ab5cf2", "Mg": "#8aff00", "Al": "#bfa6a6", "Si": "#f0c8a0", "P": "#ff8000",
    "S": "#e6c619", "Cl": "#1ff01f", "Ar": "#80d1e3", "K": "#8f40d4", "Ca": "#3dff00",
    "Sc": "#e6e6e6", "Ti": "#bfc2c7", "V": "#a6a6ab", "Cr": "#8a99c7", "Mn": "#9c7ac7",
    "Fe": "#e06633", "Co": "#f090a0", "Ni": "#50d050", "Cu": "#c88033", "Zn": "#7d80b0",
    "Ga": "#c28f8f", "Ge": "#668f8f", "As": "#bd80e3", "Se": "#ffa100", "Br": "#a62929",
    "Rb": "#702eb0", "Sr": "#00ff00", "Y": "#94ffff", "Zr": "#94e0e0", "Nb": "#73c2c9",
    "Mo": "#54b5b5", "Ag": "#c0c0c0", "Cd": "#ffd98f", "In": "#a67573", "Sn": "#668080",
    "Sb": "#9e63b5", "Te": "#d47a00", "I": "#940094", "Cs": "#57178f", "Ba": "#00c900",
    "La": "#70d4ff", "Ce": "#ffffc7", "Nd": "#c7ffc7", "Gd": "#45ffc7", "Hf": "#4dc2ff",
    "Ta": "#4da6ff", "W": "#2194d6", "Pt": "#d0d0e0", "Au": "#ffd123", "Pb": "#575961",
    "Bi": "#9e4fb5", "U": "#008fff",
}
COVALENT_RADII = {
    "H": 0.31, "Li": 1.28, "Be": 0.96, "B": 0.84, "C": 0.76, "N": 0.71, "O": 0.66,
    "F": 0.57, "Na": 1.66, "Mg": 1.41, "Al": 1.21, "Si": 1.11, "P": 1.07, "S": 1.05,
    "Cl": 1.02, "K": 2.03, "Ca": 1.76, "Sc": 1.70, "Ti": 1.60, "V": 1.53, "Cr": 1.39,
    "Mn": 1.39, "Fe": 1.32, "Co": 1.26, "Ni": 1.24, "Cu": 1.32, "Zn": 1.22, "Ga": 1.22,
    "Ge": 1.20, "As": 1.19, "Se": 1.20, "Br": 1.20, "Rb": 2.20, "Sr": 1.95, "Y": 1.90,
    "Zr": 1.75, "Nb": 1.64, "Mo": 1.54, "Ag": 1.45, "Cd": 1.44, "In": 1.42, "Sn": 1.39,
    "Sb": 1.39, "Te": 1.38, "I": 1.39, "Cs": 2.44, "Ba": 2.15, "La": 2.07, "Ce": 2.04,
    "Hf": 1.75, "Ta": 1.70, "W": 1.62, "Pt": 1.36, "Au": 1.36, "Pb": 1.46, "Bi": 1.48,
    "U": 1.96,
}
MAX_BOND_ATOMS = 600   # above this, bonds are not computed (too slow)


class StructureView(QWidget):
    """Tables + 3D unit cell of a crystal structure."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dataset: Optional[Dataset] = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        split = QSplitter(Qt.Orientation.Horizontal)
        lay.addWidget(split)

        # ---------------------------------------------------- tables
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 4)
        t1 = QLabel("Unit cell")
        t1.setObjectName("PanelTitle")
        ll.addWidget(t1)
        self.cell_table = self._make_table(["Parameter", "Value"])
        ll.addWidget(self.cell_table, 2)
        t2 = QLabel("Atoms of the asymmetric unit")
        t2.setObjectName("PanelTitle")
        ll.addWidget(t2)
        hint = QLabel("Positions in fractional coordinates (fractions of a, b, c).")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        ll.addWidget(hint)
        self.atom_table = self._make_table(["Site", "Element", "x", "y", "z", "Occ."])
        ll.addWidget(self.atom_table, 3)
        split.addWidget(left)

        # ---------------------------------------------------- 3D
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 4, 4, 4)
        opts = QHBoxLayout()
        self.cb_bonds = QCheckBox("Bonds")
        self.cb_bonds.setChecked(True)
        self.cb_bonds.setToolTip("Joins close atoms (distance < sum of covalent radii + 15 %).")
        self.cb_labels = QCheckBox("Labels")
        self.cb_labels.setToolTip("Show the name of each atomic site.")
        self.cb_edges = QCheckBox("Atoms on faces")
        self.cb_edges.setChecked(True)
        self.cb_edges.setToolTip("Add the equivalent atoms on the faces, edges and corners of "
                                 "the cell (usual representation).")
        for cb in (self.cb_bonds, self.cb_labels, self.cb_edges):
            cb.toggled.connect(self.redraw)
            opts.addWidget(cb)
        opts.addStretch(1)
        btn = QPushButton("⤢  Reset view")
        btn.setToolTip("Back to the initial orientation and zoom.")
        btn.clicked.connect(self.redraw)
        opts.addWidget(btn)
        rl.addLayout(opts)

        self.figure = Figure(figsize=(6, 6))
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.mpl_connect("scroll_event", self._on_scroll)
        rl.addWidget(self.canvas, 1)
        h = QLabel("🖱  Drag: rotate the cell  ·  Wheel: zoom")
        h.setObjectName("Hint")
        rl.addWidget(h)
        split.addWidget(right)
        split.setSizes([360, 700])

    @staticmethod
    def _make_table(headers: list[str]) -> QTableWidget:
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setAlternatingRowColors(True)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        return t

    # =====================================================================
    def show_dataset(self, ds: Dataset) -> None:
        self.dataset = ds
        s = ds.structure
        rows = [("a", f"{fmt_num(s.a, 4)} Å"), ("b", f"{fmt_num(s.b, 4)} Å"),
                ("c", f"{fmt_num(s.c, 4)} Å"), ("α", f"{fmt_num(s.alpha, 3)}°"),
                ("β", f"{fmt_num(s.beta, 3)}°"), ("γ", f"{fmt_num(s.gamma, 3)}°"),
                ("Volume", f"{fmt_num(s.volume, 2)} Å³"),
                ("Space group", s.space_group + (f"  (No. {s.space_group_number})"
                                                    if s.space_group_number else "")),
                ("Crystal system", s.crystal_system), ("Formula", s.formula)]
        rows = [r for r in rows if r[1].strip()]
        self.cell_table.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            self.cell_table.setItem(i, 0, QTableWidgetItem(k))
            self.cell_table.setItem(i, 1, QTableWidgetItem(v))
        self.atom_table.setRowCount(len(s.asym_atoms))
        for i, a in enumerate(s.asym_atoms):
            vals = [a.label, a.element, fmt_num(a.frac[0], 4), fmt_num(a.frac[1], 4),
                    fmt_num(a.frac[2], 4), fmt_num(a.occupancy, 3)]
            for j, v in enumerate(vals):
                self.atom_table.setItem(i, j, QTableWidgetItem(v))
        self.redraw()

    def _atoms_to_draw(self):
        """Atoms of the cell (+ images on faces/edges/corners if asked)."""
        s = self.dataset.structure
        M = s.orth_matrix
        out = []
        eps = 1e-3
        for a in s.cell_atoms:
            f = np.array(a.frac) % 1.0
            f[np.abs(f - 1) < eps] = 0.0
            shifts = [(0, 0, 0)]
            if self.cb_edges.isChecked():
                # An atom at x = 0 has an equivalent at x = 1, etc.
                axes = [[0, 1] if f[k] < eps else [0] for k in range(3)]
                shifts = list(itertools.product(*axes))
            for sh in shifts:
                fr = f + np.array(sh)
                out.append((a.label, a.element, M @ fr))
        return out

    def redraw(self) -> None:
        """Redraw the 3D cell."""
        self.figure.clear()
        if self.dataset is None:
            self.canvas.draw_idle()
            return
        s = self.dataset.structure
        M = s.orth_matrix
        ax = self.figure.add_subplot(111, projection="3d")
        self.ax = ax

        # Cell edges: 12 segments between the corners of the fractional cube
        corners = np.array(list(itertools.product([0, 1], repeat=3)), float)
        for i, j in itertools.combinations(range(8), 2):
            if np.sum(np.abs(corners[i] - corners[j])) == 1:
                p, q = M @ corners[i], M @ corners[j]
                ax.plot(*zip(p, q), color="#555", lw=1.0)
        # a, b, c vectors from the origin
        for k, (name, col) in enumerate((("a", "#e34948"), ("b", "#1baf7a"), ("c", "#2a78d6"))):
            v = M[:, k]
            ax.quiver(0, 0, 0, *v, color=col, lw=2, arrow_length_ratio=0.08)
            ax.text(*(v * 1.08), name, color=col, fontsize=12, fontweight="bold")

        atoms = self._atoms_to_draw()
        if atoms:
            pos = np.array([a[2] for a in atoms])
            els = [a[1] for a in atoms]
            # Bonds
            if self.cb_bonds.isChecked() and len(atoms) <= MAX_BOND_ATOMS:
                radii = np.array([COVALENT_RADII.get(e, 1.5) for e in els])
                d = np.linalg.norm(pos[:, None, :] - pos[None, :, :], axis=-1)
                cutoff = (radii[:, None] + radii[None, :]) * 1.15
                ii, jj = np.where(np.triu((d < cutoff) & (d > 0.4), k=1))
                for i, j in zip(ii, jj):
                    ax.plot(*zip(pos[i], pos[j]), color="#9a9a9a", lw=1.6, alpha=0.8)
            # Atoms
            colors = [ELEMENT_COLORS.get(e, "#ff1493") for e in els]
            sizes = [60 + 140 * COVALENT_RADII.get(e, 1.2) for e in els]
            ax.scatter(pos[:, 0], pos[:, 1], pos[:, 2], s=sizes, c=colors,
                       edgecolors="#333", linewidths=0.6, depthshade=True, alpha=1.0)
            if self.cb_labels.isChecked():
                for lab, _, p in atoms:
                    ax.text(*p, f" {lab}", fontsize=7, color="#222")
            # Element legend
            handles = [Line2D([0], [0], marker="o", ls="", markersize=9,
                              markerfacecolor=ELEMENT_COLORS.get(e, "#ff1493"),
                              markeredgecolor="#333", label=e)
                       for e in sorted(set(els))]
            self.figure.legend(handles=handles, loc="lower left", frameon=False, title="Elements",
                               ncol=min(len(handles), 6))

        # True proportions (otherwise the cell looks distorted)
        allpts = np.array([M @ c for c in corners])
        lo, hi = allpts.min(axis=0), allpts.max(axis=0)
        ax.set_xlim(lo[0], hi[0])
        ax.set_ylim(lo[1], hi[1])
        ax.set_zlim(lo[2], hi[2])
        ax.set_box_aspect(hi - lo)
        ax.set_axis_off()
        title = f"{s.formula or self.dataset.title} — {s.space_group}"
        ax.set_title(title, fontsize=11)
        ax.view_init(elev=18, azim=-60)
        self._initial_limits = (lo, hi)
        self.figure.tight_layout()
        self.canvas.draw_idle()

    def _on_scroll(self, event) -> None:
        """Mouse-wheel zoom in the 3D view."""
        ax = getattr(self, "ax", None)
        if ax is None:
            return
        factor = 0.9 if event.button == "up" else 1.1
        for get, set_ in ((ax.get_xlim, ax.set_xlim), (ax.get_ylim, ax.set_ylim),
                          (ax.get_zlim, ax.set_zlim)):
            a, b = get()
            c, h = (a + b) / 2, (b - a) / 2 * factor
            set_(c - h, c + h)
        self.canvas.draw_idle()

    def export(self, path: str) -> None:
        """Export the current 3D view (PNG, PDF, SVG)."""
        # matplotlib loads these by name when saving: importing them here lets
        # PyInstaller see them and include them in the compiled application.
        import matplotlib.backends.backend_agg  # noqa: F401
        import matplotlib.backends.backend_pdf  # noqa: F401
        import matplotlib.backends.backend_svg  # noqa: F401
        self.figure.savefig(path, dpi=300 if path.lower().endswith(".png") else None,
                            facecolor="white")

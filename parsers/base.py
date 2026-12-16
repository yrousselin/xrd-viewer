"""
Data structures shared by all readers (parsers).

Every reader (XRDML, XY, CIF) returns a ``Dataset`` describing:
  - the curves to plot (``Curve``) for diffraction patterns;
  - the crystal structure (``CrystalStructure``) for CIF files;
  - the instrument parameters, grouped by topic (``ParamGroup``), each with a
    plain-language explanation for non-specialists.

Errors meant for the user are raised as ``UserFacingError``: they carry a
title, a clear message and a hint on how to fix the problem. The interface
shows them as they are.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

# --------------------------------------------------------------------------
# Kinds of measurement handled by the application
# --------------------------------------------------------------------------
KIND_XRD = "xrd"   # Powder X-ray diffraction
KIND_CIF = "cif"   # Crystal structure

KIND_LABELS = {
    KIND_XRD: "X-ray diffraction",
    KIND_CIF: "Crystal structure",
}


class UserFacingError(Exception):
    """Error whose message can be shown to the user as is.

    :param title: short dialog title (e.g. "Unreadable XRDML file")
    :param message: what went wrong
    :param hint: concrete advice to fix it (optional)
    """

    def __init__(self, title: str, message: str, hint: str = ""):
        super().__init__(message)
        self.title = title
        self.message = message
        self.hint = hint

    def full_text(self) -> str:
        return f"{self.message}\n\n💡 {self.hint}" if self.hint else self.message


@dataclass
class Param:
    """One parameter shown in the information panel."""

    name: str
    value: str
    help: str = ""


@dataclass
class ParamGroup:
    """A group of parameters (e.g. "X-ray source", "Scan")."""

    title: str
    params: list[Param] = field(default_factory=list)

    def add(self, name: str, value, help: str = "", unit: str = "") -> None:
        """Add a parameter if it has a value (empty values are skipped)."""
        if value is None or value == "":
            return
        text = f"{value} {unit}".strip() if unit else str(value)
        self.params.append(Param(name, text, help))


@dataclass
class Curve:
    """One 1D curve (diffraction pattern)."""

    x: np.ndarray
    y: np.ndarray
    label: str


@dataclass
class Atom:
    """One atom of the cell, in fractional and Cartesian coordinates."""

    label: str
    element: str
    frac: tuple[float, float, float]
    cart: tuple[float, float, float]
    occupancy: float = 1.0
    b_iso: float = 0.0          # isotropic displacement parameter B (Å²)


@dataclass
class CrystalStructure:
    """A crystal structure read from a CIF file."""

    a: float
    b: float
    c: float
    alpha: float
    beta: float
    gamma: float
    volume: float
    space_group: str = ""
    space_group_number: Optional[int] = None
    crystal_system: str = ""
    formula: str = ""
    z: str = ""
    # 3×3 fractional → Cartesian matrix (columns = a, b, c)
    orth_matrix: np.ndarray = field(default_factory=lambda: np.eye(3))
    asym_atoms: list[Atom] = field(default_factory=list)   # as written in the file
    cell_atoms: list[Atom] = field(default_factory=list)   # after symmetry
    symmetry_applied: bool = True
    has_displacement: bool = False   # True if the CIF gives Uiso/Biso values


@dataclass
class Dataset:
    """Complete result of reading a measurement file or folder."""

    kind: str
    source_path: Path
    title: str
    instrument: str = ""
    x_label: str = ""
    y_label: str = ""
    curves: list[Curve] = field(default_factory=list)
    param_groups: list[ParamGroup] = field(default_factory=list)
    structure: Optional[CrystalStructure] = None
    warnings: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)   # e.g. wavelength for d-spacing

    @property
    def kind_label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)


@dataclass
class Candidate:
    """A file (or folder) the open assistant proposes to open.

    The assistant analyses what the user selected and builds a list of
    candidates; each one explains what it contains and whether it is
    recommended. ``loader`` tells the reader how to open it.
    """

    kind: str
    path: Path
    display_name: str
    description: str
    recommended: bool = False
    reason: str = ""
    loader: str = ""          # "xrdml", "xrd_text", "cif"
    instrument: str = ""
    summary: str = ""
    supported: bool = True
    options: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Serialisable form (used by saved sessions)."""
        return {"kind": self.kind, "path": str(self.path), "display_name": self.display_name,
                "loader": self.loader, "options": self.options}

    @classmethod
    def from_dict(cls, d: dict) -> "Candidate":
        return cls(kind=d["kind"], path=Path(d["path"]), display_name=d.get("display_name", ""),
                   description="", loader=d.get("loader", ""), options=d.get("options", {}))


@dataclass
class Analysis:
    """Result of analysing a path chosen by the user (assistant step 2)."""

    selected_path: Path
    candidates: list[Candidate] = field(default_factory=list)
    # Messages (level, text); level ∈ {"ok", "info", "warn", "error"}
    messages: list[tuple[str, str]] = field(default_factory=list)
    error: Optional[UserFacingError] = None

    @property
    def best(self) -> Optional[Candidate]:
        """The recommended candidate (first ⭐), otherwise the first supported one."""
        for c in self.candidates:
            if c.recommended and c.supported:
                return c
        for c in self.candidates:
            if c.supported:
                return c
        return None


def fmt_num(value: Optional[float], digits: int = 4) -> str:
    """Readable number: trailing zeros removed (1.540600 → "1.5406")."""
    if value is None:
        return ""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not np.isfinite(v):
        return ""
    text = f"{v:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text

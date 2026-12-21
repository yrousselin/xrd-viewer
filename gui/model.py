"""
In-memory model of what is displayed: patterns (curves) with their style and
processing options, and global view settings.

A *pattern* is one curve: an experimental diffraction pattern, a simulated
pattern computed from a CIF. Datasets (files) and
patterns are separate because one CIF gives one structure AND one simulated
pattern, and one XRDML file may hold several scans.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

import numpy as np
from PyQt6.QtCore import Qt

from parsers.processing import Peak, smooth, snip_background

# Categorical palette (colour-blind safe), used in a FIXED order: a pattern keeps
# its colour for its whole life, whatever is added or removed.
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100",
                 "#e87ba4", "#008300", "#6250d6", "#e34948"]

LINE_STYLES = {
    "Solid": Qt.PenStyle.SolidLine, "Dashed": Qt.PenStyle.DashLine,
    "Dotted": Qt.PenStyle.DotLine, "Dash-dot": Qt.PenStyle.DashDotLine,
    "None": Qt.PenStyle.NoPen,
}
MARKERS = {"None": None, "Circle": "o", "Square": "s", "Triangle": "t",
           "Diamond": "d", "Cross": "x", "Plus": "+"}

LABEL_CONTENTS = {"hkl": "hkl", "d": "d-spacing", "x": "x-value",
                  "rel": "Relative intensity", "phase": "Phase name"}


@dataclass
class PatternStyle:
    color: str = SERIES_COLORS[0]
    default_color: str = SERIES_COLORS[0]
    line_style: str = "Solid"
    line_width: float = 1.5
    marker: str = "None"
    marker_size: float = 5.0
    opacity: float = 1.0


@dataclass
class Pattern:
    """One curve shown in a plot."""

    pid: str
    kind: str                       # "xrd"
    name: str
    x: np.ndarray                   # 2θ (°)
    y: np.ndarray
    dataset_key: str
    curve: int = 0                  # which scan of its file (0 = first)
    wavelength: Optional[float] = None
    simulated: bool = False
    reflections: list = field(default_factory=list)   # simulated patterns only
    style: PatternStyle = field(default_factory=PatternStyle)
    visible: bool = True
    # Position & scale (Inspector ▸ Format)
    x_offset: float = 0.0           # in ° 2θ: zero-shift correction
    y_offset: float = 0.0           # in % of the largest displayed intensity
    y_scale: float = 1.0
    # Processing (Inspector ▸ Parameters), experimental patterns only
    smoothing: int = 0              # Savitzky-Golay half-window, points
    show_background: bool = False
    subtract_background: bool = False
    background_window: float = 2.0  # SNIP window, base x units
    # Peaks found by Find Peaks (experimental) — simulated ones use reflections
    peaks: list[Peak] = field(default_factory=list)
    show_labels: bool = False
    y_unit_label: str = ""

    # ------------------------------------------------------------------ data
    def _step(self) -> float:
        d = np.diff(np.sort(self.x))
        return float(np.median(d)) if len(d) else 1.0

    def background(self) -> Optional[np.ndarray]:
        """Estimated background (SNIP) on the smoothed data, or None."""
        if self.simulated:
            return None
        window_pts = int(round(self.background_window / max(abs(self._step()), 1e-9)))
        return snip_background(self.smoothed(), window_pts)

    def smoothed(self) -> np.ndarray:
        return smooth(self.y, self.smoothing) if self.smoothing > 0 else self.y

    def processed(self) -> tuple[np.ndarray, np.ndarray]:
        """(x, y) after smoothing, background subtraction, X offset and Y scale.
        Normalisation, stacking and Y offset are view-level and applied later."""
        y = self.smoothed()
        if self.subtract_background and not self.simulated:
            y = y - self.background()
        return self.x + self.x_offset, y * self.y_scale

    # ------------------------------------------------------------------ session
    def state(self) -> dict:
        """What a saved session remembers about this pattern."""
        return {"name": self.name, "style": asdict(self.style), "visible": self.visible,
                "x_offset": self.x_offset, "y_offset": self.y_offset, "y_scale": self.y_scale,
                "smoothing": self.smoothing, "show_background": self.show_background,
                "subtract_background": self.subtract_background,
                "background_window": self.background_window, "show_labels": self.show_labels,
                "peaks": [asdict(pk) for pk in self.peaks] if not self.simulated else [],
                "wavelength": self.wavelength if not self.simulated else None}

    def apply_state(self, d: dict) -> None:
        for k, v in d.items():
            if k == "style":
                self.style = PatternStyle(**v)
            elif k == "peaks":
                if not self.simulated:
                    self.peaks = [Peak(**pk) for pk in v]
            elif k == "wavelength":
                if v:
                    self.wavelength = v
            elif hasattr(self, k):
                setattr(self, k, v)


@dataclass
class ViewSettings:
    """Global display options of the diffraction plot."""

    unit: str = "2theta"            # 2theta | d | inv_d | q   (diffraction only)
    log_y: bool = False
    stacked: bool = False
    stack_gap: float = 30.0         # % of the largest intensity between stacked patterns
    normalized: bool = False
    legend: bool = True
    show_title: bool = False
    title: str = ""
    font_size: int = 11             # axes, ticks and title
    legend_font_size: int = 11
    legend_position: str = "Top right"   # Top right | Top left | Bottom right | Bottom left
    label_font_size: int = 9        # peak labels (hkl, 2θ, d...)
    label_bold: bool = False
    text_color: str = "#222222"
    background: str = "#ffffff"
    grid: str = "Light"             # None | Light | Strong
    label_content: dict = field(default_factory=lambda: {"hkl": True, "d": False, "x": False,
                                                         "rel": False, "phase": False})
    label_threshold: float = 5.0    # % — weaker peaks get no label
    hide_overlap: bool = True
    reflection_markers: bool = True
    film: bool = False
    x_range: Optional[list] = None  # [min, max] set in Plot Range (None = whole scan)
    y_range: Optional[list] = None  # [min, max] set in Plot Range (None = automatic)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "ViewSettings":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

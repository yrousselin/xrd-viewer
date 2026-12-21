"""
Small dialogs opened from the menus ("Wavelength…", "Plot Range…", etc.).
Each one explains what its parameters do in plain words.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                             QDoubleSpinBox, QFormLayout, QLabel, QLineEdit,
                             QPushButton, QSpinBox, QVBoxLayout)

from parsers.xrd_simulation import PROFILES, WAVELENGTH_PRESETS, SimulationSettings


def dspin(value: float, lo: float, hi: float, step: float, decimals: int,
          suffix: str = "") -> QDoubleSpinBox:
    w = QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setDecimals(decimals)
    w.setSingleStep(step)
    w.setValue(value)
    if suffix:
        w.setSuffix(suffix)
    w.setKeyboardTracking(False)
    return w


class FormDialog(QDialog):
    """Dialog = explanation text + form + OK/Cancel."""

    def __init__(self, title: str, intro: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        if intro:
            lbl = QLabel(intro)
            lbl.setWordWrap(True)
            lbl.setObjectName("Hint")
            lay.addWidget(lbl)
        self.form = QFormLayout()
        lay.addLayout(self.form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                              QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class WavelengthDialog(FormDialog):
    """Radiation ▸ Wavelength… (for simulated patterns) or Pattern ▸ Set Wavelength…"""

    def __init__(self, wl1: float, wl2: float = 0.0, ratio: float = 0.5, use_ka2: bool = False,
                 for_pattern: bool = False, parent=None):
        intro = ("Wavelength of the incident radiation. It sets where peaks appear in 2θ and "
                 "converts angles into d-spacings (λ = 2d sin θ).")
        if for_pattern:
            intro += ("\n\nUse this when a text file (.xy) did not record the wavelength, or "
                      "the value is wrong.")
        super().__init__("Wavelength", intro, parent)
        self.preset = QComboBox()
        self.preset.addItem("Custom")
        for name, (a, b) in WAVELENGTH_PRESETS.items():
            self.preset.addItem(f"{name}  ({a:.5f} Å)", (a, b))
        self.wl1 = dspin(wl1, 0.01, 20, 0.0001, 6, " Å")
        self.form.addRow("Preset:", self.preset)
        self.form.addRow("λ (Kα1):", self.wl1)
        self.wl2 = dspin(wl2 or wl1, 0.01, 20, 0.0001, 6, " Å")
        self.ratio = dspin(ratio, 0, 1, 0.05, 3)
        self.ka2 = QCheckBox("Include the Kα2 line (doublet)")
        self.ka2.setChecked(use_ka2)
        if not for_pattern:
            self.form.addRow("λ (Kα2):", self.wl2)
            self.form.addRow("Kα2 / Kα1 ratio:", self.ratio)
            self.form.addRow("", self.ka2)
        self.preset.currentIndexChanged.connect(self._preset)

    def _preset(self, i: int) -> None:
        data = self.preset.itemData(i)
        if data:
            self.wl1.setValue(data[0])
            self.wl2.setValue(data[1])


class PlotRangeDialog(FormDialog):
    """Limits kept until they are changed here (Stack and Autoscale respect them)."""

    def __init__(self, xr: tuple, yr: tuple, auto_y: bool, x_label: str, parent=None):
        super().__init__("Plot Range", "Limits of the displayed area. They are kept when you "
                         "stack the patterns or click Autoscale. “Whole Scan” removes them.",
                         parent)
        self.whole = False
        self.xmin = dspin(xr[0], -1e9, 1e9, 1, 4)
        self.xmax = dspin(xr[1], -1e9, 1e9, 1, 4)
        self.auto_y = QCheckBox("Adjust the intensity axis automatically")
        self.ymin = dspin(yr[0], -1e12, 1e12, 100, 3)
        self.ymax = dspin(yr[1], -1e12, 1e12, 100, 3)
        self.form.addRow(f"{x_label} min:", self.xmin)
        self.form.addRow(f"{x_label} max:", self.xmax)
        self.form.addRow("", self.auto_y)
        self.form.addRow("Intensity min:", self.ymin)
        self.form.addRow("Intensity max:", self.ymax)
        for w in (self.ymin, self.ymax):
            self.auto_y.toggled.connect(w.setDisabled)
        self.auto_y.setChecked(auto_y)
        whole = QPushButton("Whole Scan")
        whole.setAutoDefault(False)
        whole.clicked.connect(self._whole_scan)
        self.form.addRow("", whole)

    def _whole_scan(self) -> None:
        self.whole = True
        self.accept()

    @staticmethod
    def _limits(a: float, b: float) -> Optional[list]:
        return [min(a, b), max(a, b)] if a != b else None

    def x_range(self) -> Optional[list]:
        return None if self.whole else self._limits(self.xmin.value(), self.xmax.value())

    def y_range(self) -> Optional[list]:
        if self.whole or self.auto_y.isChecked():
            return None
        return self._limits(self.ymin.value(), self.ymax.value())


class ReflexionsLimitDialog(FormDialog):
    def __init__(self, s: SimulationSettings, parent=None):
        super().__init__("Reflexions Limit",
                         "Range and detail of simulated patterns. A wider range or a smaller "
                         "step takes longer for very large cells.", parent)
        self.tmin = dspin(s.two_theta_min, 0.5, 170, 1, 2, " °")
        self.tmax = dspin(s.two_theta_max, 1, 175, 1, 2, " °")
        self.step = dspin(s.step, 0.001, 0.2, 0.005, 4, " °")
        self.minrel = dspin(s.min_rel_intensity, 0, 50, 0.05, 2, " %")
        self.auto = QCheckBox("Follow the range of the loaded experimental patterns")
        self.auto.setChecked(s.auto_from_experiment)
        self.form.addRow("2θ min:", self.tmin)
        self.form.addRow("2θ max:", self.tmax)
        self.form.addRow("Step:", self.step)
        self.form.addRow("Ignore reflections below:", self.minrel)
        self.form.addRow("", self.auto)


class BroadeningDialog(FormDialog):
    def __init__(self, s: SimulationSettings, parent=None):
        super().__init__("Instrumental Broadening",
                         "Shape and width of simulated peaks. Match the width to your "
                         "experimental peaks (typically 0.05–0.15° on a lab diffractometer).",
                         parent)
        self.profile = QComboBox()
        for k, v in PROFILES.items():
            self.profile.addItem(v, k)
        self.profile.setCurrentIndex(list(PROFILES).index(s.profile))
        self.eta = dspin(s.eta, 0, 1, 0.05, 2)
        self.fwhm = dspin(s.fwhm, 0.001, 5, 0.01, 4, " °")
        self.size = dspin(s.particle_size_nm, 0, 10000, 5, 1, " nm")
        self.size.setSpecialValueText("off")
        self.strain = dspin(s.strain_percent, 0, 5, 0.01, 3, " %")
        self.strain.setSpecialValueText("off")
        self.form.addRow("Peak function:", self.profile)
        self.form.addRow("Eta (Lorentzian fraction):", self.eta)
        self.form.addRow("Instrumental FWHM:", self.fwhm)
        self.form.addRow("Crystallite size:", self.size)
        self.form.addRow("Microstrain:", self.strain)


class GoToPeakDialog(FormDialog):
    def __init__(self, unit_name: str, parent=None):
        super().__init__("Go to Peak",
                         f"Type a position ({unit_name}), e.g. “28.44”, or Miller indices of a "
                         "simulated reflection, e.g. “1 1 1”, “111” or “(2 0 0)”.", parent)
        self.text = QLineEdit()
        self.form.addRow("Peak:", self.text)
        self.width = dspin(1.0, 0.01, 50, 0.5, 2)
        self.form.addRow("Half-width of the view:", self.width)

    def parsed(self) -> tuple[Optional[float], Optional[tuple]]:
        t = self.text.text().strip().strip("()").replace(",", " ")
        parts = t.split()
        try:
            if len(parts) == 3:
                return None, tuple(int(p) for p in parts)
            if len(parts) == 1 and parts[0].lstrip("-").isdigit() and len(parts[0].lstrip("-")) == 3 \
                    and "." not in parts[0]:
                digits = parts[0]
                return None, tuple(int(c) for c in digits)
            return float(t), None
        except ValueError:
            return None, None


class ScaleXDialog(FormDialog):
    def __init__(self, offset: float, unit: str, parent=None):
        super().__init__("Scale X Values",
                         "Shift the pattern along X (zero-shift or sample-displacement "
                         f"correction). The shift is in {unit} and applies to the selected "
                         "pattern only.", parent)
        self.offset = dspin(offset, -50, 50, 0.01, 4, f" {unit}")
        self.form.addRow("X offset:", self.offset)


class FindPeaksDialog(FormDialog):
    def __init__(self, kind: str, parent=None):
        unit = "° 2θ"
        super().__init__("Find Peaks",
                         "Automatic peak search on the selected pattern. Lower the threshold to "
                         "find weaker peaks; raise it if noise is detected as peaks. Results "
                         "appear in the Peak List (and as labels).", parent)
        self.threshold = dspin(3.0, 0.1, 90, 0.5, 1, " % of the strongest")
        self.sep = dspin(0.1, 0.001, 10, 0.01, 3, f" {unit}")
        self.smooth = QSpinBox()
        self.smooth.setRange(0, 25)
        self.smooth.setValue(2)
        self.form.addRow("Minimum height:", self.threshold)
        self.form.addRow("Minimum separation:", self.sep)
        self.form.addRow("Smoothing (points):", self.smooth)

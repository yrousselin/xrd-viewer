"""
Inspector (right-hand panel), with three tabs:

* **Format** — how things look: text, selected pattern (colour, line, marker,
  opacity), peak labels, position & scale, graph options;
* **Parameters** — physics: radiation, wavelength, peak profile, crystallite
  size and strain, displacement parameters and range of the SIMULATED
  patterns; smoothing, background and peak search of the selected
  EXPERIMENTAL pattern;
* **Info** — metadata read from the file (instrument, sample...).

The inspector edits the model objects (Pattern, ViewSettings,
SimulationSettings) in place and emits a signal; the main window redraws.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFormLayout,
                             QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QScrollArea, QSpinBox, QTabWidget,
                             QToolButton, QVBoxLayout, QWidget)

from parsers import Dataset
from parsers.xrd_simulation import (PROFILES, RADIATIONS, WAVELENGTH_PRESETS,
                                    SimulationSettings)

from .dialogs import dspin
from .model import LABEL_CONTENTS, LINE_STYLES, MARKERS, Pattern, ViewSettings
from .params_panel import ParamsPanel


class Section(QWidget):
    """Collapsible section with a "▼ TITLE" header, like macOS inspectors."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(2)
        self.head = QToolButton()
        self.head.setObjectName("SectionHead")
        # "&" would be read as a keyboard mnemonic by Qt: double it to display it
        self.head.setText(title.upper().replace("&", "&&"))
        self.head.setCheckable(True)
        self.head.setChecked(True)
        self.head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setArrowType(Qt.ArrowType.DownArrow)
        self.head.toggled.connect(self._toggle)
        lay.addWidget(self.head)
        self.body = QWidget()
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(10, 2, 4, 6)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        lay.addWidget(self.body)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setObjectName("Separator")
        lay.addWidget(line)

    def _toggle(self, on: bool) -> None:
        self.body.setVisible(on)
        self.head.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)

    def row(self, label: str, *widgets) -> None:
        if len(widgets) == 1:
            self.form.addRow(label, widgets[0])
        else:
            box = QHBoxLayout()
            for w in widgets:
                box.addWidget(w)
            box.addStretch(1)
            self.form.addRow(label, box)


class ColorButton(QPushButton):
    """Button showing a colour; clicking opens the system colour picker."""

    colorChanged = pyqtSignal(str)

    def __init__(self, color: str = "#000000", parent=None):
        super().__init__(parent)
        self.setFixedSize(56, 22)
        self.color = color
        self.clicked.connect(self._pick)
        self.set_color(color)

    def set_color(self, color: str) -> None:
        self.color = color
        self.setStyleSheet(f"background:{color}; border:1px solid #888; border-radius:4px;")

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self.color), self, "Choose a colour")
        if c.isValid():
            self.set_color(c.name())
            self.colorChanged.emit(c.name())


def _scroll(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.Shape.NoFrame)
    sa.setWidget(widget)
    return sa


class Inspector(QWidget):
    patternChanged = pyqtSignal()     # processing / position of the selected pattern
    styleEdited = pyqtSignal(str, object)   # (style attribute, value): applied to all selected
    applyStyleToAll = pyqtSignal()
    viewChanged = pyqtSignal()        # global view settings
    simulationChanged = pyqtSignal()  # simulation parameters (re-simulate)
    findPeaksRequested = pyqtSignal()
    wavelengthChanged = pyqtSignal()  # wavelength of the selected experimental pattern

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pattern: Optional[Pattern] = None
        self.view: ViewSettings = ViewSettings()
        self.sim: SimulationSettings = SimulationSettings()
        self._loading = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs)
        self.tabs.addTab(_scroll(self._build_format()), "Format")
        self.tabs.addTab(_scroll(self._build_parameters()), "Parameters")
        self.info = ParamsPanel()
        self.tabs.addTab(self.info, "Info")

    # =====================================================================
    #  Format tab
    # =====================================================================
    def _build_format(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 4, 6, 4)

        # ---- TEXT
        s = Section("Text")
        self.cb_legend = QCheckBox("Legend")
        self.cb_title = QCheckBox("Plot title")
        s.row("Annotation:", self.cb_legend, self.cb_title)
        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("Title shown above the plot")
        s.row("Title:", self.ed_title)
        self.sp_font = QSpinBox()
        self.sp_font.setRange(6, 32)
        self.sp_font.setSuffix(" pt")
        self.btn_text_color = ColorButton("#222222")
        self.btn_text_reset = QPushButton("Reset")
        s.row("Axes size:", self.sp_font, QLabel("Colour:"), self.btn_text_color, self.btn_text_reset)
        self.sp_legend_size = QSpinBox()
        self.sp_legend_size.setRange(6, 32)
        self.sp_legend_size.setSuffix(" pt")
        self.cmb_legend_pos = QComboBox()
        self.cmb_legend_pos.addItems(["Top right", "Top left", "Bottom right", "Bottom left"])
        self.cmb_legend_pos.setToolTip("Corner where the legend sits. You can also drag the "
                                       "legend with the mouse on the plot.")
        s.row("Legend size:", self.sp_legend_size, self.cmb_legend_pos)
        lay.addWidget(s)
        self.sp_legend_size.valueChanged.connect(lambda v: self._view("legend_font_size", v))
        self.cmb_legend_pos.currentTextChanged.connect(lambda v: self._view("legend_position", v))
        self.cb_legend.toggled.connect(lambda v: self._view("legend", v))
        self.cb_title.toggled.connect(lambda v: self._view("show_title", v))
        self.ed_title.editingFinished.connect(lambda: self._view("title", self.ed_title.text()))
        self.sp_font.valueChanged.connect(lambda v: self._view("font_size", v))
        self.btn_text_color.colorChanged.connect(lambda c: self._view("text_color", c))
        self.btn_text_reset.clicked.connect(self._reset_text)

        # ---- PLOT (selected pattern)
        s = self.sec_plot = Section("Plot")
        self.btn_color = ColorButton()
        self.btn_color_reset = QPushButton("Reset colour")
        s.row("Colour:", self.btn_color, self.btn_color_reset)
        self.cmb_line = QComboBox()
        self.cmb_line.addItems(list(LINE_STYLES))
        self.sp_width = dspin(1.5, 0.25, 10, 0.25, 2)
        s.row("Line style:", self.cmb_line, QLabel("Width:"), self.sp_width)
        self.cmb_marker = QComboBox()
        self.cmb_marker.addItems(list(MARKERS))
        self.sp_msize = dspin(5, 1, 30, 1, 0)
        s.row("Marker style:", self.cmb_marker, QLabel("Size:"), self.sp_msize)
        self.sp_opacity = QSpinBox()
        self.sp_opacity.setRange(5, 100)
        self.sp_opacity.setSuffix(" %")
        s.row("Opacity:", self.sp_opacity)
        self.btn_style_all = QPushButton("Apply line style to all patterns")
        self.btn_style_all.setToolTip("Copy line style, width, markers and opacity of this "
                                      "pattern to every pattern. Colours are kept.")
        self.btn_style_all.clicked.connect(self.applyStyleToAll.emit)
        s.row("", self.btn_style_all)
        hint = QLabel("Tip: ⌘-click several patterns in the list to change their style together.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        s.row("", hint)
        lay.addWidget(s)
        self.btn_color.colorChanged.connect(lambda c: self._style("color", c))
        self.btn_color_reset.clicked.connect(self._reset_color)
        self.cmb_line.currentTextChanged.connect(lambda v: self._style("line_style", v))
        self.sp_width.valueChanged.connect(lambda v: self._style("line_width", v))
        self.cmb_marker.currentTextChanged.connect(lambda v: self._style("marker", v))
        self.sp_msize.valueChanged.connect(lambda v: self._style("marker_size", v))
        self.sp_opacity.valueChanged.connect(lambda v: self._style("opacity", v / 100))

        # ---- PEAK LABELS
        s = self.sec_labels = Section("Peak labels")
        self.cb_labels = QCheckBox("Show labels on the selected pattern")
        s.row("", self.cb_labels)
        self.sp_thresh = dspin(5, 0, 100, 1, 1, " %")
        s.row("Threshold:", self.sp_thresh)
        self.sp_label_size = QSpinBox()
        self.sp_label_size.setRange(5, 32)
        self.sp_label_size.setSuffix(" pt")
        self.sp_label_size.setToolTip("Size of the peak labels (hkl, 2θ, d...) on the plot "
                                      "and in exported graphics. Applies to all patterns.")
        self.cb_label_bold = QCheckBox("Bold")
        s.row("Label size:", self.sp_label_size, self.cb_label_bold)
        self.sp_label_size.valueChanged.connect(lambda v: self._view("label_font_size", v))
        self.cb_label_bold.toggled.connect(lambda v: self._view("label_bold", v))
        self.cb_content = {}
        boxes = []
        for key, text in LABEL_CONTENTS.items():
            cb = QCheckBox(text)
            cb.toggled.connect(lambda v, k=key: self._label_content(k, v))
            self.cb_content[key] = cb
            boxes.append(cb)
        s.row("Content:", boxes[0], boxes[1])
        s.row("", boxes[2], boxes[3])
        s.row("", boxes[4])
        self.cb_overlap = QCheckBox("Hide overlapping labels (affects all patterns)")
        self.cb_ticks = QCheckBox("Reflection markers under simulated patterns")
        s.row("", self.cb_overlap)
        s.row("", self.cb_ticks)
        lay.addWidget(s)
        self.cb_labels.toggled.connect(lambda v: self._pattern_attr("show_labels", v))
        self.sp_thresh.valueChanged.connect(lambda v: self._view("label_threshold", v))
        self.cb_overlap.toggled.connect(lambda v: self._view("hide_overlap", v))
        self.cb_ticks.toggled.connect(lambda v: self._view("reflection_markers", v))

        # ---- POSITION & SCALE
        s = self.sec_pos = Section("Position & scale")
        self.sp_xoff = dspin(0, -50, 50, 0.01, 4)
        self.sp_xoff.setToolTip("Shift along X in ° 2θ: zero-shift correction.")
        self.sp_yoff = dspin(0, -200, 200, 5, 1, " %")
        self.sp_yoff.setToolTip("Vertical shift, in % of the strongest displayed intensity.")
        self.sp_yscale = dspin(1, 0.001, 1000, 0.1, 3, " ×")
        self.btn_pos_reset = QPushButton("Reset")
        s.row("X offset:", self.sp_xoff)
        s.row("Y offset:", self.sp_yoff)
        s.row("Y scale:", self.sp_yscale, self.btn_pos_reset)
        lay.addWidget(s)
        self.sp_xoff.valueChanged.connect(lambda v: self._pattern_attr("x_offset", v))
        self.sp_yoff.valueChanged.connect(lambda v: self._pattern_attr("y_offset", v))
        self.sp_yscale.valueChanged.connect(lambda v: self._pattern_attr("y_scale", v))
        self.btn_pos_reset.clicked.connect(self._reset_position)

        # ---- GRAPH OPTIONS
        s = Section("Graph options")
        self.btn_bg = ColorButton("#ffffff")
        s.row("Background:", self.btn_bg)
        self.cmb_grid = QComboBox()
        self.cmb_grid.addItems(["None", "Light", "Strong"])
        s.row("Gridlines:", self.cmb_grid)
        self.cb_stack = QCheckBox("Stacked")
        self.sp_gap = dspin(30, 0, 300, 5, 0, " %")
        s.row("Layout:", self.cb_stack, QLabel("Gap:"), self.sp_gap)
        self.cb_norm = QCheckBox("Normalised (max = 1)")
        self.cb_log = QCheckBox("Logarithmic Y")
        s.row("", self.cb_norm, self.cb_log)
        self.cb_film = QCheckBox("Film strip under the graph")
        s.row("", self.cb_film)
        lay.addWidget(s)
        self.btn_bg.colorChanged.connect(lambda c: self._view("background", c))
        self.cmb_grid.currentTextChanged.connect(lambda v: self._view("grid", v))
        self.cb_stack.toggled.connect(lambda v: self._view("stacked", v))
        self.sp_gap.valueChanged.connect(lambda v: self._view("stack_gap", v))
        self.cb_norm.toggled.connect(lambda v: self._view("normalized", v))
        self.cb_log.toggled.connect(lambda v: self._view("log_y", v))
        self.cb_film.toggled.connect(lambda v: self._view("film", v))
        lay.addStretch(1)
        return w

    # =====================================================================
    #  Parameters tab
    # =====================================================================
    def _build_parameters(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 4, 6, 4)
        note = QLabel("The first sections set how patterns are SIMULATED from CIF files. "
                      "“Processing” acts on the selected EXPERIMENTAL pattern.")
        note.setWordWrap(True)
        note.setObjectName("Hint")
        lay.addWidget(note)

        s = Section("Instrument (simulation)")
        self.cmb_rad = QComboBox()
        for k, v in RADIATIONS.items():
            self.cmb_rad.addItem(v, k)
        s.row("Radiation:", self.cmb_rad)
        self.cmb_preset = QComboBox()
        self.cmb_preset.addItem("Custom", None)
        for name, (a, b) in WAVELENGTH_PRESETS.items():
            self.cmb_preset.addItem(name, (a, b))
        self.sp_wl = dspin(1.5406, 0.01, 20, 0.0001, 5, " Å")
        s.row("Wavelength:", self.sp_wl, self.cmb_preset)
        self.cb_ka2 = QCheckBox("Kα2 doublet")
        s.row("", self.cb_ka2)
        self.cb_auto = QCheckBox("Follow loaded patterns (λ, 2θ range)")
        self.cb_auto.setToolTip("Use the wavelength and the 2θ range of the experimental "
                                "patterns, so simulations line up with them.")
        s.row("", self.cb_auto)
        lay.addWidget(s)
        self.cmb_rad.currentIndexChanged.connect(
            lambda i: self._sim("radiation", self.cmb_rad.itemData(i)))
        self.sp_wl.valueChanged.connect(self._wl_changed)
        self.cmb_preset.currentIndexChanged.connect(self._preset_changed)
        self.cb_ka2.toggled.connect(lambda v: self._sim("use_ka2", v))
        self.cb_auto.toggled.connect(lambda v: self._sim("auto_from_experiment", v))

        s = Section("Peak profile")
        self.cmb_profile = QComboBox()
        for k, v in PROFILES.items():
            self.cmb_profile.addItem(v, k)
        s.row("Peak profile:", self.cmb_profile)
        self.sp_eta = dspin(0.5, 0, 1, 0.05, 2)
        s.row("Eta:", self.sp_eta)
        self.sp_fwhm = dspin(0.1, 0.001, 5, 0.01, 4, " °")
        s.row("Peak width:", self.sp_fwhm)
        lay.addWidget(s)
        self.cmb_profile.currentIndexChanged.connect(
            lambda i: self._sim("profile", self.cmb_profile.itemData(i)))
        self.sp_eta.valueChanged.connect(lambda v: self._sim("eta", v))
        self.sp_fwhm.valueChanged.connect(lambda v: self._sim("fwhm", v))

        s = Section("Particle size & strain")
        self.sp_size = dspin(0, 0, 10000, 5, 1, " nm")
        self.sp_size.setSpecialValueText("off")
        self.sp_size.setToolTip("Crystallite size (Scherrer broadening). 0 = no size effect.")
        self.sp_strain = dspin(0, 0, 5, 0.01, 3, " %")
        self.sp_strain.setSpecialValueText("off")
        s.row("Particle size:", self.sp_size)
        s.row("Iso strain:", self.sp_strain)
        lay.addWidget(s)
        self.sp_size.valueChanged.connect(lambda v: self._sim("particle_size_nm", v))
        self.sp_strain.valueChanged.connect(lambda v: self._sim("strain_percent", v))

        s = Section("Temperature")
        self.cb_disp = QCheckBox("Use displacement parameters from the CIF")
        self.cb_disp.setToolTip("Thermal vibrations (Uiso/Biso) weaken high-angle peaks.")
        self.sp_b = dspin(0, 0, 20, 0.1, 2, " Å²")
        s.row("", self.cb_disp)
        s.row("B (if none in CIF):", self.sp_b)
        lay.addWidget(s)
        self.cb_disp.toggled.connect(lambda v: self._sim("use_displacement", v))
        self.sp_b.valueChanged.connect(lambda v: self._sim("b_global", v))

        s = Section("Range")
        self.sp_tmin = dspin(5, 0.5, 170, 1, 2, " °")
        self.sp_tmax = dspin(90, 1, 175, 1, 2, " °")
        self.sp_step = dspin(0.01, 0.001, 0.2, 0.005, 4, " °")
        self.sp_minrel = dspin(0.05, 0, 50, 0.05, 2, " %")
        s.row("2θ min:", self.sp_tmin)
        s.row("2θ max:", self.sp_tmax)
        s.row("Step:", self.sp_step)
        s.row("Min. intensity:", self.sp_minrel)
        lay.addWidget(s)
        self.sp_tmin.valueChanged.connect(lambda v: self._sim("two_theta_min", v, manual_range=True))
        self.sp_tmax.valueChanged.connect(lambda v: self._sim("two_theta_max", v, manual_range=True))
        self.sp_step.valueChanged.connect(lambda v: self._sim("step", v))
        self.sp_minrel.valueChanged.connect(lambda v: self._sim("min_rel_intensity", v))

        s = self.sec_proc = Section("Processing (selected pattern)")
        self.sp_pwl = dspin(1.5406, 0.01, 20, 0.0001, 5, " Å")
        self.sp_pwl.setToolTip("Wavelength of this experimental pattern (used for d-spacings "
                               "and unit conversion).")
        s.row("Wavelength:", self.sp_pwl)
        self.sp_smooth = QSpinBox()
        self.sp_smooth.setRange(0, 50)
        self.sp_smooth.setSpecialValueText("off")
        self.sp_smooth.setSuffix(" pts")
        self.sp_smooth.setToolTip("Savitzky-Golay smoothing radius (points).")
        s.row("Smoothing:", self.sp_smooth)
        self.cb_bg_show = QCheckBox("Show")
        self.cb_bg_sub = QCheckBox("Subtract")
        self.sp_bg_win = dspin(2.0, 0.05, 50, 0.5, 2)
        self.sp_bg_win.setToolTip("Width of the background estimator (SNIP): about the width "
                                  "of the broadest peak or hump.")
        s.row("Background:", self.cb_bg_show, self.cb_bg_sub)
        s.row("Window:", self.sp_bg_win)
        self.btn_peaks = QPushButton("🔍  Find Peaks…")
        s.row("", self.btn_peaks)
        lay.addWidget(s)
        self.sp_pwl.valueChanged.connect(self._pattern_wl)
        self.sp_smooth.valueChanged.connect(lambda v: self._pattern_attr("smoothing", v))
        self.cb_bg_show.toggled.connect(lambda v: self._pattern_attr("show_background", v))
        self.cb_bg_sub.toggled.connect(lambda v: self._pattern_attr("subtract_background", v))
        self.sp_bg_win.valueChanged.connect(lambda v: self._pattern_attr("background_window", v))
        self.btn_peaks.clicked.connect(self.findPeaksRequested.emit)
        lay.addStretch(1)
        return w

    # =====================================================================
    #  Populate from the model
    # =====================================================================
    def set_state(self, pattern: Optional[Pattern], view: ViewSettings,
                  sim: SimulationSettings, dataset: Optional[Dataset], note: str = "") -> None:
        self._loading = True
        self.pattern, self.view, self.sim = pattern, view, sim
        v = view
        self.cb_legend.setChecked(v.legend)
        self.cb_title.setChecked(v.show_title)
        self.ed_title.setText(v.title)
        self.sp_font.setValue(v.font_size)
        self.sp_legend_size.setValue(v.legend_font_size)
        self.cmb_legend_pos.setCurrentText(v.legend_position)
        self.sp_label_size.setValue(v.label_font_size)
        self.cb_label_bold.setChecked(v.label_bold)
        self.btn_text_color.set_color(v.text_color)
        self.sp_thresh.setValue(v.label_threshold)
        for k, cb in self.cb_content.items():
            cb.setChecked(bool(v.label_content.get(k)))
        self.cb_overlap.setChecked(v.hide_overlap)
        self.cb_ticks.setChecked(v.reflection_markers)
        self.btn_bg.set_color(v.background)
        self.cmb_grid.setCurrentText(v.grid)
        self.cb_stack.setChecked(v.stacked)
        self.sp_gap.setValue(v.stack_gap)
        self.cb_norm.setChecked(v.normalized)
        self.cb_log.setChecked(v.log_y)
        self.cb_film.setChecked(v.film)

        has_p = pattern is not None
        for sec in (self.sec_plot, self.sec_labels, self.sec_pos):
            sec.body.setEnabled(has_p)
        self.cb_overlap.setEnabled(True)
        self.cb_ticks.setEnabled(True)
        if has_p:
            st = pattern.style
            self.btn_color.set_color(st.color)
            self.cmb_line.setCurrentText(st.line_style)
            self.sp_width.setValue(st.line_width)
            self.cmb_marker.setCurrentText(st.marker)
            self.sp_msize.setValue(st.marker_size)
            self.sp_opacity.setValue(int(round(st.opacity * 100)))
            self.cb_labels.setChecked(pattern.show_labels)
            self.sp_xoff.setValue(pattern.x_offset)
            self.sp_yoff.setValue(pattern.y_offset)
            self.sp_yscale.setValue(pattern.y_scale)
        exp = has_p and not pattern.simulated
        self.sec_proc.body.setEnabled(exp)
        if exp:
            self.sp_pwl.setValue(pattern.wavelength or 1.5406)
            self.sp_smooth.setValue(pattern.smoothing)
            self.cb_bg_show.setChecked(pattern.show_background)
            self.cb_bg_sub.setChecked(pattern.subtract_background)
            self.sp_bg_win.setValue(pattern.background_window)
            self.sp_bg_win.setSuffix(" °")

        s = sim
        self.cmb_rad.setCurrentIndex(list(RADIATIONS).index(s.radiation))
        self.sp_wl.setValue(s.wavelength)
        self.cmb_preset.setCurrentIndex(self._preset_index(s.wavelength))
        self.cb_ka2.setChecked(s.use_ka2)
        self.cb_auto.setChecked(s.auto_from_experiment)
        self.cmb_profile.setCurrentIndex(list(PROFILES).index(s.profile))
        self.sp_eta.setValue(s.eta)
        self.sp_fwhm.setValue(s.fwhm)
        self.sp_size.setValue(s.particle_size_nm)
        self.sp_strain.setValue(s.strain_percent)
        self.cb_disp.setChecked(s.use_displacement)
        self.sp_b.setValue(s.b_global)
        self.sp_tmin.setValue(s.two_theta_min)
        self.sp_tmax.setValue(s.two_theta_max)
        self.sp_step.setValue(s.step)
        self.sp_minrel.setValue(s.min_rel_intensity)
        self._loading = False
        self.info.show_dataset(dataset, note)

    def _preset_index(self, wl: float) -> int:
        for i in range(1, self.cmb_preset.count()):
            if abs(self.cmb_preset.itemData(i)[0] - wl) < 2e-4:
                return i
        return 0

    # =====================================================================
    #  Edits
    # =====================================================================
    def _view(self, attr: str, value) -> None:
        if self._loading:
            return
        setattr(self.view, attr, value)
        self.viewChanged.emit()

    def _label_content(self, key: str, value: bool) -> None:
        if self._loading:
            return
        self.view.label_content[key] = value
        self.viewChanged.emit()

    def _style(self, attr: str, value) -> None:
        if self._loading or self.pattern is None:
            return
        # The main window applies it to every pattern selected in the list
        self.styleEdited.emit(attr, value)

    def _pattern_attr(self, attr: str, value) -> None:
        if self._loading or self.pattern is None:
            return
        setattr(self.pattern, attr, value)
        self.patternChanged.emit()

    def _pattern_wl(self, value: float) -> None:
        if self._loading or self.pattern is None or self.pattern.simulated:
            return
        self.pattern.wavelength = value
        self.wavelengthChanged.emit()

    def _sim(self, attr: str, value, manual_range: bool = False) -> None:
        if self._loading:
            return
        setattr(self.sim, attr, value)
        if manual_range and self.sim.auto_from_experiment:
            self.sim.auto_from_experiment = False
            self._loading = True
            self.cb_auto.setChecked(False)
            self._loading = False
        self.simulationChanged.emit()

    def _wl_changed(self, value: float) -> None:
        if self._loading:
            return
        self.sim.wavelength = value
        i = self._preset_index(value)
        if i:
            self.sim.wavelength2 = self.cmb_preset.itemData(i)[1]
        self.sim.auto_from_experiment = False
        self._loading = True
        self.cmb_preset.setCurrentIndex(i)
        self.cb_auto.setChecked(False)
        self._loading = False
        self.simulationChanged.emit()

    def _preset_changed(self, i: int) -> None:
        if self._loading:
            return
        data = self.cmb_preset.itemData(i)
        if data:
            self.sp_wl.setValue(data[0])   # triggers _wl_changed

    def _reset_text(self) -> None:
        self.view.font_size = 11
        self.view.legend_font_size = 11
        self.view.legend_position = "Top right"
        self.view.label_font_size = 9
        self.view.label_bold = False
        self.view.text_color = "#222222"
        self.set_state(self.pattern, self.view, self.sim, self.info.dataset)
        self.viewChanged.emit()

    def _reset_color(self) -> None:
        if self.pattern is not None:
            self.pattern.style.color = self.pattern.style.default_color
            self.btn_color.set_color(self.pattern.style.color)
            self.patternChanged.emit()

    def _reset_position(self) -> None:
        if self.pattern is not None:
            self.pattern.x_offset, self.pattern.y_offset, self.pattern.y_scale = 0.0, 0.0, 1.0
            self.set_state(self.pattern, self.view, self.sim, self.info.dataset)
            self.patternChanged.emit()

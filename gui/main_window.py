"""
Main window.

  ┌──────────────────────────────────────────────────────────────────────────┐
  │ Toolbar: Patterns · Add · Cursor Ruler Labels · Zoom Autoscale · Stack    │
  │          Film Log · Peaks · Export ······ Updates · Inspector             │
  ├────────────┬─────────────────────────────────────────┬──────────────────┤
  │ Patterns   │  Tabs: Diffraction | Structure            │ Inspector         │
  │ (tree with │                                           │ Format/Parameters │
  │ checkboxes)│                                           │ /Info             │
  │            ├─────────────────────────────────────────┤                  │
  │            │  Peak List (optional)                     │                  │
  ├────────────┴─────────────────────────────────────────┴──────────────────┤
  │ Status bar: file · type · instrument · cursor position                    │
  └──────────────────────────────────────────────────────────────────────────┘

Opening a CIF adds the structure (Structure tab) AND its simulated powder
pattern to the Diffraction tab, next to the measured patterns.
"""

from __future__ import annotations

import html
import io
import itertools
import json
from pathlib import Path
from typing import Optional

import numpy as np
from PyQt6.QtCore import QItemSelectionModel, QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import (QAction, QActionGroup, QColor, QFont, QGuiApplication,
                         QIcon, QImage, QKeySequence, QPainter, QPixmap)
from PyQt6.QtWidgets import (QColorDialog, QDockWidget, QFileDialog, QFrame,
                             QHBoxLayout, QInputDialog, QLabel, QMainWindow,
                             QMenu, QMessageBox, QPushButton, QSizePolicy,
                             QStackedWidget, QTabWidget, QToolBar,
                             QToolButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from parsers import (KIND_CIF, KIND_XRD, Analysis,
                     Candidate, Dataset, UserFacingError, analyze_path,
                     load_candidate)
from parsers.base import fmt_num
from parsers.exporters import (write_csv_columns, write_peaks_csv,
                               write_reflections_csv, write_xy, write_xyz)
from parsers.processing import UNITS, convert_x, d_spacing, find_peaks
from parsers.xrd_simulation import (PROFILES, RADIATIONS, PowderSimulator,
                                    SimulationSettings)

from . import dialogs
from .inspector import Inspector
from .model import (LABEL_CONTENTS, LINE_STYLES, MARKERS, SERIES_COLORS,
                    Pattern, PatternStyle, ViewSettings)
from .open_assistant import OpenAssistant
from .peak_table import PeakTable, match_peaks
from .plot_widget import PatternPlot
from .structure_view import StructureView
from .updates import checker
from .version import __version__

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"
WINDOWS: list = []          # keeps extra windows (File ▸ New Window) alive
SESSION_FILTER = "Viewer session (*.mvsession)"
TAB_XRD, TAB_CIF = 0, 1


def emoji_icon(char: str, size: int = 64) -> QIcon:
    """Toolbar icon drawn from an emoji glyph (no image files needed)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    f = QFont()
    f.setPixelSize(int(size * 0.72))
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, char)
    p.end()
    return QIcon(pm)


def swatch(color: str, dashed: bool = False) -> QIcon:
    pm = QPixmap(16, 16)
    pm.fill(QColor(color))
    if dashed:
        p = QPainter(pm)
        p.fillRect(5, 0, 3, 16, QColor("white"))
        p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("XRD Viewer")
        self.resize(1500, 900)
        self.setAcceptDrops(True)
        self.settings = QSettings()

        self.datasets: dict[str, Dataset] = {}
        self.sources: dict[str, Candidate] = {}
        self.patterns: dict[str, Pattern] = {}
        self.order: dict[str, list[str]] = {KIND_XRD: []}
        self.views = {KIND_XRD: ViewSettings()}
        self.sim = SimulationSettings()
        self.simulator = PowderSimulator()
        self.sim_of_cif: dict[str, str] = {}       # CIF dataset key → simulated pattern id
        self._ids = itertools.count(1)
        self.current_pid: Optional[str] = None
        self.current_cif: Optional[str] = None
        self.session_path: Optional[Path] = None
        self.printer = None
        self._ka2_auto_done = False

        self._sim_timer = QTimer(self)
        self._sim_timer.setSingleShot(True)
        self._sim_timer.setInterval(150)
        self._sim_timer.timeout.connect(self._resimulate)

        self._build_central()
        self._build_docks()
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()
        self._refresh_all()

    # =====================================================================
    #  Construction
    # =====================================================================
    def _build_central(self) -> None:
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome())
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.plots = {KIND_XRD: PatternPlot(KIND_XRD)}
        for plot in self.plots.values():
            plot.pointClicked.connect(lambda t: self.statusBar().showMessage(t, 20000))
            plot.cursorMoved.connect(lambda t: self.lbl_cursor.setText(t))
            plot.patternClicked.connect(self._select_pattern)
        self.tabs.addTab(self.plots[KIND_XRD], "📈  Diffraction")
        self.structure = StructureView()
        self.tabs.addTab(self.structure, "💎  Structure")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.addStretch(1)
        box = QFrame()
        box.setObjectName("DropZone")
        box.setMaximumWidth(780)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(40, 36, 40, 36)
        lay.setSpacing(14)
        t = QLabel("Welcome 👋")
        t.setObjectName("WelcomeTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        sub = QLabel("This application displays your <b>X-ray diffraction</b> patterns (.xrdml, "
                     ".xy) and "
                     "<b>crystal structures</b> (.cif) — whose powder patterns are simulated "
                     "and overlaid on your measurements.<br><br>Not sure which file to choose? "
                     "No worries: the assistant guides you step by step.")
        sub.setWordWrap(True)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setObjectName("WelcomeText")
        lay.addWidget(sub)
        btn = QPushButton("📂  Open a measurement (guided assistant)")
        btn.setObjectName("BigButton")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda: self.open_assistant())
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)
        drop = QLabel("… or drag and drop a file or measurement folder here.\n"
                      "Its type is recognised automatically.")
        drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop.setObjectName("Hint")
        lay.addWidget(drop)
        if EXAMPLES_DIR.exists():
            ex = QPushButton("🧪  Try with the example files")
            ex.setFlat(True)
            ex.setCursor(Qt.CursorShape.PointingHandCursor)
            ex.clicked.connect(lambda: self.open_assistant(start_dir=str(EXAMPLES_DIR)))
            r2 = QHBoxLayout()
            r2.addStretch(1)
            r2.addWidget(ex)
            r2.addStretch(1)
            lay.addLayout(r2)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(box, 3)
        h.addStretch(1)
        outer.addLayout(h)
        outer.addStretch(2)
        return page

    def _build_docks(self) -> None:
        # Patterns (left)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 6, 6)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(14, 14))
        # ⌘-click / ⇧-click select several patterns: style changes apply to all of them
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.itemChanged.connect(self._tree_checked)
        self.tree.currentItemChanged.connect(self._tree_selected)
        ll.addWidget(self.tree, 1)
        hint = QLabel("Top of the list = top of the plot. Tick to show / hide. "
                      "⌘-click or ⇧-click to select several patterns and change their "
                      "style together. Right-click for options.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        ll.addWidget(hint)
        row = QHBoxLayout()
        b_add = QPushButton("＋ Add")
        b_add.clicked.connect(lambda: self.open_assistant())
        b_rem = QPushButton("Remove")
        b_rem.clicked.connect(self.remove_selected)
        row.addWidget(b_add)
        row.addWidget(b_rem)
        ll.addLayout(row)
        self.dock_patterns = QDockWidget("Patterns", self)
        self.dock_patterns.setObjectName("DockPatterns")
        self.dock_patterns.setWidget(left)
        self.dock_patterns.setMinimumWidth(230)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock_patterns)

        # Inspector (right)
        self.inspector = Inspector()
        self.inspector.patternChanged.connect(self._pattern_edited)
        self.inspector.styleEdited.connect(self._style_edited)
        self.inspector.applyStyleToAll.connect(self.apply_style_to_all)
        self.inspector.viewChanged.connect(lambda: self._redraw(self._current_kind()))
        self.inspector.simulationChanged.connect(self._sim_timer.start)
        self.inspector.findPeaksRequested.connect(self.find_peaks)
        self.inspector.wavelengthChanged.connect(self._exp_wavelength_changed)
        self.dock_inspector = QDockWidget("Inspector", self)
        self.dock_inspector.setObjectName("DockInspector")
        self.dock_inspector.setWidget(self.inspector)
        self.dock_inspector.setMinimumWidth(360)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_inspector)

        # Peak list (bottom)
        self.peak_table = PeakTable()
        self.peak_table.goTo.connect(self._go_to_base_x)
        self.peak_table.exportRequested.connect(self.export_peak_list)
        self.peak_table.findRequested.connect(self.find_peaks)
        self.dock_peaks = QDockWidget("Peak List", self)
        self.dock_peaks.setObjectName("DockPeaks")
        self.dock_peaks.setWidget(self.peak_table)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock_peaks)
        self.dock_peaks.hide()

    # =====================================================================
    #  Actions, menus, toolbar
    # =====================================================================
    def _act(self, text, slot=None, shortcut=None, tip="", checkable=False, group=None,
             data=None) -> QAction:
        a = QAction(text, self)
        if slot is not None:
            a.triggered.connect(slot)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        a.setCheckable(checkable)
        if group is not None:
            group.addAction(a)
        if data is not None:
            a.setData(data)
        return a

    def _build_actions(self) -> None:
        A = self._act
        # File
        self.a_new = A("New Window", self.new_window, QKeySequence.StandardKey.New)
        self.a_open = A("Open…", lambda: self.open_assistant(), QKeySequence.StandardKey.Open,
                        "Open a measurement with the guided assistant")
        self.a_add_exp = A("Experimental Pattern…", lambda: self.open_assistant(start_kind=KIND_XRD))
        self.a_add_cif = A("Simulated Pattern from CIF…", lambda: self.open_assistant(start_kind=KIND_CIF))
        self.a_close = A("Close", self.close, QKeySequence.StandardKey.Close)
        self.a_open_session = A("Open Session…", lambda: self.open_session(), "Ctrl+Shift+O")
        self.a_save = A("Save Session…", lambda: self.save_session(), QKeySequence.StandardKey.Save,
                        "Save the list of files, styles and settings to reopen them later")
        self.a_save_as = A("Save Session As…", lambda: self.save_session(ask=True), "Ctrl+Shift+S")
        self.a_export_gfx = A("Export Graphics…", self.export_graphics, "Ctrl+E",
                              "Save the current plot as PNG, PDF, SVG or TIFF")
        self.a_xy_current = A("Selected Pattern as XY…", lambda: self.export_xy(KIND_XRD))
        self.a_xy_all = A("Visible Patterns as XY (one file each)…", lambda: self.export_xy_all(KIND_XRD))
        self.a_csv_all = A("Visible Patterns as CSV (columns)…", lambda: self.export_csv(KIND_XRD))
        self.a_refl = A("Reflection List of Selected Simulation (CSV)…", self.export_reflections)
        self.a_peaks_csv = A("Peak List (CSV)…", self.export_peak_list)
        self.a_xyz = A("Cell Coordinates (XYZ)…", self.export_xyz)
        self.a_cif_copy = A("Copy of the CIF File…", self.export_cif_copy)
        self.a_struct_img = A("3D View Image…", self.export_structure_image)
        self.a_page = A("Page Setup…", self.page_setup, "Ctrl+Shift+P")
        self.a_print = A("Print…", self.print_plot, QKeySequence.StandardKey.Print)
        self.a_quit = A("Quit", self.close_all, QKeySequence.StandardKey.Quit)
        self.a_quit.setMenuRole(QAction.MenuRole.QuitRole)
        # Edit
        self.a_copy_img = A("Copy Graph as Image", self.copy_graph, "Ctrl+Shift+C")
        self.a_copy_data = A("Copy Visible Data", self.copy_data, "Ctrl+Alt+C",
                             "Copy the visible patterns as tab-separated text (paste into Excel)")
        self.a_copy_params = A("Copy Parameters", lambda: self.inspector.info.copy_to_clipboard())
        # View
        self.a_film = A("Film", lambda v: self._set_view("film", v), checkable=True,
                        tip="Show a film strip (Debye-Scherrer style) under the graph")
        self.grid_group = QActionGroup(self)
        self.a_grid = {g: A(g, lambda _=False, g=g: self._set_view("grid", g), checkable=True,
                            group=self.grid_group) for g in ("None", "Light", "Strong")}
        self.a_log = A("Logarithmic Y-Axis", lambda v: self._set_view("log_y", v), checkable=True)
        self.a_stacked = A("Stacked", lambda: self._set_view("stacked", True), "Ctrl+Shift+K",
                           checkable=True)
        self.a_collapsed = A("Collapsed", lambda: self._set_view("stacked", False), "Ctrl+Alt+K",
                             checkable=True)
        self.a_norm = A("Normalised", lambda v: self._set_view("normalized", v), "Ctrl+Alt+N",
                        checkable=True)
        self.a_range = A("Plot Range…", self.plot_range, "Ctrl+L")
        self.a_autoscale = A("Autoscale", self.autoscale, "Ctrl+0")
        self.a_zoom_in = A("Zoom In", lambda: self._plot().zoom(0.5), QKeySequence.StandardKey.ZoomIn)
        self.a_zoom_out = A("Zoom Out", lambda: self._plot().zoom(2.0), QKeySequence.StandardKey.ZoomOut)
        self.a_markers = A("Reflection Markers", lambda v: self._set_view("reflection_markers", v),
                           checkable=True)
        self.a_legend = A("Legend", lambda v: self._set_view("legend", v), checkable=True)
        self.a_title = A("Plot Title…", self.edit_title)
        self.a_fullscreen = A("Enter Full Screen", self._toggle_fullscreen, "Ctrl+Meta+F")
        # Radiation
        self.rad_group = QActionGroup(self)
        self.a_rad = {k: A(v, lambda _=False, k=k: self._set_sim("radiation", k), checkable=True,
                           group=self.rad_group) for k, v in RADIATIONS.items()}
        self.unit_group = QActionGroup(self)
        self.a_unit = {u: A(UNITS[u][0], lambda _=False, u=u: self._set_unit(u), checkable=True,
                            group=self.unit_group) for u in UNITS}
        self.prof_group = QActionGroup(self)
        self.a_prof = {k: A(v, lambda _=False, k=k: self._set_sim("profile", k), checkable=True,
                            group=self.prof_group) for k, v in PROFILES.items()}
        self.a_ka2 = A("Kα2 Doublet", lambda v: self._set_sim("use_ka2", v), checkable=True)
        self.a_wavelength = A("Wavelength…", self.wavelength_dialog)
        self.a_broad = A("Instrumental Broadening…", self.broadening_dialog)
        self.a_limit = A("Reflexions Limit…", self.reflexions_dialog)
        # Pattern
        self.a_fwd = A("Bring Forward (Move Up)", lambda: self.move_pattern(+1), "Ctrl+]",
                       "Move the pattern up in the stack and in the list")
        self.a_front = A("Bring to Front (Top)", lambda: self.move_pattern(+999), "Ctrl+Shift+]")
        self.a_back = A("Send Backward (Move Down)", lambda: self.move_pattern(-1), "Ctrl+[",
                        "Move the pattern down in the stack and in the list")
        self.a_toback = A("Send to Back (Bottom)", lambda: self.move_pattern(-999), "Ctrl+Shift+[")
        self.a_style_all = A("Apply Line Style to All Patterns", self.apply_style_to_all,
                             tip="Copy line style, width, markers and opacity of the selected "
                                 "pattern to every pattern (colours kept)")
        self.a_goto = A("Go to Peak…", self.go_to_peak, "Ctrl+G")
        self.a_find = A("Find Peaks…", self.find_peaks, "Ctrl+Alt+F",
                        "Automatic peak search on the selected measured pattern")
        self.a_labels = A("Show Labels", lambda v: self._set_pattern("show_labels", v), "Ctrl+T",
                          checkable=True)
        self.a_content = {k: A(v, lambda val, k=k: self._set_label_content(k, val), checkable=True)
                          for k, v in LABEL_CONTENTS.items()}
        self.thr_group = QActionGroup(self)
        self.a_thr = {t: A(f"{t:g} %", lambda _=False, t=t: self._set_view("label_threshold", float(t)),
                           checkable=True, group=self.thr_group) for t in (1, 2, 5, 10, 20, 50)}
        self.lsz_group = QActionGroup(self)
        self.a_lsz = {z: A(f"{z} pt", lambda _=False, z=z: self._set_view("label_font_size", z),
                           checkable=True, group=self.lsz_group) for z in (7, 9, 11, 13, 16, 20, 24)}
        self.lpos_group = QActionGroup(self)
        self.a_lpos = {k: A(k, lambda _=False, k=k: self._set_view("legend_position", k),
                            checkable=True, group=self.lpos_group)
                       for k in ("Top right", "Top left", "Bottom right", "Bottom left")}
        self.ls_group = QActionGroup(self)
        self.a_ls = {k: A(k, lambda _=False, k=k: self._set_style("line_style", k), checkable=True,
                          group=self.ls_group) for k in LINE_STYLES}
        self.lw_group = QActionGroup(self)
        self.a_lw = {w: A(f"{w:g} pt", lambda _=False, w=w: self._set_style("line_width", w),
                          checkable=True, group=self.lw_group) for w in (0.5, 1.0, 1.5, 2.0, 3.0, 4.0)}
        self.mk_group = QActionGroup(self)
        self.a_mk = {k: A(k, lambda _=False, k=k: self._set_style("marker", k), checkable=True,
                          group=self.mk_group) for k in MARKERS}
        self.ms_group = QActionGroup(self)
        self.a_ms = {s: A(f"{s:g} px", lambda _=False, s=s: self._set_style("marker_size", float(s)),
                          checkable=True, group=self.ms_group) for s in (3, 5, 7, 9, 12)}
        self.a_colour = A("Colour…", self.pick_colour)
        self.a_scale_x = A("Scale X Values…", self.scale_x_dialog)
        self.a_set_wl = A("Set Wavelength…", self.pattern_wavelength_dialog,
                          tip="Wavelength of the selected measured pattern (for .xy files)")
        self.a_rename = A("Rename…", self.rename_pattern)
        self.a_remove = A("Remove", self.remove_selected, "Ctrl+Backspace")
        self.a_visualize = A("Visualize Crystal Structure", self.visualize_structure)
        self.a_simulate = A("Simulate Powder Pattern", self.simulate_selected_structure,
                            tip="Add the simulated pattern of the selected structure again")
        # Help
        self.a_help = A("Quick Guide", self.show_help, QKeySequence.StandardKey.HelpContents)
        self.a_update = A("Check for Updates…", lambda: checker().check(manual=True),
                          tip="Check whether a newer version of XRD Viewer is available")
        self.a_auto_update = A("Check Automatically at Startup",
                               lambda on: checker().set_automatic(on), checkable=True)
        self.a_about = A("About", self.show_about)
        self.a_about.setMenuRole(QAction.MenuRole.AboutRole)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("File")
        m.addAction(self.a_new)
        m.addSeparator()
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu("Open Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        sub = m.addMenu("Add New Pattern")
        sub.addActions([self.a_add_exp, self.a_add_cif])
        m.addSeparator()
        m.addAction(self.a_close)
        m.addSeparator()
        m.addActions([self.a_open_session, self.a_save, self.a_save_as])
        m.addSeparator()
        m.addAction(self.a_export_gfx)
        sub = m.addMenu("Export Diffraction")
        sub.addActions([self.a_xy_current, self.a_xy_all, self.a_csv_all])
        sub.addSeparator()
        sub.addActions([self.a_refl, self.a_peaks_csv])
        sub = m.addMenu("Export Crystal")
        sub.addActions([self.a_xyz, self.a_cif_copy, self.a_struct_img])
        m.addSeparator()
        m.addActions([self.a_page, self.a_print])
        m.addSeparator()
        m.addAction(self.a_quit)

        m = mb.addMenu("Edit")
        m.addActions([self.a_copy_img, self.a_copy_data, self.a_copy_params])

        m = self.view_menu = mb.addMenu("View")
        m.addAction(self.a_film)
        sub = m.addMenu("Grid")
        sub.addActions(list(self.a_grid.values()))
        m.addSeparator()
        m.addAction(self.a_log)
        m.addSeparator()
        m.addActions([self.a_stacked, self.a_collapsed, self.a_norm])
        m.addSeparator()
        m.addActions([self.a_range, self.a_autoscale, self.a_zoom_in, self.a_zoom_out])
        m.addSeparator()
        sub = m.addMenu("Layout")
        for dock, name in ((self.dock_patterns, "Patterns Panel"),
                           (self.dock_inspector, "Inspector"), (self.dock_peaks, "Peak List")):
            a = dock.toggleViewAction()
            a.setText(name)
            sub.addAction(a)
        sub = m.addMenu("Overlays")
        sub.addActions([self.a_markers, self.a_legend])
        sub = m.addMenu("Annotation")
        sub.addActions([self.a_title])
        pos = sub.addMenu("Legend Position")
        pos.addActions(list(self.a_lpos.values()))
        m.addSeparator()
        m.addAction(self.a_fullscreen)
        m.aboutToShow.connect(self._sync_menus)

        m = self.rad_menu = mb.addMenu("Radiation")
        m.addActions(list(self.a_rad.values()))
        m.addSeparator()
        m.addActions(list(self.a_unit.values()))
        m.addSeparator()
        sub = m.addMenu("Peak Function")
        sub.addActions(list(self.a_prof.values()))
        m.addAction(self.a_ka2)
        m.addSeparator()
        m.addActions([self.a_wavelength, self.a_broad, self.a_limit])
        m.aboutToShow.connect(self._sync_menus)

        m = self.pattern_menu = mb.addMenu("Pattern")
        m.addActions([self.a_fwd, self.a_front, self.a_back, self.a_toback])
        m.addSeparator()
        m.addActions([self.a_goto, self.a_find])
        m.addSeparator()
        m.addAction(self.a_labels)
        sub = m.addMenu("Label Content")
        sub.addActions(list(self.a_content.values()))
        sub = m.addMenu("Label Threshold")
        sub.addActions(list(self.a_thr.values()))
        sub = m.addMenu("Label Size")
        sub.addActions(list(self.a_lsz.values()))
        m.addSeparator()
        for title, acts in (("Line Style", self.a_ls), ("Line Width", self.a_lw),
                            ("Marker Style", self.a_mk), ("Marker Size", self.a_ms)):
            sub = m.addMenu(title)
            sub.addActions(list(acts.values()))
        m.addAction(self.a_colour)
        m.addAction(self.a_style_all)
        m.addSeparator()
        m.addActions([self.a_scale_x, self.a_set_wl, self.a_rename, self.a_remove])
        m.addSeparator()
        m.addAction(self.a_visualize)
        m.aboutToShow.connect(self._sync_menus)

        m = mb.addMenu("Help")
        m.aboutToShow.connect(lambda: self.a_auto_update.setChecked(checker().automatic))
        m.addAction(self.a_help)
        m.addSeparator()
        m.addActions([self.a_update, self.a_auto_update])
        m.addSeparator()
        m.addAction(self.a_about)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Tools")
        tb.setObjectName("MainToolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(22, 22))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.addToolBar(tb)

        def tool(action: QAction, emoji: str, text: str) -> QAction:
            action.setIcon(emoji_icon(emoji))
            action.setIconText(text)
            tb.addAction(action)
            return action

        a = self.dock_patterns.toggleViewAction()
        tool(a, "🗂", "Patterns")
        add_btn = QToolButton()
        add_btn.setText("Add")
        add_btn.setIcon(emoji_icon("➕"))
        add_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        add_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu = QMenu(add_btn)
        menu.addActions([self.a_open, self.a_add_exp, self.a_add_cif])
        add_btn.setMenu(menu)
        add_btn.clicked.connect(lambda: self.open_assistant())
        tb.addWidget(add_btn)
        tb.addSeparator()
        self.tool_group = QActionGroup(self)
        self.a_cursor = self._act("Cursor", lambda: self._set_tool("cursor"), checkable=True,
                                  group=self.tool_group, tip="Click a curve to read its value")
        self.a_ruler = self._act("Ruler", lambda: self._set_tool("ruler"), checkable=True,
                                 group=self.tool_group, tip="Measure a distance on the X axis")
        self.a_cursor.setChecked(True)
        tool(self.a_cursor, "🎯", "Cursor")
        tool(self.a_ruler, "📏", "Ruler")
        tool(self.a_labels, "🏷", "Labels")
        tb.addSeparator()
        tool(self.a_zoom_out, "➖", "Zoom −")
        tool(self.a_zoom_in, "➕", "Zoom +")
        tool(self.a_autoscale, "⤢", "Autoscale")
        tb.addSeparator()
        self.a_stack_toggle = self._act("Stack", lambda v: self._set_view("stacked", v),
                                        checkable=True, tip="Stack the patterns vertically")
        tool(self.a_stack_toggle, "🥞", "Stack")
        tool(self.a_film, "🎞", "Film")
        tool(self.a_log, "📐", "Log")
        tb.addSeparator()
        tool(self.a_find, "🔍", "Peaks")
        tool(self.a_export_gfx, "💾", "Export")
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        tool(self.a_update, "🔄", "Updates")
        tool(self.dock_inspector.toggleViewAction(), "🧰", "Inspector")

    def _build_statusbar(self) -> None:
        sb = self.statusBar()
        self.lbl_file = QLabel("No file loaded")
        self.lbl_type = QLabel("")
        self.lbl_instr = QLabel("")
        self.lbl_cursor = QLabel("")
        for w in (self.lbl_file, self.lbl_type, self.lbl_instr):
            w.setObjectName("StatusField")
            sb.addPermanentWidget(w)
        sb.addPermanentWidget(self.lbl_cursor)
        sb.showMessage("Ready. Click “Add” or drop a file onto the window.")

    # =====================================================================
    #  Helpers on the current state
    # =====================================================================
    def _current_kind(self) -> str:
        return KIND_XRD

    def _plot(self) -> PatternPlot:
        return self.plots[self._current_kind()]

    def _pattern(self) -> Optional[Pattern]:
        return self.patterns.get(self.current_pid) if self.current_pid else None

    def _need_pattern(self, experimental: bool = False, simulated: bool = False) -> Optional[Pattern]:
        p = self._pattern()
        if p is None:
            self._info("No pattern selected", "Click a pattern in the Patterns list first.")
            return None
        if experimental and p.simulated:
            self._info("Measured pattern needed",
                       "This works on a measured pattern. Select one in the Patterns list.")
            return None
        if simulated and not p.simulated:
            self._info("Simulated pattern needed",
                       "Select a simulated pattern (from a CIF) in the Patterns list.")
            return None
        return p

    def _info(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def _ordered(self, kind: str) -> list[Pattern]:
        return [self.patterns[pid] for pid in self.order[kind]]

    def _wl2(self, p: Pattern) -> Optional[float]:
        """Kα2 wavelength of a measured pattern (XRDML only)."""
        return self.datasets[p.dataset_key].extra.get("wavelength2")

    def _simulated(self, visible_only: bool = True) -> list[Pattern]:
        return [p for p in self._ordered(KIND_XRD) if p.simulated and (p.visible or not visible_only)]

    # =====================================================================
    #  Opening data
    # =====================================================================
    def open_assistant(self, initial_analysis: Optional[Analysis] = None,
                       start_kind: Optional[str] = None, start_dir: Optional[str] = None) -> None:
        existing = {p.kind for p in self.patterns.values()}
        dlg = OpenAssistant(self, existing_kinds=existing, initial_analysis=initial_analysis,
                            start_kind=start_kind, start_dir=start_dir)
        if dlg.exec() and dlg.selected_candidate is not None:
            self.load(dlg.selected_candidate, overlay=dlg.overlay)

    def load(self, cand: Candidate, overlay: bool = True, select: bool = True) -> Optional[str]:
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.statusBar().showMessage(f"Loading {cand.display_name}…")
        QGuiApplication.processEvents()
        try:
            ds = load_candidate(cand)
        except UserFacingError as exc:
            QGuiApplication.restoreOverrideCursor()
            self.show_error(exc)
            return None
        except Exception as exc:
            QGuiApplication.restoreOverrideCursor()
            self.show_error(UserFacingError(
                "Error while reading", f"“{cand.display_name}” could not be read: {exc}",
                "Check that the file is not still being copied or damaged."))
            return None
        QGuiApplication.restoreOverrideCursor()
        self._add_recent(cand.path)
        return self.add_dataset(ds, cand, overlay, select)

    def add_dataset(self, ds: Dataset, cand: Candidate, overlay: bool = True,
                    select: bool = True) -> Optional[str]:
        target = KIND_XRD if ds.kind == KIND_CIF else ds.kind
        if not overlay:
            for key in [k for k, d in self.datasets.items() if d.kind == ds.kind or
                        (ds.kind == KIND_CIF and d.kind == KIND_XRD)]:
                self._remove_dataset(key)
        key = f"ds{next(self._ids)}"
        self.datasets[key] = ds
        self.sources[key] = cand
        first_pid = None
        if ds.kind == KIND_CIF:
            first_pid = self._add_simulated(key)
            self.current_cif = key
            self.structure.show_dataset(ds)
        else:
            for i, c in enumerate(ds.curves):
                pid = self._new_pattern(
                    curve=i,
                    kind=ds.kind, name=c.label, x=np.asarray(c.x, float),
                    y=np.asarray(c.y, float), dataset_key=key,
                    wavelength=ds.extra.get("wavelength"), y_unit_label=ds.y_label)
                first_pid = first_pid or pid
            if ds.kind == KIND_XRD and self._sync_sim_with_experiment():
                self._resimulate(redraw=False)
        msg = f"✅ {ds.kind_label} loaded: {ds.title}"
        if ds.kind == KIND_CIF:
            msg += " — simulated pattern added to the Diffraction tab"
        if ds.warnings:
            msg += f"  —  ⚠️ {ds.warnings[0]}"
        self.statusBar().showMessage(msg, 15000)
        self._refresh_all(autoscale_kind=target)
        if select and first_pid:
            self._select_pattern(first_pid)
            self.tabs.setCurrentIndex(TAB_XRD)
        return key

    def _next_color(self, kind: str) -> tuple[str, str]:
        used = {SERIES_COLORS.index(p.style.default_color) + 8 * (p.style.line_style == "Dashed")
                for p in self._ordered(kind) if p.style.default_color in SERIES_COLORS}
        idx = next(i for i in itertools.count() if i not in used)
        return SERIES_COLORS[idx % 8], "Solid" if idx < 8 else "Dashed"

    def _new_pattern(self, **kw) -> str:
        pid = f"p{next(self._ids)}"
        color, ls = self._next_color(kw["kind"])
        p = Pattern(pid=pid, style=PatternStyle(color=color, default_color=color, line_style=ls), **kw)
        if p.simulated:
            p.style.line_width = 1.2
        self.patterns[pid] = p
        self.order[p.kind].append(pid)
        return pid

    # ---------------------------------------------------------------- simulation
    def _sync_sim_with_experiment(self) -> bool:
        """Copy λ and 2θ range from measured patterns into the simulation settings."""
        if not self.sim.auto_from_experiment:
            return False
        exps = [p for p in self._ordered(KIND_XRD) if not p.simulated]
        if not exps:
            return False
        ref = next((p for p in exps if p.wavelength and not self.datasets[p.dataset_key]
                    .extra.get("wavelength_assumed")), exps[0])
        ds = self.datasets[ref.dataset_key]
        changed = False
        if ref.wavelength and abs(ref.wavelength - self.sim.wavelength) > 1e-6:
            self.sim.wavelength = ref.wavelength
            changed = True
        if ds.extra.get("wavelength2"):
            self.sim.wavelength2 = ds.extra["wavelength2"]
            # Lab data contain the Kα2 doublet: switch it on once, the first time
            if not self._ka2_auto_done and (ds.extra.get("ka2_ratio") or 0) > 0:
                self.sim.use_ka2 = True
                self._ka2_auto_done = True
                changed = True
        if ds.extra.get("ka2_ratio"):
            self.sim.ka2_ratio = ds.extra["ka2_ratio"]
        lo = max(0.5, min(float(np.nanmin(p.x)) for p in exps))
        hi = min(170.0, max(float(np.nanmax(p.x)) for p in exps))
        if abs(lo - self.sim.two_theta_min) > 1e-3 or abs(hi - self.sim.two_theta_max) > 1e-3:
            self.sim.two_theta_min, self.sim.two_theta_max = round(lo, 3), round(hi, 3)
            changed = True
        return changed

    def _add_simulated(self, cif_key: str) -> Optional[str]:
        ds = self.datasets[cif_key]
        self._sync_sim_with_experiment()
        try:
            x, y, refl = self.simulator.simulate(ds.structure, self.sim)
        except Exception as exc:
            self.show_error(UserFacingError("Simulation failed",
                                            f"The powder pattern of “{ds.title}” could not be "
                                            f"simulated: {exc}"))
            return None
        pid = self._new_pattern(kind=KIND_XRD, name=f"{ds.title} (simulated)", x=x, y=y,
                                dataset_key=cif_key, wavelength=self.sim.wavelength,
                                simulated=True, reflections=refl, show_labels=True,
                                y_unit_label="Intensity (a.u.)")
        self.sim_of_cif[cif_key] = pid
        return pid

    def _resimulate(self, redraw: bool = True) -> None:
        errors = []
        for cif_key, pid in self.sim_of_cif.items():
            p = self.patterns.get(pid)
            if p is None:
                continue
            try:
                p.x, p.y, p.reflections = self.simulator.simulate(self.datasets[cif_key].structure,
                                                                  self.sim)
                p.wavelength = self.sim.wavelength
            except Exception as exc:
                errors.append(f"{p.name}: {exc}")
        if errors:
            self.statusBar().showMessage("⚠️ " + "; ".join(errors), 15000)
        for p in self._ordered(KIND_XRD):
            if not p.simulated and p.peaks:
                match_peaks(p, self._simulated(), self._wl2(p))
        if redraw:
            self._redraw(KIND_XRD)
            self._update_side_panels()

    # =====================================================================
    #  Redrawing and panels
    # =====================================================================
    def _refresh_all(self, autoscale_kind: Optional[str] = None) -> None:
        has_any = bool(self.datasets)
        if not self.patterns:                    # no curve left: forget the typed limits
            self.views[KIND_XRD].x_range = self.views[KIND_XRD].y_range = None
        self.stack.setCurrentIndex(1 if has_any else 0)
        self.tabs.setTabVisible(TAB_XRD, bool(self.order[KIND_XRD]) or not has_any)
        self.tabs.setTabVisible(TAB_CIF, any(d.kind == KIND_CIF for d in self.datasets.values()))
        self._redraw(KIND_XRD, autoscale=(autoscale_kind == KIND_XRD))
        self._rebuild_tree()
        self._update_side_panels()
        for a in (self.a_export_gfx, self.a_print, self.a_copy_img, self.a_copy_data,
                  self.a_autoscale, self.a_range):
            a.setEnabled(has_any)

    def _redraw(self, kind: str, autoscale: bool = False, fit_y: bool = False) -> None:
        self.plots[kind].render(self._ordered(kind), self.views[kind], autoscale=autoscale,
                                fit_y=fit_y)
        self._update_tree_icons()

    def _update_side_panels(self) -> None:
        p = self._pattern()
        kind = p.kind if p else self._current_kind()
        ds = self.datasets.get(p.dataset_key) if p else (
            self.datasets.get(self.current_cif) if self.tabs.currentIndex() == TAB_CIF else None)
        note = ""
        if p is not None and p.simulated:
            note = (f"Simulated pattern: {RADIATIONS[self.sim.radiation]}, λ = "
                    f"{fmt_num(self.sim.wavelength, 5)} Å, {len(p.reflections)} reflections. "
                    "Change the simulation in Inspector ▸ Parameters.")
        self.inspector.set_state(p, self.views[kind], self.sim, ds, note)
        self.peak_table.show_pattern(p, self.sim.fwhm)
        if ds is not None:
            self.lbl_file.setText(f"📄 {ds.source_path.name}")
            self.lbl_file.setToolTip(str(ds.source_path))
            self.lbl_type.setText(f"Type: {'Simulated pattern' if p and p.simulated else ds.kind_label}")
            self.lbl_instr.setText(f"Instrument: {ds.instrument or 'unknown'}")
        else:
            self.lbl_file.setText("No file loaded" if not self.datasets else "")
            self.lbl_type.setText("")
            self.lbl_instr.setText("")

    # ---------------------------------------------------------------- tree
    def _rebuild_tree(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        bold = QFont()
        bold.setBold(True)
        cats = {}
        for kind, title in ((KIND_XRD, "Diffraction"), (KIND_CIF, "Structures")):
            it = QTreeWidgetItem([title])
            it.setFont(0, bold)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled)
            cats[kind] = it
        for kind in (KIND_XRD,):
            # Reversed: the top of the list is the top of the stack (front of the plot)
            for p in reversed(self._ordered(kind)):
                it = QTreeWidgetItem([p.name])
                it.setData(0, Qt.ItemDataRole.UserRole, ("pattern", p.pid))
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if p.visible else Qt.CheckState.Unchecked)
                it.setIcon(0, swatch(p.style.color, p.style.line_style == "Dashed"))
                ds = self.datasets[p.dataset_key]
                it.setToolTip(0, f"{ds.source_path}\n{ds.instrument}")
                cats[kind].addChild(it)
        for key, ds in self.datasets.items():
            if ds.kind == KIND_CIF:
                st = ds.structure
                it = QTreeWidgetItem([f"{ds.title}  ({st.space_group})"])
                it.setData(0, Qt.ItemDataRole.UserRole, ("structure", key))
                it.setIcon(0, emoji_icon("💎", 32))
                it.setToolTip(0, str(ds.source_path))
                cats[KIND_CIF].addChild(it)
        selected = None
        for kind, it in cats.items():
            if it.childCount():
                self.tree.addTopLevelItem(it)
                it.setExpanded(True)
                for i in range(it.childCount()):
                    data = it.child(i).data(0, Qt.ItemDataRole.UserRole)
                    if data == ("pattern", self.current_pid) or (
                            self.current_pid is None and data == ("structure", self.current_cif)):
                        selected = it.child(i)
        if selected is not None:
            self.tree.setCurrentItem(selected)
        self.tree.blockSignals(False)

    def _update_tree_icons(self) -> None:
        # Signals blocked: changing an item would otherwise fire itemChanged → redraw → loop
        self.tree.blockSignals(True)
        for it in self._tree_items():
            kind, ident = it.data(0, Qt.ItemDataRole.UserRole)
            if kind == "pattern" and ident in self.patterns:
                p = self.patterns[ident]
                it.setIcon(0, swatch(p.style.color, p.style.line_style == "Dashed"))
                if it.text(0) != p.name:
                    it.setText(0, p.name)
        self.tree.blockSignals(False)

    def _tree_items(self):
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                yield top.child(j)

    def _tree_selected(self, current, _prev) -> None:
        if current is None:
            return
        data = current.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, ident = data
        if kind == "pattern":
            self.current_pid = ident
            p = self.patterns[ident]
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(TAB_XRD)
            self.tabs.blockSignals(False)
            if p.simulated:
                self.current_cif = p.dataset_key
        else:
            self.current_pid = None
            self.current_cif = ident
            self.structure.show_dataset(self.datasets[ident])
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(TAB_CIF)
            self.tabs.blockSignals(False)
        self._update_side_panels()

    def _select_pattern(self, pid: str) -> None:
        for it in self._tree_items():
            if it.data(0, Qt.ItemDataRole.UserRole) == ("pattern", pid):
                self.tree.setCurrentItem(it)
                return

    def _tree_checked(self, item, _col) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data or data[0] != "pattern":
            return
        p = self.patterns[data[1]]
        p.visible = item.checkState(0) == Qt.CheckState.Checked
        self._redraw(p.kind)

    def _tab_changed(self, index: int) -> None:
        kind = KIND_XRD
        p = self._pattern()
        if index == TAB_CIF:
            if self.current_cif:
                self.current_pid = None
                self.structure.show_dataset(self.datasets[self.current_cif])
                self._rebuild_tree()
        elif p is None or p.kind != kind:
            pids = self.order[kind]
            self.current_pid = pids[0] if pids else None
            self._rebuild_tree()
        self._update_side_panels()

    def _tree_menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        if it is None or not it.data(0, Qt.ItemDataRole.UserRole):
            return
        if it.isSelected():
            self.tree.setCurrentItem(it, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
        else:
            self.tree.setCurrentItem(it)
        kind, _ = it.data(0, Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        if kind == "pattern":
            m.addActions([self.a_fwd, self.a_back])
            m.addSeparator()
            for title, acts in (("Line Style", self.a_ls), ("Line Width", self.a_lw)):
                sub = m.addMenu(title)
                sub.addActions(list(acts.values()))
            m.addAction(self.a_style_all)
            m.addSeparator()
            m.addActions([self.a_rename, self.a_colour, self.a_labels, self.a_find, self.a_scale_x])
            m.addSeparator()
            sub = m.addMenu("Export")
            sub.addActions([self.a_xy_current, self.a_refl])
            m.addAction(self.a_visualize)
        else:
            self.a_simulate.setEnabled(self.current_cif not in self.sim_of_cif)
            m.addActions([self.a_simulate, self.a_xyz, self.a_cif_copy])
        m.addSeparator()
        m.addAction(self.a_remove)
        self._sync_menus()
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # =====================================================================
    #  Edits from the inspector / menus
    # =====================================================================
    def _pattern_edited(self) -> None:
        p = self._pattern()
        if p is None:
            return
        self._redraw(p.kind)
        self.peak_table.show_pattern(p, self.sim.fwhm)

    def _exp_wavelength_changed(self) -> None:
        p = self._pattern()
        if p is not None:
            ds = self.datasets[p.dataset_key]
            ds.extra["wavelength_assumed"] = False
            if self._sync_sim_with_experiment():
                self._resimulate(redraw=False)
            match_peaks(p, self._simulated(), self._wl2(p))
            self._redraw(KIND_XRD)
            self._update_side_panels()

    def _set_view(self, attr: str, value) -> None:
        kind = self._current_kind()
        setattr(self.views[kind], attr, value)
        new_heights = attr in ("stacked", "normalized", "log_y")
        if new_heights and attr != "log_y":
            self.views[kind].y_range = None      # typed for the previous intensity scale
        self._redraw(kind, fit_y=new_heights)    # the X limits never move here
        self._update_side_panels()

    def _set_unit(self, unit: str) -> None:
        v = self.views[KIND_XRD]
        if unit != v.unit:
            v.x_range = None                     # its values were in the previous unit
        v.unit = unit
        self.tabs.setCurrentIndex(TAB_XRD)
        self._redraw(KIND_XRD, autoscale=True)
        self.statusBar().showMessage(f"X axis: {UNITS[unit][1]}. Each pattern is converted with "
                                     "its own wavelength.", 8000)

    def _set_sim(self, attr: str, value) -> None:
        setattr(self.sim, attr, value)
        self._resimulate()

    def _selected_patterns(self) -> list[Pattern]:
        """Patterns selected in the list (several with ⌘/⇧-click), else the current one."""
        pats = []
        for it in self.tree.selectedItems():
            data = it.data(0, Qt.ItemDataRole.UserRole)
            if data and data[0] == "pattern" and data[1] in self.patterns:
                pats.append(self.patterns[data[1]])
        p = self._pattern()
        if p is not None and p not in pats:
            pats.append(p)
        return pats

    def _style_edited(self, attr: str, value) -> None:
        """A style setting changed in the Inspector: apply it to every selected pattern."""
        pats = self._selected_patterns()
        for p in pats:
            setattr(p.style, attr, value)
        self._redraw(KIND_XRD)
        if len(pats) > 1:
            self.statusBar().showMessage(f"Style applied to {len(pats)} selected patterns.", 6000)

    def apply_style_to_all(self) -> None:
        """Copy the line and marker style of the selected pattern to every pattern
        (colours are kept, so curves stay distinguishable)."""
        src = self._pattern()
        if src is None:
            return
        for p in self.patterns.values():
            if p is not src:
                for attr in ("line_style", "line_width", "marker", "marker_size", "opacity"):
                    setattr(p.style, attr, getattr(src.style, attr))
        self._redraw(KIND_XRD)
        self.statusBar().showMessage(f"Line and marker style of “{src.name}” applied to all "
                                     "patterns (colours kept).", 8000)

    def _set_style(self, attr: str, value) -> None:
        p = self._need_pattern()
        if p:
            for q in self._selected_patterns():
                setattr(q.style, attr, value)
            self._pattern_edited()
            self._update_side_panels()

    def _set_pattern(self, attr: str, value) -> None:
        p = self._need_pattern()
        if p:
            setattr(p, attr, value)
            if attr == "show_labels" and value and not p.simulated and not p.peaks:
                self.statusBar().showMessage("No peaks on this pattern yet: use Pattern ▸ Find "
                                             "Peaks… to get labels.", 10000)
            self._pattern_edited()
            self._update_side_panels()

    def _set_label_content(self, key: str, value: bool) -> None:
        self.views[self._current_kind()].label_content[key] = value
        self._redraw(self._current_kind())
        self._update_side_panels()

    def _set_tool(self, tool: str) -> None:
        for plot in self.plots.values():
            plot.cursor_mode = tool == "cursor"
            plot.set_ruler(tool == "ruler")

    def _sync_menus(self) -> None:
        """Tick the menu items to match the current state."""
        v = self.views[self._current_kind()]
        self.a_film.setChecked(v.film)
        self.a_grid[v.grid].setChecked(True)
        self.a_log.setChecked(v.log_y)
        self.a_stacked.setChecked(v.stacked)
        self.a_collapsed.setChecked(not v.stacked)
        self.a_stack_toggle.setChecked(v.stacked)
        self.a_norm.setChecked(v.normalized)
        self.a_markers.setChecked(v.reflection_markers)
        self.a_legend.setChecked(v.legend)
        self.a_rad[self.sim.radiation].setChecked(True)
        self.a_unit[self.views[KIND_XRD].unit].setChecked(True)
        self.a_prof[self.sim.profile].setChecked(True)
        self.a_ka2.setChecked(self.sim.use_ka2)
        for k, a in self.a_content.items():
            a.setChecked(bool(v.label_content.get(k)))
        for t, a in self.a_thr.items():
            a.setChecked(abs(v.label_threshold - t) < 1e-6)
        for z, a in self.a_lsz.items():
            a.setChecked(v.label_font_size == z)
        for k, a in self.a_lpos.items():
            a.setChecked(v.legend_position == k)
        p = self._pattern()
        for a in (list(self.a_ls.values()) + list(self.a_lw.values()) + list(self.a_mk.values())
                  + list(self.a_ms.values()) + [self.a_labels, self.a_colour, self.a_scale_x,
                                                 self.a_rename, self.a_fwd, self.a_front,
                                                 self.a_back, self.a_toback, self.a_style_all]):
            a.setEnabled(p is not None)
        self.a_find.setEnabled(p is not None and not p.simulated)
        self.a_set_wl.setEnabled(p is not None and not p.simulated and p.kind == KIND_XRD)
        self.a_visualize.setEnabled(p is not None and p.simulated or self.current_cif is not None)
        self.a_refl.setEnabled(p is not None and p.simulated)
        if p is not None:
            self.a_labels.setChecked(p.show_labels)
            self.a_ls[p.style.line_style].setChecked(True)
            for w, a in self.a_lw.items():
                a.setChecked(abs(p.style.line_width - w) < 1e-6)
            self.a_mk[p.style.marker].setChecked(True)
            for s, a in self.a_ms.items():
                a.setChecked(abs(p.style.marker_size - s) < 1e-6)

    # =====================================================================
    #  Pattern menu commands
    # =====================================================================
    def move_pattern(self, delta: int) -> None:
        p = self._need_pattern()
        if not p:
            return
        lst = self.order[p.kind]
        i = lst.index(p.pid)
        j = max(0, min(len(lst) - 1, i + delta))
        lst.insert(j, lst.pop(i))
        self._redraw(p.kind)
        self._rebuild_tree()

    def pick_colour(self) -> None:
        p = self._need_pattern()
        if p:
            c = QColorDialog.getColor(QColor(p.style.color), self, f"Colour of “{p.name}”")
            if c.isValid():
                self._set_style("color", c.name())

    def rename_pattern(self) -> None:
        p = self._need_pattern()
        if p:
            name, ok = QInputDialog.getText(self, "Rename", "New name of the pattern:", text=p.name)
            if ok and name.strip():
                p.name = name.strip()
                self._redraw(p.kind)
                self._rebuild_tree()

    def scale_x_dialog(self) -> None:
        p = self._need_pattern()
        if not p:
            return
        dlg = dialogs.ScaleXDialog(p.x_offset, "° 2θ", self)
        if dlg.exec():
            p.x_offset = dlg.offset.value()
            self._pattern_edited()
            self._update_side_panels()

    def pattern_wavelength_dialog(self) -> None:
        p = self._need_pattern(experimental=True)
        if not p or p.kind != KIND_XRD:
            return
        dlg = dialogs.WavelengthDialog(p.wavelength or 1.5406, for_pattern=True, parent=self)
        if dlg.exec():
            p.wavelength = dlg.wl1.value()
            self._exp_wavelength_changed()

    def find_peaks(self) -> None:
        p = self._need_pattern(experimental=True)
        if not p:
            return
        dlg = dialogs.FindPeaksDialog(p.kind, self)
        if not dlg.exec():
            return
        y = p.smoothed() - (p.background() if p.subtract_background else 0)
        peaks = find_peaks(p.x, y, dlg.threshold.value(), dlg.sep.value(), dlg.smooth.value())
        for pk in peaks:
            pk.d = d_spacing(pk.x, p.wavelength) if p.kind == KIND_XRD else None
        p.peaks = peaks
        if p.kind == KIND_XRD:
            match_peaks(p, self._simulated(), self._wl2(p))
        p.show_labels = True
        v = self.views[p.kind]
        if p.kind == KIND_XRD and not any(v.label_content.get(k) for k in ("x", "d")):
            v.label_content["x"] = True
        self._redraw(p.kind)
        self._update_side_panels()
        self.dock_peaks.show()
        matched = sum(1 for pk in peaks if pk.hkl)
        msg = f"🔍 {len(peaks)} peaks found on “{p.name}”"
        if matched:
            msg += f", {matched} match a simulated reflection"
        self.statusBar().showMessage(msg + ". See the Peak List.", 15000)

    def go_to_peak(self) -> None:
        kind = self._current_kind()
        unit = self.views[KIND_XRD].unit
        dlg = dialogs.GoToPeakDialog(UNITS[unit][1], self)
        if not dlg.exec():
            return
        x, hkl = dlg.parsed()
        plot = self.plots[kind]
        if hkl is not None:
            for sp in self._simulated():
                for r in sp.reflections:
                    if (r.h, r.k, r.l) == hkl or sorted(map(abs, (r.h, r.k, r.l))) == sorted(map(abs, hkl)):
                        xd = float(convert_x(np.array([r.two_theta + sp.x_offset]), sp.wavelength, unit)[0])
                        plot.center_on(xd, self._half_width(unit, dlg.width.value()))
                        self.statusBar().showMessage(f"({r.hkl}) of {sp.name}: 2θ = "
                                                     f"{fmt_num(r.two_theta, 3)}°, d = {fmt_num(r.d, 4)} Å", 10000)
                        return
            self._info("Reflection not found", "No visible simulated pattern has this reflection "
                       "(it may be absent by symmetry or outside the range).")
        elif x is not None:
            plot.center_on(x, self._half_width(unit, dlg.width.value()))
        else:
            self._info("Not understood", "Type a number (e.g. 28.44) or three Miller indices "
                       "(e.g. 1 1 1).")

    @staticmethod
    def _half_width(unit: str, deg: float) -> float:
        return deg if unit == "2theta" else deg * 0.05

    def _go_to_base_x(self, xb: float) -> None:
        p = self._pattern()
        if p is None:
            return
        plot = self.plots[p.kind]
        if p.kind == KIND_XRD:
            unit = self.views[KIND_XRD].unit
            xd = float(convert_x(np.array([xb + p.x_offset]), p.wavelength, unit)[0])
            plot.center_on(xd, self._half_width(unit, 1.0))
        else:
            plot.center_on(xb + p.x_offset, 0.2)

    def simulate_selected_structure(self) -> None:
        key = self.current_cif
        if key is None or key in self.sim_of_cif:
            return
        pid = self._add_simulated(key)
        if pid:
            self._refresh_all()
            self._select_pattern(pid)

    def visualize_structure(self) -> None:
        p = self._pattern()
        key = p.dataset_key if p is not None and p.simulated else self.current_cif
        if key is None:
            self._info("No structure", "Select a simulated pattern or a structure first.")
            return
        self.current_cif = key
        for it in self._tree_items():
            if it.data(0, Qt.ItemDataRole.UserRole) == ("structure", key):
                self.tree.setCurrentItem(it)

    # =====================================================================
    #  Radiation / View dialogs
    # =====================================================================
    def wavelength_dialog(self) -> None:
        s = self.sim
        dlg = dialogs.WavelengthDialog(s.wavelength, s.wavelength2, s.ka2_ratio, s.use_ka2,
                                       parent=self)
        if dlg.exec():
            s.wavelength, s.wavelength2 = dlg.wl1.value(), dlg.wl2.value()
            s.ka2_ratio, s.use_ka2 = dlg.ratio.value(), dlg.ka2.isChecked()
            s.auto_from_experiment = False
            self._resimulate()
            self._update_side_panels()

    def broadening_dialog(self) -> None:
        s = self.sim
        dlg = dialogs.BroadeningDialog(s, self)
        if dlg.exec():
            s.profile = dlg.profile.currentData()
            s.eta, s.fwhm = dlg.eta.value(), dlg.fwhm.value()
            s.particle_size_nm, s.strain_percent = dlg.size.value(), dlg.strain.value()
            self._resimulate()
            self._update_side_panels()

    def reflexions_dialog(self) -> None:
        s = self.sim
        dlg = dialogs.ReflexionsLimitDialog(s, self)
        if dlg.exec():
            s.two_theta_min, s.two_theta_max = dlg.tmin.value(), dlg.tmax.value()
            s.step, s.min_rel_intensity = dlg.step.value(), dlg.minrel.value()
            s.auto_from_experiment = dlg.auto.isChecked()
            self._sync_sim_with_experiment()
            self._resimulate()
            self._update_side_panels()

    def plot_range(self) -> None:
        plot, v = self._plot(), self.views[self._current_kind()]
        xr, yr = plot.vb.viewRange()
        if v.log_y:
            yr = [10 ** y for y in yr]
        dlg = dialogs.PlotRangeDialog(xr, yr, v.y_range is None, plot.x_label(), self)
        if dlg.exec():
            v.x_range, v.y_range = dlg.x_range(), dlg.y_range()
            plot.auto_range()

    def autoscale(self) -> None:
        if self.tabs.currentIndex() == TAB_CIF:
            self.structure.redraw()
        else:
            self._plot().auto_range()
            r = self.views[self._current_kind()].x_range
            if r:
                self.statusBar().showMessage(
                    f"Back to the plot range {fmt_num(r[0], 3)} – {fmt_num(r[1], 3)}. To see the "
                    "whole scan: View ▸ Plot Range… ▸ Whole Scan.", 10000)

    def edit_title(self) -> None:
        v = self.views[self._current_kind()]
        text, ok = QInputDialog.getText(self, "Plot title", "Title shown above the plot "
                                        "(empty = no title):", text=v.title)
        if ok:
            v.title, v.show_title = text, bool(text.strip())
            self._redraw(self._current_kind())
            self._update_side_panels()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.a_fullscreen.setText("Enter Full Screen")
        else:
            self.showFullScreen()
            self.a_fullscreen.setText("Exit Full Screen")

    # =====================================================================
    #  Removing
    # =====================================================================
    def remove_selected(self) -> None:
        it = self.tree.currentItem()
        data = it.data(0, Qt.ItemDataRole.UserRole) if it else None
        if not data:
            self._info("Nothing selected", "Click a pattern or a structure in the Patterns list.")
            return
        kind, ident = data
        if kind == "structure":
            self._remove_dataset(ident)
        else:
            p = self.patterns[ident]
            self._remove_pattern(ident)
            if not p.simulated and not any(q.dataset_key == p.dataset_key for q in self.patterns.values()):
                self._remove_dataset(p.dataset_key)
        self.current_pid = None
        if self.order[KIND_XRD]:
            self.current_pid = self.order[KIND_XRD][-1]
        self._refresh_all()

    def _remove_pattern(self, pid: str) -> None:
        p = self.patterns.pop(pid, None)
        if p is None:
            return
        self.order[p.kind].remove(pid)
        for k, v in list(self.sim_of_cif.items()):
            if v == pid:
                del self.sim_of_cif[k]

    def _remove_dataset(self, key: str) -> None:
        for pid in [pid for pid, p in self.patterns.items() if p.dataset_key == key]:
            self._remove_pattern(pid)
        self.sim_of_cif.pop(key, None)
        self.datasets.pop(key, None)
        self.sources.pop(key, None)
        if self.current_cif == key:
            self.current_cif = next((k for k, d in self.datasets.items() if d.kind == KIND_CIF), None)
            if self.current_cif:
                self.structure.show_dataset(self.datasets[self.current_cif])

    def clear_all(self) -> None:
        self.datasets.clear()
        self.sources.clear()
        self.patterns.clear()
        self.order = {KIND_XRD: []}
        self.sim_of_cif.clear()
        self.current_pid = self.current_cif = None
        self._refresh_all()

    # =====================================================================
    #  Exports
    # =====================================================================
    def _save_name(self, title: str, default: str, filt: str, key: str = "export_dir") -> Optional[str]:
        start = Path(str(self.settings.value(key, str(Path.home())))) / default
        path, chosen = QFileDialog.getSaveFileName(self, title, str(start), filt)
        if not path:
            return None
        ext = chosen.split("*.")[-1].rstrip(")").split()[0] if "*." in chosen else ""
        if ext and not path.lower().endswith("." + ext):
            path += "." + ext
        self.settings.setValue(key, str(Path(path).parent))
        return path

    @staticmethod
    def _safe(name: str) -> str:
        return "".join(c if c.isalnum() or c in "-_." else "_" for c in name).strip("_") or "pattern"

    def _xy_of(self, p: Pattern) -> tuple[np.ndarray, np.ndarray, str]:
        xb, y = p.processed()
        unit = self.views[KIND_XRD].unit
        return convert_x(xb, p.wavelength, unit), y, UNITS[unit][1]

    def export_graphics(self) -> None:
        if self.tabs.currentIndex() == TAB_CIF:
            self.export_structure_image()
            return
        kind = self._current_kind()
        if not self.order[kind]:
            self._info("Nothing to export", "Open a measurement first.")
            return
        path = self._save_name("Export Graphics", f"{kind}_plot.png",
                               "PNG image (*.png);;PDF document (*.pdf);;SVG vector (*.svg);;"
                               "TIFF image (*.tif)")
        if path:
            self._guarded(lambda: self.plots[kind].export(path), f"✅ Plot saved: {path}")

    def export_xy(self, kind: str) -> None:
        p = self._pattern()
        if p is None or p.kind != kind:
            p = next((q for q in self._ordered(kind) if q.visible), None)
        if p is None:
            self._info("Nothing to export", "Open a pattern first.")
            return
        path = self._save_name(f"Export “{p.name}” as XY", f"{self._safe(p.name)}.xy",
                               "XY text file (*.xy);;Data file (*.dat);;Text file (*.txt)")
        if path:
            x, y, xl = self._xy_of(p)
            self._guarded(lambda: write_xy(path, x, y), f"✅ Saved {path} (x = {xl})")

    def export_xy_all(self, kind: str) -> None:
        pats = [p for p in self._ordered(kind) if p.visible]
        if not pats:
            self._info("Nothing to export", "No visible pattern.")
            return
        folder = QFileDialog.getExistingDirectory(self, "Folder for the XY files",
                                                  str(self.settings.value("export_dir", str(Path.home()))))
        if not folder:
            return

        def run():
            for p in pats:
                x, y, _ = self._xy_of(p)
                write_xy(Path(folder) / f"{self._safe(p.name)}.xy", x, y)
        self._guarded(run, f"✅ {len(pats)} XY files saved in {folder}")

    def export_csv(self, kind: str) -> None:
        pats = [p for p in self._ordered(kind) if p.visible]
        if not pats:
            self._info("Nothing to export", "No visible pattern.")
            return
        path = self._save_name("Export visible patterns as CSV", f"{kind}_patterns.csv",
                               "CSV file (*.csv)")
        if path:
            series = [(p.name, *self._xy_of(p)[:2]) for p in pats]
            xl = self._xy_of(pats[0])[2]
            self._guarded(lambda: write_csv_columns(path, series, xl, "intensity"), f"✅ Saved {path}")

    def export_reflections(self) -> None:
        p = self._need_pattern(simulated=True)
        if not p:
            return
        path = self._save_name("Export reflection list", f"{self._safe(p.name)}_reflections.csv",
                               "CSV file (*.csv)")
        if path:
            self._guarded(lambda: write_reflections_csv(path, p.reflections, self.sim.wavelength,
                                                        RADIATIONS[self.sim.radiation]),
                          f"✅ Saved {path}")

    def export_peak_list(self) -> None:
        rows = self.peak_table.export_rows()
        if not rows:
            self._info("Empty peak list", "Select a pattern and use Pattern ▸ Find Peaks… first.")
            return
        p = self._pattern()
        path = self._save_name("Export peak list", f"{self._safe(p.name if p else 'peaks')}_peaks.csv",
                               "CSV file (*.csv)")
        if path:
            self._guarded(lambda: write_peaks_csv(path, rows), f"✅ Saved {path}")

    def _cif_dataset(self) -> Optional[Dataset]:
        p = self._pattern()
        key = p.dataset_key if p is not None and p.simulated else self.current_cif
        if key is None:
            self._info("No structure", "Open a CIF file and select it first.")
            return None
        return self.datasets[key]

    def export_xyz(self) -> None:
        ds = self._cif_dataset()
        if ds:
            path = self._save_name("Export cell coordinates", f"{self._safe(ds.title)}.xyz",
                                   "XYZ file (*.xyz)")
            if path:
                self._guarded(lambda: write_xyz(path, ds.structure, ds.title), f"✅ Saved {path}")

    def export_cif_copy(self) -> None:
        ds = self._cif_dataset()
        if ds:
            path = self._save_name("Save a copy of the CIF", ds.source_path.name, "CIF file (*.cif)")
            if path:
                self._guarded(lambda: Path(path).write_bytes(ds.source_path.read_bytes()),
                              f"✅ Saved {path}")

    def export_structure_image(self) -> None:
        ds = self._cif_dataset()
        if ds:
            self.structure.show_dataset(ds)
            path = self._save_name("Export 3D view", f"{self._safe(ds.title)}_cell.png",
                                   "PNG image (*.png);;PDF document (*.pdf);;SVG vector (*.svg)")
            if path:
                self._guarded(lambda: self.structure.export(path), f"✅ Saved {path}")

    def _guarded(self, fn, ok_message: str) -> None:
        try:
            fn()
        except Exception as exc:
            hint = ("Check that you can write in this folder and that the file is not open in "
                    "another application." if isinstance(exc, OSError) else
                    "This is a problem in XRD Viewer, not in your file. See Help ▸ Check for "
                    "Updates…, or report it on the project page.")
            self.show_error(UserFacingError("Export failed",
                                            f"The file could not be written: {exc}", hint))
            return
        self.statusBar().showMessage(ok_message, 12000)

    # ---------------------------------------------------------------- clipboard / print
    def copy_graph(self) -> None:
        if self.tabs.currentIndex() == TAB_CIF:
            QGuiApplication.clipboard().setPixmap(self.structure.canvas.grab())
        else:
            img = self._plot().render_image()
            img.setDevicePixelRatio(1)
            QGuiApplication.clipboard().setImage(img)
        self.statusBar().showMessage("Graph copied to the clipboard.", 6000)

    def copy_data(self) -> None:
        kind = self._current_kind()
        pats = [p for p in self._ordered(kind) if p.visible]
        if not pats:
            return
        cols = [self._xy_of(p) for p in pats]
        n = max(len(c[0]) for c in cols)
        head = "\t".join(f"{p.name} x\t{p.name} y" for p in pats)
        lines = [head]
        for i in range(n):
            cells = []
            for x, y, _ in cols:
                cells += [f"{x[i]:.6g}", f"{y[i]:.6g}"] if i < len(x) else ["", ""]
            lines.append("\t".join(cells))
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.statusBar().showMessage(f"{len(pats)} pattern(s) copied as text.", 6000)

    def _get_printer(self):
        if self.printer is None:
            from PyQt6.QtPrintSupport import QPrinter
            self.printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            from PyQt6.QtGui import QPageLayout
            self.printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        return self.printer

    def page_setup(self) -> None:
        from PyQt6.QtPrintSupport import QPageSetupDialog
        QPageSetupDialog(self._get_printer(), self).exec()

    def print_plot(self) -> None:
        from PyQt6.QtPrintSupport import QPrintDialog
        printer = self._get_printer()
        if QPrintDialog(printer, self).exec() != QPrintDialog.DialogCode.Accepted:
            return
        if self.tabs.currentIndex() == TAB_CIF:
            buf = io.BytesIO()
            self.structure.figure.savefig(buf, format="png", dpi=300, facecolor="white")
            img = QImage.fromData(buf.getvalue())
        else:
            img = self._plot().render_image()
            img.setDevicePixelRatio(1)
        painter = QPainter(printer)
        rect = painter.viewport()
        size = img.size()
        size.scale(rect.size(), Qt.AspectRatioMode.KeepAspectRatio)
        painter.setViewport(rect.x(), rect.y(), size.width(), size.height())
        painter.setWindow(img.rect())
        painter.drawImage(0, 0, img)
        painter.end()

    # =====================================================================
    #  Sessions and recent files
    # =====================================================================
    def save_session(self, ask: bool = False) -> None:
        if not self.datasets:
            self._info("Nothing to save", "Open some data first.")
            return
        path = self.session_path
        if ask or path is None:
            p = self._save_name("Save session", "session.mvsession", SESSION_FILTER, "session_dir")
            if not p:
                return
            path = Path(p)
        entries = []
        for key, cand in self.sources.items():
            # In the order of the file (as when it is opened again), each with its place
            # in the Patterns list
            pats = [dict(p.state(), curve=p.curve, position=self.order[KIND_XRD].index(pid))
                    for pid, p in self.patterns.items() if p.dataset_key == key]
            entries.append({"candidate": cand.to_dict(), "patterns": pats})
        data = {"app": "XRD Viewer", "version": 1,
                "simulation": self.sim.to_dict(),
                "views": {k: v.to_dict() for k, v in self.views.items()}, "datasets": entries}
        self._guarded(lambda: path.write_text(json.dumps(data, indent=1), encoding="utf-8"),
                      f"✅ Session saved: {path}")
        self.session_path = path
        self.setWindowTitle(f"XRD Viewer — {path.stem}")

    def open_session(self, path: Optional[str] = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Open session",
                                                  str(self.settings.value("session_dir", str(Path.home()))),
                                                  SESSION_FILTER + ";;All files (*)")
            if not path:
                return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self.show_error(UserFacingError("Cannot open session", f"{exc}"))
            return
        self.clear_all()
        self.sim = SimulationSettings.from_dict(data.get("simulation", {}))
        for k, v in data.get("views", {}).items():
            if k in self.views:
                self.views[k] = ViewSettings.from_dict(v)
        missing = []
        position: dict[str, int] = {}          # pattern id → place in the Patterns list
        for entry in data.get("datasets", []):
            cand = Candidate.from_dict(entry["candidate"])
            if cand.kind not in (KIND_XRD, KIND_CIF):
                missing.append(f"{cand.path} (NMR data: no longer supported)")
                continue
            if not cand.path.exists():
                missing.append(str(cand.path))
                continue
            key = self.load(cand, overlay=True, select=False)
            if key is None:
                continue
            pids = [pid for pid in self.order[KIND_XRD]
                    if self.patterns[pid].dataset_key == key]
            states = entry.get("patterns", [])
            if all("curve" in st for st in states):
                # Patterns removed before saving stay removed
                saved = {st["curve"]: st for st in states}
                for pid in pids:
                    if self.patterns[pid].curve not in saved:
                        self._remove_pattern(pid)
                pids = [pid for pid in pids if pid in self.patterns]
                states = [saved[self.patterns[pid].curve] for pid in pids]
            for pid, st in zip(pids, states):      # sessions before 1.1.0: file order
                self.patterns[pid].apply_state(st)
                if "position" in st:
                    position[pid] = st["position"]
        # Stable sort: sessions saved before 1.1.0 have no position and keep the file order
        self.order[KIND_XRD].sort(key=lambda pid: position.get(pid, len(self.patterns)))
        self._resimulate(redraw=False)
        self.session_path = Path(path)
        self.setWindowTitle(f"XRD Viewer — {Path(path).stem}")
        self._refresh_all(autoscale_kind=KIND_XRD)
        if missing:
            self._info("Some files were not opened",
                       "These files have moved, been deleted or are no longer supported:\n\n"
                       + "\n".join(missing))

    def _add_recent(self, path: Path) -> None:
        items = [p for p in (self.settings.value("recent", []) or []) if p != str(path)]
        self.settings.setValue("recent", [str(path)] + items[:9])

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        items = self.settings.value("recent", []) or []
        for p in items:
            a = self.recent_menu.addAction(Path(p).name or p)
            a.setToolTip(p)
            a.triggered.connect(lambda _=False, p=p: self.open_path(Path(p)))
        if not items:
            self.recent_menu.addAction("(empty)").setEnabled(False)
        else:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction("Clear Menu", lambda: self.settings.setValue("recent", []))

    # =====================================================================
    #  Windows, drag and drop, messages
    # =====================================================================
    def new_window(self) -> None:
        w = MainWindow()
        w.show()
        WINDOWS.append(w)

    def close_all(self) -> None:
        QGuiApplication.instance().closeAllWindows()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.statusBar().showMessage("Release to open — the type is detected automatically.")

    def dropEvent(self, event) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        for p in paths:
            if p.suffix == ".mvsession":
                self.open_session(str(p))
            else:
                self.open_path(p)

    def open_path(self, path: Path) -> None:
        """Open a path: directly if unambiguous, otherwise through the assistant."""
        if not path.exists():
            self.show_error(UserFacingError("File not found", f"“{path}” no longer exists."))
            return
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            analysis = analyze_path(path)
        finally:
            QGuiApplication.restoreOverrideCursor()
        if analysis.error:
            self.show_error(analysis.error)
            return
        supported = [c for c in analysis.candidates if c.supported]
        if len(supported) != 1 or any(l in ("warn", "error") for l, _ in analysis.messages):
            self.open_assistant(initial_analysis=analysis)
        else:
            self.load(supported[0], overlay=True)

    def show_error(self, exc: UserFacingError) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(exc.title)
        box.setText(f"<b>{html.escape(exc.title)}</b>")
        box.setInformativeText(exc.full_text())
        box.exec()
        self.statusBar().showMessage(f"❌ {exc.title}", 10000)

    def show_help(self) -> None:
        QMessageBox.information(self, "Quick guide", (
            "<h3>Open data</h3><p><b>Add</b> (⌘O) starts the assistant: it asks the measurement "
            "type, analyses what you select and tells you which file is the right one. You can "
            "also drag and drop files or folders onto the window.</p>"
            "<h3>CIF → simulated pattern</h3><p>Opening a CIF shows the 3D cell in the "
            "<b>Structure</b> tab and adds its simulated powder pattern to the <b>Diffraction</b> "
            "tab, with hkl labels and reflection markers. It uses the wavelength and 2θ range of "
            "your measured patterns. Change radiation, peak width, crystallite size… in "
            "<b>Inspector ▸ Parameters</b> or the <b>Radiation</b> menu.</p>"
            "<h3>Graph</h3><ul><li>Wheel: zoom · drag: pan · ⌘0: autoscale</li>"
            "<li>Cursor tool: click a curve to read 2θ, d, Q, intensity (and hkl)</li>"
            "<li>Ruler tool: measure Δ2θ and the d-spacings at both ends</li>"
            "<li>Radiation ▸ 2θ / d / 1/d / 2π/d: change the X axis (each pattern is converted "
            "with its own wavelength — compare Cu and Mo data directly)</li>"
            "<li>Stack (⇧⌘K), Normalised, Log, Film strip</li></ul>"
            "<h3>Peaks</h3><p>Pattern ▸ Find Peaks… lists peak positions, d-spacings, widths and "
            "Scherrer sizes, and tells which simulated reflection each peak matches.</p>"
            "<h3>Export</h3><p>File ▸ Export Graphics (PNG, PDF, SVG, TIFF), Export Diffraction "
            "(XY, CSV, reflection list, peak list), Export Crystal (XYZ). File ▸ Save Session "
            "keeps everything to reopen later.</p>"))

    def show_about(self) -> None:
        QMessageBox.about(self, "About", (
            f"<b>XRD Viewer</b> {__version__}<br>"
            "X-ray diffraction (XRDML, XY) · powder pattern simulation from CIF · "
            "<br><br>"
            "Python · PyQt6 · pyqtgraph · matplotlib · gemmi"))

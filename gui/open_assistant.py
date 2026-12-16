"""
GUIDED OPEN ASSISTANT — the key screen of the application.

Non-expert users do not always know which file to open. The assistant guides
them in three steps:

  Step 1 — Data type: large explicit cards (X-ray diffraction, Crystal
           structure, "I don't know").
  Step 2 — Selection: explains where to find the file, then AUTOMATICALLY
           ANALYSES what was chosen. The application tells which file is the
           right one and why; several candidates are listed with a ⭐
           recommendation.
  Step 3 — Summary: "You are about to open: [type] — [file] — [instrument]"
           before anything is loaded.

The assistant does not load data itself: it returns the chosen ``Candidate``
(``selected_candidate``) and the display mode (``overlay``) to the main window.
"""

from __future__ import annotations

import html as _html
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QButtonGroup, QDialog, QFileDialog, QFrame,
                             QGridLayout, QHBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QPushButton, QRadioButton,
                             QScrollArea, QSizePolicy, QStackedWidget,
                             QVBoxLayout, QWidget)

from parsers import (KIND_CIF, KIND_LABELS, KIND_XRD, Analysis,
                     Candidate, analyze_path)


def _esc(text: str) -> str:
    return _html.escape(text, quote=False)


KIND_AUTO = "auto"
LEVEL_ICONS = {"ok": "✅", "info": "ℹ️", "warn": "⚠️", "error": "❌"}

HELP_TEXTS = {
    KIND_XRD: """
<p><b>Where is the file?</b> PANalytical / Malvern Panalytical diffractometers (X'Pert,
Empyrean, Aeris) save each measurement as <b>one file</b> ending in <code>.xrdml</code>, e.g.
<code>sample_A_10-80deg.xrdml</code>. It holds both the measured curve <b>and</b> the
instrument settings (wavelength, tube, step size...).</p>
<p>A two-column text file (<code>.xy</code>, <code>.xye</code>, <code>.dat</code>) from another
instrument or software also works; its wavelength is then assumed to be Cu Kα1.</p>
""",
    KIND_CIF: """
<p><b>Where is the file?</b> A <code>.cif</code> file describes a crystal structure: cell
dimensions and atomic positions. It comes from a database (COD, ICSD, Materials Project,
CCDC) or from refinement software (FullProf, GSAS-II, Jana, Olex2...).</p>
<p>One file is enough: the application draws the cell in 3D <b>and simulates its powder
diffraction pattern</b>, overlaid on your measured patterns for comparison.</p>
""",
    KIND_AUTO: """
<p>No problem! Choose the file you received: the application will examine it and
tell you what it is.</p>
<ul>
<li><code>.xrdml</code> → X-ray diffraction (PANalytical / Malvern Panalytical)</li>
<li><code>.xy</code>, <code>.xye</code>, <code>.dat</code>, <code>.txt</code>, <code>.csv</code>
→ X-ray diffraction pattern as two columns (2θ, intensity)</li>
<li><code>.cif</code> → crystal structure (+ simulated powder pattern)</li>
</ul>
<p>Tip: you can also <b>drag and drop</b> files onto the main window.</p>
""",
}


class KindCard(QPushButton):
    """Large clickable card of step 1 (icon + title + description)."""

    def __init__(self, icon: str, title: str, subtitle: str, examples: str, parent=None):
        super().__init__(parent)
        self.setObjectName("KindCard")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(250, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        for text, name in ((icon, "CardIcon"), (title, "CardTitle"),
                           (subtitle, "CardSubtitle"), (examples, "CardExamples")):
            lbl = QLabel(text)
            lbl.setObjectName(name)
            lbl.setWordWrap(True)
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lay.addWidget(lbl)
        lay.addStretch(1)


class StepIndicator(QWidget):
    """Breadcrumb "① Measurement type › ② File selection › ③ Check"."""

    STEPS = ("Measurement type", "File selection", "Check")

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.labels = []
        for i, name in enumerate(self.STEPS):
            lbl = QLabel(f"{'①②③'[i]}  {name}")
            lbl.setObjectName("Step")
            self.labels.append(lbl)
            lay.addWidget(lbl)
            if i < len(self.STEPS) - 1:
                sep = QLabel("›")
                sep.setObjectName("StepSep")
                lay.addWidget(sep)
        lay.addStretch(1)

    def set_step(self, index: int) -> None:
        for i, lbl in enumerate(self.labels):
            lbl.setProperty("state", "current" if i == index else ("done" if i < index else "todo"))
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)


def _message_html(level: str, text: str) -> str:
    """One message (✅ / ℹ️ / ⚠️ / ❌) as HTML (Qt rich text: inline styles only)."""
    color = {"error": "#c62828", "warn": "#b26a00"}.get(level)
    style = f"color:{color};" if color else ""
    weight = "font-weight:600;" if level == "ok" else ""
    return (f"<p style='margin:5px 0; {style}{weight}'>{LEVEL_ICONS.get(level, '')}&nbsp; "
            f"{_esc(text)}</p>")


class OpenAssistant(QDialog):
    """Three-step open assistant.

    :param existing_kinds: kinds already displayed (to offer "overlay" or "replace")
    :param initial_analysis: analysis already done (drag and drop); the assistant
                             then opens directly at step 2
    :param start_kind: skip step 1 with this kind (e.g. File ▸ Add New Pattern ▸ CIF)
    """

    def __init__(self, parent=None, existing_kinds: Optional[set] = None,
                 initial_analysis: Optional[Analysis] = None, start_kind: Optional[str] = None,
                 start_dir: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle("Open a measurement — assistant")
        self.setMinimumSize(820, 640)
        self.setModal(True)
        self.existing_kinds = existing_kinds or set()
        self.kind: Optional[str] = None
        self.analysis: Optional[Analysis] = None
        self.selected_candidate: Optional[Candidate] = None
        self.overlay = True
        self.settings = QSettings()
        if start_dir:
            self.settings.setValue("last_dir", start_dir)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(12)
        title = QLabel("Open a measurement")
        title.setObjectName("AssistantTitle")
        root.addWidget(title)
        self.steps = StepIndicator()
        root.addWidget(self.steps)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setObjectName("Separator")
        root.addWidget(line)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_page_type())
        self.stack.addWidget(self._build_page_select())
        self.stack.addWidget(self._build_page_recap())

        nav = QHBoxLayout()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_back = QPushButton("◀  Back")
        self.btn_back.clicked.connect(self._go_back)
        self.btn_next = QPushButton("Next  ▶")
        self.btn_next.setObjectName("PrimaryButton")
        self.btn_next.setDefault(True)
        self.btn_next.clicked.connect(self._go_next)
        nav.addWidget(self.btn_cancel)
        nav.addStretch(1)
        nav.addWidget(self.btn_back)
        nav.addWidget(self.btn_next)
        root.addLayout(nav)

        if initial_analysis is not None:
            first = initial_analysis.best
            self.kind = first.kind if first else KIND_AUTO
            self._prepare_select_page()
            self._show_analysis(initial_analysis)
            self._set_page(1)
        elif start_kind:
            self._choose_kind(start_kind)
        else:
            self._set_page(0)

    # =====================================================================
    #  Step 1 — measurement type
    # =====================================================================
    def _build_page_type(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        q = QLabel("What kind of measurement do you want to open?")
        q.setObjectName("Question")
        lay.addWidget(q)
        hint = QLabel("Click the card matching your measurement. You can go back at any time.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        grid = QGridLayout()
        grid.setSpacing(14)
        self.kind_group = QButtonGroup(self)
        cards = [
            (KIND_XRD, "📈", "X-ray diffraction",
             ".xrdml file from a powder diffractometer (PANalytical, Malvern Panalytical), "
             "or a .xy text file.",
             "Shows the pattern Intensity = f(2θ) and the instrument settings."),
            (KIND_CIF, "💎", "Crystal structure",
             ".cif file from a database or a refinement.",
             "Shows the 3D cell, a, b, c, α, β, γ, the space group — and simulates its "
             "powder pattern next to your measurements."),
            (KIND_AUTO, "🤔", "I don't know",
             "Choose your file: the application recognises its type by itself.",
             "Ideal if you received files without explanation."),
        ]
        for i, (kind, icon, t, sub, ex) in enumerate(cards):
            card = KindCard(icon, t, sub, ex)
            card.clicked.connect(lambda _=False, k=kind: self._choose_kind(k))
            self.kind_group.addButton(card)
            grid.addWidget(card, 0, i)       # three cards side by side
        lay.addLayout(grid, 1)
        return page

    def _choose_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.analysis = None
            self.selected_candidate = None
        self.kind = kind
        self._prepare_select_page()
        self._set_page(1)

    # =====================================================================
    #  Step 2 — selection and analysis
    # =====================================================================
    def _build_page_select(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        self.select_scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 4, 8, 4)
        lay.setSpacing(10)

        self.select_question = QLabel()
        self.select_question.setObjectName("Question")
        lay.addWidget(self.select_question)

        self.btn_help_toggle = QPushButton("❔  Where are my files? (show help)")
        self.btn_help_toggle.setFlat(True)
        self.btn_help_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_help_toggle.setStyleSheet("text-align:left; padding:2px;")
        self.btn_help_toggle.clicked.connect(lambda: (self.help_label.show(),
                                                      self.btn_help_toggle.hide()))
        self.btn_help_toggle.hide()
        lay.addWidget(self.btn_help_toggle)

        self.help_label = QLabel()
        self.help_label.setObjectName("HelpBox")
        self.help_label.setWordWrap(True)
        self.help_label.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.help_label)

        row = QHBoxLayout()
        self.btn_pick_main = QPushButton()
        self.btn_pick_main.setObjectName("PickButton")
        self.btn_pick_main.clicked.connect(lambda: self._pick(primary=True))
        self.btn_pick_alt = QPushButton()
        self.btn_pick_alt.setObjectName("PickButtonAlt")
        self.btn_pick_alt.clicked.connect(lambda: self._pick(primary=False))
        row.addWidget(self.btn_pick_main)
        row.addWidget(self.btn_pick_alt)
        row.addStretch(1)
        lay.addLayout(row)

        self.path_label = QLabel()
        self.path_label.setObjectName("PathLabel")
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.path_label)

        self.result_label = QLabel()
        self.result_label.setObjectName("ResultBox")
        self.result_label.setWordWrap(True)
        self.result_label.setTextFormat(Qt.TextFormat.RichText)
        self.result_label.hide()
        lay.addWidget(self.result_label)

        self.cand_title = QLabel("Files found — select the one to open (⭐ = recommended):")
        self.cand_title.setObjectName("SubQuestion")
        self.cand_title.hide()
        lay.addWidget(self.cand_title)
        self.cand_list = QListWidget()
        self.cand_list.setObjectName("CandidateList")
        self.cand_list.setMinimumHeight(240)
        self.cand_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.cand_list.currentRowChanged.connect(self._candidate_changed)
        self.cand_list.itemDoubleClicked.connect(lambda _: self._go_next())
        self.cand_list.hide()
        lay.addWidget(self.cand_list)
        lay.addStretch(1)
        return page

    def _prepare_select_page(self) -> None:
        k = self.kind
        self.select_question.setText({
            KIND_XRD: "Select your X-ray diffraction file (.xrdml or .xy)",
            KIND_CIF: "Select your structure file (.cif)",
            KIND_AUTO: "Select what you received",
        }[k])
        self.help_label.setText(HELP_TEXTS[k])
        texts = {
            KIND_XRD: ("📄  Choose the diffraction file…", None),
            KIND_CIF: ("📄  Choose the .cif file…", None),
            KIND_AUTO: ("📄  Choose a file…", None),
        }[k]
        self.btn_pick_main.setText(texts[0])
        self.btn_pick_alt.setVisible(texts[1] is not None)
        if texts[1]:
            self.btn_pick_alt.setText(texts[1])
        if self.analysis is None:
            self.help_label.show()
            self.btn_help_toggle.hide()
            self.path_label.setText("Nothing selected yet.")
            self.result_label.hide()
            self.cand_title.hide()
            self.cand_list.hide()

    def _pick(self, primary: bool) -> None:
        """Open the native macOS dialog suited to the case."""
        k, start = self.kind, str(self.settings.value("last_dir", str(Path.home())))
        if k == KIND_XRD:
            path, _ = QFileDialog.getOpenFileName(
                self, "Choose the diffraction file", start,
                "Diffraction patterns (*.xrdml *.xy *.xye *.dat *.txt *.csv);;All files (*)")
        elif k == KIND_CIF:
            path, _ = QFileDialog.getOpenFileName(
                self, "Choose the crystal structure file", start,
                "Crystallographic file (*.cif);;All files (*)")
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "Choose a measurement file", start,
                "Supported files (*.xrdml *.xy *.xye *.cif *.txt *.dat *.csv);;All files (*)")
        if not path:
            return
        p = Path(path)
        self.settings.setValue("last_dir", str(p.parent))
        self._run_analysis(p)

    def _run_analysis(self, path: Path) -> None:
        self.result_label.setText(_message_html("info", "Analysing…"))
        self.result_label.show()
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QGuiApplication.processEvents()
        try:
            analysis = analyze_path(path, expected_kind=None if self.kind == KIND_AUTO else self.kind)
        finally:
            QGuiApplication.restoreOverrideCursor()
        self._show_analysis(analysis)

    def _show_analysis(self, analysis: Analysis) -> None:
        self.analysis = analysis
        self.selected_candidate = None
        path = analysis.selected_path
        self.path_label.setText(f"Selection: <b>{_esc(path.name)}</b><br>"
                                f"<span style='opacity:0.7'>{_esc(str(path))}</span>")
        parts = []
        if analysis.error:
            e = analysis.error
            parts.append(f"<p style='margin:5px 0; color:#c62828'><b>❌ {_esc(e.title)}</b>"
                         f"<br>{_esc(e.message)}</p>")
            if e.hint:
                parts.append(f"<p style='margin:5px 0'>💡 {_esc(e.hint)}</p>")
            parts.append(_message_html("info", "Click the button above again to choose another "
                                               "file."))
        for level, text in analysis.messages:
            parts.append(_message_html(level, text))
        self.result_label.setText("".join(parts))
        self.result_label.setVisible(bool(parts))

        ok = bool(analysis.candidates) and not analysis.error
        self.help_label.setVisible(not ok)
        self.btn_help_toggle.setVisible(ok)

        self.cand_list.clear()
        cands = analysis.candidates if ok else []
        for c in cands:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, c)
            widget = self._candidate_widget(c)
            width = max(self.cand_list.viewport().width(), 640) - 10
            item.setSizeHint(QSize(width, widget.layout().totalHeightForWidth(width) + 6))
            if not c.supported:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.cand_list.addItem(item)
            self.cand_list.setItemWidget(item, widget)
        show_list = len(cands) > 1
        self.cand_title.setVisible(show_list)
        self.cand_list.setVisible(show_list)
        best = analysis.best if ok else None
        if best is not None:
            self.cand_list.setCurrentRow(cands.index(best))
            self.selected_candidate = best
        self._update_buttons()
        target = self.cand_list if show_list else self.result_label
        QTimer.singleShot(50, lambda: self.select_scroll.ensureWidgetVisible(target, 0, 20))

    def _candidate_widget(self, c: Candidate) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)
        star = "⭐ " if c.recommended and c.supported else ("🚫 " if not c.supported else "")
        head = QLabel(f"<b>{star}{_esc(c.display_name)}</b>"
                      f"<span style='opacity:0.75'>&nbsp;&nbsp;{_esc(c.summary)}</span>")
        head.setWordWrap(True)
        desc = QLabel(_esc(c.description))
        desc.setTextFormat(Qt.TextFormat.RichText)
        desc.setWordWrap(True)
        lay.addWidget(head)
        lay.addWidget(desc)
        if c.reason:
            why = QLabel(f"<i>{_esc(c.reason)}</i>")
            why.setWordWrap(True)
            lay.addWidget(why)
        for lbl in w.findChildren(QLabel):
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        w.setMinimumWidth(500)
        return w

    def _candidate_changed(self, row: int) -> None:
        item = self.cand_list.item(row) if row >= 0 else None
        c = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.selected_candidate = c if c is not None and c.supported else None
        self._update_buttons()

    # =====================================================================
    #  Step 3 — summary
    # =====================================================================
    def _build_page_recap(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(12)
        q = QLabel("Check before opening")
        q.setObjectName("Question")
        lay.addWidget(q)
        self.recap_main = QLabel()
        self.recap_main.setObjectName("RecapMain")
        self.recap_main.setWordWrap(True)
        self.recap_main.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.recap_main)
        self.recap_details = QLabel()
        self.recap_details.setObjectName("HelpBox")
        self.recap_details.setWordWrap(True)
        self.recap_details.setTextFormat(Qt.TextFormat.RichText)
        self.recap_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.recap_details)
        self.mode_box = QFrame()
        self.mode_box.setObjectName("ModeBox")
        ml = QVBoxLayout(self.mode_box)
        self.mode_title = QLabel()
        self.mode_title.setWordWrap(True)
        ml.addWidget(self.mode_title)
        self.rb_overlay = QRadioButton("Overlay on the pattern(s) already displayed — to compare")
        self.rb_replace = QRadioButton("Replace the patterns already displayed")
        self.rb_overlay.setChecked(True)
        ml.addWidget(self.rb_overlay)
        ml.addWidget(self.rb_replace)
        lay.addWidget(self.mode_box)
        lay.addStretch(1)
        return page

    def _prepare_recap(self) -> None:
        c = self.selected_candidate
        kind_label = KIND_LABELS.get(c.kind, c.kind)
        instrument = c.instrument or "not stated in the file"
        self.recap_main.setText(f"You are about to open: <b>{_esc(kind_label)}</b> — "
                                f"<b>{_esc(c.display_name)}</b> — {_esc(instrument)}")
        rows = [("Measurement type", kind_label), ("File", c.display_name),
                ("Location", str(c.path)), ("Instrument detected", instrument)]
        if c.summary:
            rows.append(("Summary", c.summary))
        rows.append(("Content", c.description))
        table = "".join(f"<tr><td style='padding:3px 14px 3px 0'><b>{_esc(k)}</b></td>"
                        f"<td style='padding:3px 0'>{_esc(v)}</td></tr>" for k, v in rows)
        warn = ""
        if c.kind == KIND_CIF:
            warn = ("<p>💎 The structure opens in the <b>Structure</b> tab, and its <b>simulated "
                    "powder pattern</b> is added to the <b>Diffraction</b> tab with your measured "
                    "patterns. Adjust the simulation in Inspector ▸ Parameters.</p>")
        self.recap_details.setText(f"<table>{table}</table>{warn}")
        target_kind = KIND_XRD if c.kind == KIND_CIF else c.kind
        if target_kind in self.existing_kinds:
            self.mode_title.setText(f"“{KIND_LABELS[target_kind]}” patterns are already "
                                    "displayed. What do you want to do?")
            self.mode_box.show()
        else:
            self.mode_box.hide()

    # =====================================================================
    #  Navigation
    # =====================================================================
    def _set_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.steps.set_step(index)
        self._update_buttons()

    def _update_buttons(self) -> None:
        page = self.stack.currentIndex()
        self.btn_back.setVisible(page > 0)
        if page == 2:
            self.btn_next.setText("✅  Open and display")
            self.btn_next.setEnabled(True)
            return
        self.btn_next.setText("Next  ▶")
        if page == 0:
            self.btn_next.setEnabled(self.kind is not None)
        else:
            self.btn_next.setEnabled(self.selected_candidate is not None)
            self.btn_next.setToolTip("" if self.selected_candidate else
                                     "Choose a file first.")

    def _go_back(self) -> None:
        if self.stack.currentIndex() > 0:
            self._set_page(self.stack.currentIndex() - 1)

    def _go_next(self) -> None:
        page = self.stack.currentIndex()
        if page == 0 and self.kind:
            self._prepare_select_page()
            self._set_page(1)
        elif page == 1 and self.selected_candidate is not None:
            self._prepare_recap()
            self._set_page(2)
        elif page == 2:
            self.overlay = not (self.mode_box.isVisible() and self.rb_replace.isChecked())
            self.accept()

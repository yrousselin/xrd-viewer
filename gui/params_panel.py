"""
"Info" tab of the Inspector: measurement parameters read from the file
metadata (wavelength, tube, nucleus, solvent, cell...), grouped by topic.
Hover a row marked ⓘ for a plain-language explanation.
"""

from __future__ import annotations

import html
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QGuiApplication
from PyQt6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QPushButton,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from parsers import Dataset


class ParamsPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.dataset: Optional[Dataset] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.title = QLabel("No measurement open")
        self.title.setObjectName("PanelTitle")
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.subtitle = QLabel("Open a measurement to see the instrument settings here.")
        self.subtitle.setObjectName("Hint")
        self.subtitle.setWordWrap(True)
        lay.addWidget(self.subtitle)
        self.warnings = QLabel()
        self.warnings.setObjectName("WarningBox")
        self.warnings.setWordWrap(True)
        self.warnings.hide()
        lay.addWidget(self.warnings)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Parameter", "Value"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(True)
        lay.addWidget(self.tree, 1)
        row = QHBoxLayout()
        tip = QLabel("ⓘ hover a parameter for an explanation")
        tip.setObjectName("Hint")
        row.addWidget(tip)
        row.addStretch(1)
        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setToolTip("Copy all parameters to the clipboard (paste into Excel or a "
                                 "lab notebook).")
        self.btn_copy.clicked.connect(self.copy_to_clipboard)
        self.btn_copy.setEnabled(False)
        row.addWidget(self.btn_copy)
        lay.addLayout(row)

    def show_dataset(self, ds: Optional[Dataset], extra_note: str = "") -> None:
        self.dataset = ds
        self.tree.clear()
        if ds is None:
            self.title.setText("No measurement selected")
            self.subtitle.setText("Select a pattern in the Patterns list.")
            self.warnings.hide()
            self.btn_copy.setEnabled(False)
            return
        self.title.setText(ds.title)
        self.subtitle.setText(f"{ds.kind_label} · {ds.instrument or 'unknown instrument'}")
        warnings = list(ds.warnings) + ([extra_note] if extra_note else [])
        if warnings:
            self.warnings.setText("<br>".join(f"⚠️ {html.escape(w)}" for w in warnings))
            self.warnings.show()
        else:
            self.warnings.hide()
        bold = QFont()
        bold.setBold(True)
        for group in ds.param_groups:
            if not group.params:
                continue
            top = QTreeWidgetItem([group.title, ""])
            top.setFont(0, bold)
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(top)
            top.setFirstColumnSpanned(True)
            for p in group.params:
                item = QTreeWidgetItem([f"{p.name}  ⓘ" if p.help else p.name, p.value])
                tip = f"{p.help}\n\nValue: {p.value}" if p.help else p.value
                item.setToolTip(0, tip)
                item.setToolTip(1, tip)
                top.addChild(item)
            top.setExpanded(True)
        self.btn_copy.setEnabled(True)

    def copy_to_clipboard(self) -> None:
        ds = self.dataset
        if ds is None:
            return
        lines = [f"{ds.title}\t{ds.kind_label}", f"File\t{ds.source_path}"]
        for g in ds.param_groups:
            lines += ["", g.title] + [f"{p.name}\t{p.value}" for p in g.params]
        QGuiApplication.clipboard().setText("\n".join(lines))

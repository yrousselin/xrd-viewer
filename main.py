"""
Entry point of the "XRD Viewer".

    python main.py                         → main window
    python main.py path/to/measurement     → opens a file or folder directly
    python main.py session.mvsession       → reopens a saved session

Formats: X-ray diffraction (.xrdml, .xy), crystal structures (.cif, with a
simulated powder pattern).
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

# pyqtgraph must use PyQt6 (not another Qt binding that may be installed)
os.environ.setdefault("PYQTGRAPH_QT_LIB", "PyQt6")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gui.version import __version__  # noqa: E402

try:
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("❌ PyQt6 is not installed.\n   Install the dependencies:  pip install -r requirements.txt")
    sys.exit(1)


def _fix_qt_plugin_path() -> None:
    """Make Qt use the plugins shipped with PyQt6.

    Common with Anaconda: the environment ALSO contains conda's Qt (used by
    Spyder), and environment variables or a qt.conf make Qt look for the
    "cocoa" plugin in the wrong place → 'Could not find the Qt platform plugin
    "cocoa"'. The PyQt6 plugin folder is therefore set explicitly.
    """
    import PyQt6
    from PyQt6.QtCore import QLibraryInfo

    candidates = [Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)),
                  Path(PyQt6.__file__).parent / "Qt6" / "plugins"]
    for plugins in candidates:
        if (plugins / "platforms").is_dir():
            os.environ.pop("QT_PLUGIN_PATH", None)
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plugins / "platforms")
            return
    print(f"⚠️  Qt plugin folder not found in PyQt6 ({candidates[-1]}). Reinstall PyQt6:\n"
          "   pip install --force-reinstall PyQt6 PyQt6-Qt6", file=sys.stderr)


if sys.platform == "darwin" and "QT_QPA_PLATFORM" not in os.environ:
    _fix_qt_plugin_path()

# ---------------------------------------------------------------------------
# Style sheet: modern and sober, works in macOS light and dark modes
# (backgrounds follow the system palette through "palette(...)").
# ---------------------------------------------------------------------------
STYLESHEET = """
QLabel#AssistantTitle { font-size: 22px; font-weight: 700; }
QLabel#Question       { font-size: 17px; font-weight: 600; margin-top: 4px; }
QLabel#SubQuestion    { font-size: 14px; font-weight: 600; margin-top: 6px; }
QLabel#Hint           { color: #6b6b6b; font-size: 12px; }
QLabel#PanelTitle     { font-size: 14px; font-weight: 600; }
QLabel#WelcomeTitle   { font-size: 28px; font-weight: 700; }
QLabel#WelcomeText    { font-size: 15px; }
QLabel#Step           { font-size: 13px; padding: 4px 10px; border-radius: 11px; }
QLabel#Step[state="current"] { background: palette(highlight); color: palette(highlighted-text);
                               font-weight: 600; }
QLabel#Step[state="todo"]    { color: palette(mid); }
QLabel#StepSep        { color: palette(mid); }
QPushButton#KindCard {
    text-align: left; border: 1.5px solid palette(mid); border-radius: 14px;
    background: palette(base); padding: 0;
}
QPushButton#KindCard:hover   { border: 2px solid palette(highlight); }
QPushButton#KindCard:checked { border: 2.5px solid palette(highlight); }
QLabel#CardIcon      { font-size: 30px; }
QLabel#CardTitle     { font-size: 17px; font-weight: 700; }
QLabel#CardSubtitle  { font-size: 13px; }
QLabel#CardExamples  { font-size: 12px; color: #6b6b6b; }
QLabel#HelpBox, QLabel#ResultBox {
    border: 1px solid palette(midlight); border-radius: 10px; padding: 10px 14px;
    background: palette(base); font-size: 13px;
}
QLabel#RecapMain {
    font-size: 16px; padding: 14px 16px; border-radius: 10px;
    border: 2px solid palette(highlight); background: palette(base);
}
QLabel#WarningBox {
    border: 1px solid #e0a800; border-radius: 8px; padding: 8px; background: #fff7e0;
    color: #5a4300;
}
QFrame#ModeBox { border: 1px solid palette(midlight); border-radius: 10px; padding: 6px; }
QFrame#DropZone { border: 2px dashed palette(mid); border-radius: 18px; background: palette(base); }
QPushButton#PickButton, QPushButton#BigButton, QPushButton#PrimaryButton {
    background: palette(highlight); color: palette(highlighted-text);
    border: none; border-radius: 8px; padding: 9px 18px; font-weight: 600;
}
QPushButton#BigButton { font-size: 16px; padding: 14px 28px; border-radius: 10px; }
QPushButton#PrimaryButton:disabled { background: palette(midlight); color: palette(mid); }
QPushButton#PickButtonAlt { padding: 8px 14px; }
QListWidget#CandidateList::item { border-bottom: 1px solid palette(midlight); }
QListWidget#CandidateList::item:selected { background: palette(highlight);
                                           color: palette(highlighted-text); }
QLabel#StatusField { padding: 0 10px; border-left: 1px solid palette(midlight); }
QToolButton#SectionHead {
    border: none; font-weight: 700; font-size: 12px; color: #555; padding: 4px 0;
}
QTabWidget::pane { border: none; }
"""


def _excepthook(exc_type, exc, tb):
    """Unexpected errors are shown in a readable dialog instead of closing the app."""
    details = "".join(traceback.format_exception(exc_type, exc, tb))
    print(details, file=sys.stderr)
    if QApplication.instance() is None:
        return
    box = QMessageBox()
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle("Unexpected error")
    box.setText("An unexpected error occurred. The application keeps running, but the "
                "current operation was interrupted.")
    box.setInformativeText(f"{exc_type.__name__}: {exc}")
    box.setDetailedText(details)
    box.exec()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("XRD Viewer")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("MaterialsLab")      # used by QSettings (recent files...)
    app.setStyleSheet(STYLESHEET)
    sys.excepthook = _excepthook
    try:
        from gui.main_window import WINDOWS, MainWindow
    except ImportError as exc:
        QMessageBox.critical(None, "Missing dependency",
                             f"A required module is not installed: {exc.name}\n\n"
                             "In Terminal, run:\n  pip install -r requirements.txt")
        return 1
    win = MainWindow()
    WINDOWS.append(win)
    win.show()
    from gui.updates import checker
    QTimer.singleShot(3000, checker().check_at_startup)
    if len(sys.argv) > 1:
        target = Path(sys.argv[1]).expanduser()
        if target.suffix == ".mvsession":
            QTimer.singleShot(200, lambda: win.open_session(str(target)))
        else:
            QTimer.singleShot(200, lambda: win.open_path(target))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

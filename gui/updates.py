"""
Update check: compares this version with the latest release published on GitHub.

  * at startup, at most once a day (can be turned off in the Help menu); it only
    speaks up when a newer version exists;
  * on request (Updates button, Help ▸ Check for Updates…): always answers.

Nothing is installed automatically: the download opens in the web browser. The
request goes through Qt, in the background, and sends no user data.
"""

from __future__ import annotations

import json
import platform
import re
import sys
import time

from PyQt6.QtCore import QObject, QSettings, Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QApplication, QMessageBox

from .version import __version__

REPO = "yrousselin/xrd-viewer"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
CHECK_EVERY = 24 * 3600          # seconds between two automatic checks


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.0' → (1, 2). Trailing zeros are dropped so that 1.2 equals 1.2.0."""
    m = re.match(r"\s*[vV]?(\d+(?:\.\d+)*)", text or "")
    nums = [int(n) for n in m.group(1).split(".")] if m else []
    while nums and nums[-1] == 0:
        nums.pop()
    return tuple(nums)


def pick_asset(assets: list[dict], system: str = sys.platform,
               machine: str = platform.machine()) -> str:
    """Download address for this computer, or '' if the release has no matching file."""
    machine = machine.lower()
    arch = ("arm64", "aarch64") if machine in ("arm64", "aarch64") else ("x64", "x86_64", "intel")
    key = {"darwin": "macos", "win32": "windows"}.get(system)
    if key is None:
        return ""
    for a in assets:
        name, url = str(a.get("name", "")).lower(), str(a.get("browser_download_url", ""))
        if (key in name and any(t in name for t in arch)
                and url.startswith(f"https://github.com/{REPO}/")):
            return url
    return ""


class UpdateChecker(QObject):
    """One per application (shared by all windows)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings()
        self.net = QNetworkAccessManager(self)
        self.reply: QNetworkReply | None = None
        self.manual = False

    # ------------------------------------------------------------ settings
    @property
    def automatic(self) -> bool:
        return self.settings.value("updates/automatic", True, type=bool)

    def set_automatic(self, on: bool) -> None:
        self.settings.setValue("updates/automatic", bool(on))

    # --------------------------------------------------------------- check
    def check_at_startup(self) -> None:
        last = self.settings.value("updates/last_check", 0.0, type=float)
        if self.automatic and not 0 <= time.time() - last < CHECK_EVERY:
            self.check(manual=False)

    def check(self, manual: bool = True) -> None:
        self.manual = self.manual or manual
        if self.reply is not None:        # already running: it will answer the user
            return
        req = QNetworkRequest(QUrl(API_URL))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        req.setRawHeader(b"User-Agent", f"XRD-Viewer/{__version__}".encode())
        req.setTransferTimeout(10000)
        self.reply = self.net.get(req)
        self.reply.finished.connect(self._finished)

    def _finished(self) -> None:
        reply, self.reply = self.reply, None
        manual, self.manual = self.manual, False
        error = ""
        release: dict = {}
        if reply.error() != QNetworkReply.NetworkError.NoError:
            error = reply.errorString()
        else:
            try:
                release = json.loads(bytes(reply.readAll()))
                if not parse_version(release["tag_name"]):
                    raise ValueError("unknown version number")
            except (ValueError, KeyError, TypeError) as exc:
                error = f"unexpected answer from GitHub ({exc})"
        reply.deleteLater()
        if error:
            if manual:                    # offline at startup: stay silent
                self._show_error(error)
            return
        self.settings.setValue("updates/last_check", time.time())
        tag = release["tag_name"]
        if parse_version(tag) > parse_version(__version__):
            if manual or self.settings.value("updates/skipped", "") != tag:
                self._show_update(release)
        elif manual:
            self._box(QMessageBox.Icon.Information, "XRD Viewer is up to date",
                      f"Version {__version__} is the latest version.").exec()

    # ------------------------------------------------------------- dialogs
    def _box(self, icon, title: str, text: str) -> QMessageBox:
        box = QMessageBox(QApplication.activeWindow())
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(title)
        box.setInformativeText(text)
        return box

    def _show_error(self, error: str) -> None:
        box = self._box(QMessageBox.Icon.Warning, "Cannot check for updates",
                        f"{error}\n\n💡 Check your internet connection, or look at the "
                        "releases page in your browser.")
        page = box.addButton("Open Releases Page", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is page:
            QDesktopServices.openUrl(QUrl(RELEASES_URL))

    def _show_update(self, release: dict) -> None:
        tag = release["tag_name"]
        # Only the compiled application is replaced by a download
        url = pick_asset(release.get("assets") or []) if getattr(sys, "frozen", False) else ""
        how = ("The download opens in your browser. Then quit XRD Viewer and replace the old "
               "application with the new one." if url else
               "The releases page explains what is new and how to get it.")
        box = self._box(QMessageBox.Icon.Information, "A new version is available",
                        f"XRD Viewer {tag.lstrip('vV')} is available. You have version "
                        f"{__version__}.\n\n{how}")
        notes = str(release.get("body") or "").strip()
        if notes:
            box.setDetailedText(notes)
        go = box.addButton("Download" if url else "Open Releases Page",
                           QMessageBox.ButtonRole.AcceptRole)
        skip = box.addButton("Skip This Version", QMessageBox.ButtonRole.DestructiveRole)
        later = box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(go)
        box.setEscapeButton(later)
        box.exec()
        if box.clickedButton() is go:
            QDesktopServices.openUrl(QUrl(url or RELEASES_URL))
        elif box.clickedButton() is skip:
            self.settings.setValue("updates/skipped", tag)


_checker: UpdateChecker | None = None


def checker() -> UpdateChecker:
    global _checker
    if _checker is None:
        _checker = UpdateChecker(QApplication.instance())
    return _checker

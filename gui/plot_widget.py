"""
Interactive plot (pyqtgraph) for X-ray diffraction patterns (measured and simulated).

Mouse:
  * wheel: zoom (centred on the cursor) — drag: pan — right-click: pyqtgraph menu;
  * Cursor tool: click a curve to read the value under the cursor (2θ, d, Q,
    intensity, and hkl for simulated patterns);
  * Ruler tool: a draggable band that measures a distance (Δ2θ, d-spacings).

Display options come from ``ViewSettings`` (units 2θ / d / 1/d / Q, log scale,
stacked or collapsed, normalised, labels, reflection markers, film strip).
Export, print and copy all render the plot exactly as displayed (PNG, TIFF, PDF, SVG).
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from typing import Optional

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import (QMarginsF, QPoint, QRect, QRectF, QSize, QSizeF, Qt, QTimer,
                          pyqtSignal)
from PyQt6.QtGui import (QColor, QFont, QImage, QImageWriter, QPageLayout, QPageSize,
                         QPainter, QPdfWriter, QPen)
from PyQt6.QtWidgets import QLabel, QSplitter, QVBoxLayout, QWidget

from parsers.base import fmt_num
from parsers.processing import UNITS, convert_x, d_spacing

from .model import LINE_STYLES, MARKERS, Pattern, ViewSettings

GRID_ALPHA = {"None": 0.0, "Light": 0.12, "Strong": 0.35}
# Legend position → (anchor point of the legend, anchor point of the plot, offset px)
LEGEND_ANCHORS = {
    "Top right": ((1, 0), (1, 0), (-10, 10)), "Top left": ((0, 0), (0, 0), (10, 10)),
    "Bottom right": ((1, 1), (1, 1), (-10, -10)), "Bottom left": ((0, 1), (0, 1), (10, -10)),
}
MAX_LABELS = 400
EXPORT_SCALE = 4             # exported pixels per screen point (PNG, TIFF, print)
EXPORT_DPI = 300             # resolution written in PNG / TIFF files


class BottomAxis(pg.AxisItem):
    """X axis whose first and last numbers may extend past the ends of the axis.

    pyqtgraph hides them when the grid is shown, whatever its own options say.
    """

    room = 0

    def set_room(self, px: int) -> None:
        if px != self.room:
            self.prepareGeometryChange()
            self.room = px
            self.picture = None

    def boundingRect(self) -> QRectF:
        return super().boundingRect().adjusted(-self.room, 0, self.room, 0)


class PatternPlot(QWidget):
    """A plot of several diffraction patterns (measured and simulated)."""

    pointClicked = pyqtSignal(str)     # readout text (status bar)
    cursorMoved = pyqtSignal(str)
    patternClicked = pyqtSignal(str)   # pid of the clicked curve (selects it)

    def __init__(self, kind: str = "xrd", parent=None):
        super().__init__(parent)
        self.kind = kind
        self.settings = ViewSettings()
        self.patterns: list[Pattern] = []
        self._drawn: dict[str, dict] = {}
        self._items: list = []
        self._labels: list[tuple] = []        # (TextItem, x, rel)
        self._last_unit: Optional[str] = None
        self.cursor_mode = True

        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self.split = QSplitter(Qt.Orientation.Vertical)
        lay.addWidget(self.split, 1)

        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget(axisItems={"bottom": BottomAxis("bottom")})
        pi = self.plot.getPlotItem()
        # No clipToView: it limits autoscale to the current view. Peak downsampling
        # keeps long scans fast.
        pi.setDownsampling(auto=True, mode="peak")
        self.legend = pi.addLegend(offset=(-10, 10))
        # "A" button and right-click ▸ View All: same result as our Autoscale
        for signal in (pi.autoBtn.clicked, pi.vb.menu.viewAll.triggered):
            signal.disconnect()
            signal.connect(lambda *_: self.auto_range())
        self.split.addWidget(self.plot)

        # Film strip (View ▸ Film): one grey band per pattern, linked to the X axis
        self.film = pg.PlotWidget()
        self.film.setXLink(self.plot)
        self.film.hideAxis("left")
        self.film.hideAxis("bottom")
        self.film.setMouseEnabled(x=False, y=False)
        self.film.setMenuEnabled(False)
        self.film.setBackground("#1b1b1b")
        self.film.hide()
        self.split.addWidget(self.film)

        self.info = QLabel()
        self.info.setObjectName("Hint")
        lay.addWidget(self.info)
        self._set_default_hint()

        # Readout marker
        self.marker = pg.ScatterPlotItem(size=11, pen=pg.mkPen("#222", width=1.5))
        self.marker.setZValue(1000)
        self.marker_text = pg.TextItem(color="#111", fill=pg.mkBrush(255, 255, 255, 235),
                                       border=pg.mkPen("#bbb"))
        self.marker_text.setZValue(1001)
        # Ruler
        self.ruler = pg.LinearRegionItem(brush=pg.mkBrush(42, 120, 214, 40),
                                         pen=pg.mkPen("#2a78d6", width=1.5))
        self.ruler.setZValue(900)
        self.ruler.sigRegionChanged.connect(self._ruler_changed)
        self.ruler_on = False

        self.plot.scene().sigMouseClicked.connect(self._on_click)
        self._move_proxy = pg.SignalProxy(self.plot.scene().sigMouseMoved, rateLimit=30,
                                          slot=self._on_move)
        pi.vb.sigRangeChanged.connect(lambda *_: self._place_labels())

    def _set_default_hint(self) -> None:
        self.info.setText("🖱  Wheel: zoom  ·  Drag: pan  ·  Click a curve: read its value  ·  "
                          "Right-click: more options")

    # =====================================================================
    #  Rendering
    # =====================================================================
    @property
    def vb(self):
        return self.plot.getPlotItem().vb

    def has_patterns(self) -> bool:
        return any(p.visible for p in self.patterns)

    def render(self, patterns: list[Pattern], settings: ViewSettings,
               autoscale: bool = False, fit_y: bool = False) -> None:
        """Redraw everything. The current zoom is kept unless ``autoscale``.

        ``fit_y`` keeps the X limits and adjusts the intensity axis only.
        """
        self.patterns, self.settings = patterns, settings
        s = settings
        pi = self.plot.getPlotItem()
        prev_range = self.vb.viewRange()
        had_data = bool(self._drawn)
        for it in self._items:
            self.plot.removeItem(it)
        for t, *_ in self._labels:
            self.plot.removeItem(t)
        self._items, self._labels, self._drawn = [], [], {}
        self.legend.clear()
        # Size and position are set before the entries are added (applies to new items)
        self.legend.setLabelTextSize(f"{settings.legend_font_size}pt")
        item_pos, parent_pos, offset = LEGEND_ANCHORS.get(settings.legend_position,
                                                          LEGEND_ANCHORS["Top right"])
        self.legend.anchor(itemPos=item_pos, parentPos=parent_pos, offset=offset)
        self._hide_marker()

        unit = s.unit
        visible = [p for p in patterns if p.visible]

        # --- data in display units
        rows = []
        for p in visible:
            xb, y = p.processed()
            X = convert_x(xb, p.wavelength, unit)
            rows.append([p, xb, X, np.asarray(y, float)])
        # Simulated patterns are scaled to the strongest experimental pattern
        exp_max = max((np.nanmax(r[3]) for r in rows if not r[0].simulated and len(r[3])),
                      default=0.0)
        for r in rows:
            if r[0].simulated and exp_max > 0 and not s.normalized:
                r[3] = r[3] * exp_max / 100.0
        if s.normalized:
            for r in rows:
                m = np.nanmax(np.abs(r[3])) if len(r[3]) else 0
                r[3] = r[3] / m if m else r[3]
        gmax = max((np.nanmax(r[3]) for r in rows if len(r[3])), default=1.0) or 1.0

        n_sim = 0
        legend_entries = []
        for i, (p, xb, X, Y) in enumerate(rows):
            offset = (i * s.stack_gap / 100.0 * gmax if s.stacked else 0.0) + p.y_offset / 100.0 * gmax
            Yd = Y + offset
            if s.log_y:
                Yd = np.where(Yd > 0, Yd, np.nan)
            st = p.style
            pen = QPen(QColor(st.color))
            pen.setWidthF(st.line_width)
            pen.setCosmetic(True)
            pen.setStyle(LINE_STYLES.get(st.line_style, Qt.PenStyle.SolidLine))
            symbol = MARKERS.get(st.marker)
            # No "name=": the legend is filled by hand below (avoids duplicate entries)
            item = pg.PlotDataItem(X, Yd, pen=pen, connect="finite",
                                   symbol=symbol, symbolSize=st.marker_size,
                                   symbolBrush=pg.mkBrush(st.color),
                                   symbolPen=pg.mkPen(st.color))
            item.setOpacity(st.opacity)
            item.setZValue(i)
            self.plot.addItem(item)
            self._items.append(item)
            self._drawn[p.pid] = dict(p=p, xb=xb, X=X, Y=Yd, Yraw=Y, offset=offset)
            if s.legend:
                legend_entries.append((item, p.name + (" (simulated)" if p.simulated and
                                                       "simulated" not in p.name else "")))

            # Background curve
            if p.show_background and not p.simulated and not p.subtract_background:
                bg = p.background() * p.y_scale
                if s.normalized:
                    m = np.nanmax(np.abs(p.processed()[1])) or 1
                    bg = bg / m
                bgi = pg.PlotDataItem(X, bg + offset, pen=pg.mkPen(st.color, width=1,
                                                                   style=Qt.PenStyle.DashLine))
                bgi.setZValue(i - 0.5)
                self.plot.addItem(bgi)
                self._items.append(bgi)

            # Reflection markers (tick marks under the baseline)
            if p.simulated and s.reflection_markers and not s.log_y and p.reflections:
                n_sim += 1
                y0 = offset - n_sim * 0.045 * gmax
                xr = np.array([r.two_theta for r in p.reflections]) + p.x_offset
                Xr = convert_x(xr, p.wavelength, unit)
                xs = np.repeat(Xr, 2)
                ys = np.tile([y0, y0 + 0.035 * gmax], len(Xr))
                ticks = pg.PlotDataItem(xs, ys, connect="pairs",
                                        pen=pg.mkPen(st.color, width=1.4))
                ticks.setZValue(i)
                self.plot.addItem(ticks)
                self._items.append(ticks)

            # Label candidates
            if p.show_labels:
                self._add_labels(p, X, Yd, unit, s)

        # Legend from top to bottom = curves from top to bottom of the stack
        for item, name in reversed(legend_entries):
            self.legend.addItem(item, name)

        # --- axes, fonts, colours
        self.plot.setBackground(s.background)
        font = QFont()
        font.setPointSize(s.font_size)
        style = {"font-size": f"{s.font_size}pt", "color": s.text_color}
        for name in ("left", "bottom"):
            ax = pi.getAxis(name)
            ax.setStyle(tickFont=font)
            ax.setPen(pg.mkPen("#888"))
            ax.setTextPen(pg.mkPen(s.text_color))
        # Room for the numbers at both ends of the X axis (often the limits of the scan)
        room = 2 * s.font_size
        pi.getAxis("bottom").set_room(room)
        pi.layout.setContentsMargins(1, 1, room, 1)
        pi.setLabel("bottom", self.x_label(), **style)
        pi.setLabel("left", self.y_label(rows), **style)
        pi.setTitle(s.title if s.show_title and s.title else None,
                    size=f"{s.font_size + 3}pt", color=s.text_color)
        self.legend.setLabelTextColor(s.text_color)
        self.legend.setVisible(s.legend and len(rows) > 0)
        a = GRID_ALPHA.get(s.grid, 0.12)
        pi.showGrid(x=a > 0, y=a > 0, alpha=a)
        pi.setLogMode(y=s.log_y)

        # --- range
        if autoscale or not had_data or unit != self._last_unit:
            self.auto_range()
            # Again once the widget is laid out (a hidden tab has no size yet)
            QTimer.singleShot(0, self.auto_range)
        else:
            self.vb.setRange(xRange=prev_range[0], yRange=prev_range[1], padding=0)
            if fit_y:
                self.fit_y()
        self._last_unit = unit
        if self.ruler_on:
            self._ruler_changed()
        self._update_film(rows)
        self._place_labels()

    def x_label(self) -> str:
        return UNITS.get(self.settings.unit, UNITS["2theta"])[1]

    def y_label(self, rows) -> str:
        if self.settings.normalized:
            return "Normalised intensity"
        exp = [r[0] for r in rows if not r[0].simulated]
        if exp and exp[0].y_unit_label:
            return exp[0].y_unit_label
        return "Intensity (a.u.)"

    # ---------------------------------------------------------------- labels
    def _label_text(self, p: Pattern, x_base: float, unit: str, hkl: str, d: Optional[float],
                    rel: float, phase: str = "") -> str:
        c = self.settings.label_content
        parts = []
        if c.get("hkl") and hkl:
            parts.append(f"({hkl})")
        if c.get("d") and d:
            parts.append(f"{fmt_num(d, 3)} Å")
        if c.get("x"):
            xv = float(convert_x(np.array([x_base]), p.wavelength, unit)[0])
            parts.append(fmt_num(xv, 2 if unit == "2theta" else 3))
        if c.get("rel"):
            parts.append(f"{fmt_num(rel, 0)}%")
        if c.get("phase") and (phase or p.simulated):
            parts.append(phase or p.name)
        if not parts and hkl:
            parts.append(f"({hkl})")
        return "\n".join(parts)

    def _add_labels(self, p: Pattern, X: np.ndarray, Yd: np.ndarray, unit: str,
                    s: ViewSettings) -> None:
        if p.simulated:
            entries = [(r.two_theta, r.hkl, r.d, r.rel, "") for r in p.reflections]
        else:
            entries = [(pk.x, pk.hkl, pk.d if pk.d else d_spacing(pk.x, p.wavelength), pk.rel,
                        pk.phase) for pk in p.peaks]
        entries = [e for e in entries if e[3] >= s.label_threshold]
        entries.sort(key=lambda e: -e[3])
        order = np.argsort(X)
        Xs, Ys = X[order], Yd[order]
        font = QFont()
        font.setPointSize(s.label_font_size)
        font.setBold(s.label_bold)
        for x_base, hkl, d, rel, phase in entries[:MAX_LABELS]:
            xb = x_base + p.x_offset
            xl = float(convert_x(np.array([xb]), p.wavelength, unit)[0])
            if not np.isfinite(xl):
                continue
            j = int(np.clip(np.searchsorted(Xs, xl), 0, len(Xs) - 1))
            lo, hi = max(0, j - 3), min(len(Ys), j + 4)
            yl = np.nanmax(Ys[lo:hi]) if hi > lo else 0.0
            if not np.isfinite(yl):
                continue
            text = self._label_text(p, x_base, unit, hkl, d, rel, phase)
            t = pg.TextItem(text, color=p.style.color, anchor=(0.5, 1.05))
            t.setFont(font)
            t.setPos(xl, math.log10(yl) if s.log_y and yl > 0 else yl)
            t.setZValue(500)
            self.plot.addItem(t, ignoreBounds=True)
            self._labels.append((t, xl, rel, len(max(text.split("\n"), key=len))))

    def _place_labels(self) -> None:
        """Show only labels inside the view, without overlaps if requested."""
        if not self._labels:
            return
        (x0, x1), _ = self.vb.viewRange()
        width = max(self.vb.width(), 1)
        px_per_unit = width / ((x1 - x0) or 1)
        kept: list[tuple[float, float]] = []
        # Approximate width of one character in pixels (for overlap detection)
        char_px = 0.62 * self.settings.label_font_size * 1.35 * (1.1 if self.settings.label_bold else 1)
        for t, x, rel, nchar in sorted(self._labels, key=lambda e: -e[2]):
            inside = min(x0, x1) <= x <= max(x0, x1)
            if not inside:
                t.setVisible(False)
                continue
            px = (x - x0) * px_per_unit
            half = nchar * char_px / 2 + 3
            if self.settings.hide_overlap and any(abs(px - kp) < half + kh for kp, kh in kept):
                t.setVisible(False)
                continue
            kept.append((px, half))
            t.setVisible(True)

    # ---------------------------------------------------------------- film
    def _update_film(self, rows) -> None:
        self.film.clear()
        if not self.settings.film or not rows:
            self.film.hide()
            return
        self.film.show()
        lut = np.array([[v, v, v] for v in np.linspace(235, 10, 256)], dtype=np.ubyte)
        for i, (p, xb, X, Y) in enumerate(rows):
            ok = np.isfinite(X) & np.isfinite(Y)
            if ok.sum() < 2:
                continue
            xs, order = X[ok], np.argsort(X[ok])
            xs, ys = xs[order], Y[ok][order]
            grid = np.linspace(xs[0], xs[-1], 3000)
            v = np.interp(grid, xs, ys)
            v = np.sqrt(np.clip(v - v.min(), 0, None))
            v = v / (v.max() or 1)
            img = pg.ImageItem(v[:, None])
            img.setLookupTable(lut)
            img.setLevels([0, 1])
            img.setRect(QRectF(grid[0], len(rows) - 1 - i, grid[-1] - grid[0], 0.9))
            self.film.addItem(img)
            lbl = pg.TextItem(p.name, color=p.style.color, anchor=(0, 0.5))
            lbl.setPos(grid[0], len(rows) - 1 - i + 0.45)
            self.film.addItem(lbl)
        self.film.setYRange(0, len(rows), padding=0.02)
        self.split.setSizes([max(300, self.height() - 34 * len(rows) - 40), 34 * len(rows) + 12])

    # =====================================================================
    #  Navigation
    # =====================================================================
    def auto_range(self) -> None:
        """Full view: the plot range if one is set, else from the start to the end of the scans."""
        x = self.settings.x_range or self._scan_limits()
        if x:
            self.vb.setXRange(x[0], x[1], padding=0)
        self.fit_y()

    def _scan_limits(self) -> Optional[tuple[float, float]]:
        """X limits of the measured patterns (of the simulated ones if there is no measurement)."""
        shown = list(self._drawn.values())
        ends = []
        for e in [e for e in shown if not e["p"].simulated] or shown:
            X = e["X"][np.isfinite(e["X"])]
            if len(X):
                ends += [float(X.min()), float(X.max())]
        if not ends or max(ends) <= min(ends):
            return None
        lo, hi = min(ends), max(ends)
        # A scan often stops at 59.99: show 60, so that the axis gets its last number
        tol = 0.002 * (hi - lo)
        return tuple(round(v) if abs(v - round(v)) < tol else v for v in (lo, hi))

    def fit_y(self) -> None:
        """Adjust the intensity axis to what is displayed between the current X limits."""
        s = self.settings
        if s.y_range:
            y0, y1 = s.y_range
            if s.log_y:
                if y1 <= 0:
                    return
                y0, y1 = math.log10(y0 if y0 > 0 else y1 * 1e-4), math.log10(y1)
            self.vb.setYRange(y0, y1, padding=0)
            return
        x0, x1 = sorted(self.vb.viewRange()[0])
        lows, highs = [], []
        for it in self._items:              # curves, backgrounds, reflection markers
            X, Y = it.getOriginalDataset()
            if X is None or not len(X):
                continue
            Y = Y[(X >= x0) & (X <= x1)]
            Y = Y[np.isfinite(Y) & (Y > 0)] if s.log_y else Y[np.isfinite(Y)]
            if len(Y):
                lows.append(float(Y.min()))
                highs.append(float(Y.max()))
        if not lows:
            return
        y0, y1 = min(lows), max(highs)
        if s.log_y:
            y0, y1 = math.log10(y0), math.log10(y1)
        margin = 0.03 * ((y1 - y0) or abs(y1) or 1.0)
        y0, y1 = y0 - margin, y1 + margin
        # Headroom so that labels on the tallest peaks are not cut at the top
        if self._labels and not s.log_y:
            lines = max(t.textItem.toPlainText().count("\n") + 1 for t, *_ in self._labels)
            h = max(self.vb.height(), 200)
            y1 += (y1 - y0) * min(0.4, lines * s.label_font_size * 1.6 / h)
        self.vb.setYRange(y0, y1, padding=0)

    def zoom(self, factor: float) -> None:
        """Horizontal zoom around the centre (factor < 1 zooms in)."""
        (x0, x1), _ = self.vb.viewRange()
        c, h = (x0 + x1) / 2, (x1 - x0) / 2 * factor
        self.vb.setXRange(c - h, c + h, padding=0)

    def center_on(self, x: float, half_width: float) -> None:
        self.vb.setXRange(x - half_width, x + half_width, padding=0)
        self.fit_y()

    # =====================================================================
    #  Tools: cursor readout and ruler
    # =====================================================================
    def set_ruler(self, on: bool) -> None:
        self.ruler_on = on
        if on:
            (x0, x1), _ = self.vb.viewRange()
            w = (x1 - x0) * 0.08
            c = (x0 + x1) / 2
            self.ruler.setRegion((c - w / 2, c + w / 2))
            self.plot.addItem(self.ruler, ignoreBounds=True)
            self._ruler_changed()
        else:
            self.plot.removeItem(self.ruler)
            self._set_default_hint()

    def _ruler_changed(self) -> None:
        lo, hi = sorted(self.ruler.getRegion())
        unit = self.settings.unit
        name = {"2theta": "2θ", "d": "d", "inv_d": "1/d", "q": "Q"}[unit]
        u = {"2theta": "°", "d": " Å", "inv_d": " Å⁻¹", "q": " Å⁻¹"}[unit]
        text = (f"📏 Ruler: {name} from {fmt_num(lo, 4)} to {fmt_num(hi, 4)}{u}   "
                f"Δ = {fmt_num(hi - lo, 4)}{u}")
        if unit == "2theta":
            lam = next((p.wavelength for p in self.patterns if p.visible and p.wavelength), None)
            d1, d2 = d_spacing(lo, lam), d_spacing(hi, lam)
            if d1 and d2:
                text += f"   (d = {fmt_num(d1, 4)} → {fmt_num(d2, 4)} Å)"
        text += "   (drag the band or its edges)"
        self.info.setText(text)

    def _describe(self, e: dict, k: int) -> str:
        p: Pattern = e["p"]
        xb, yraw = float(e["xb"][k]), float(e["Yraw"][k])
        lines = [p.name, f"2θ = {fmt_num(xb, 3)}°"]
        d = d_spacing(xb, p.wavelength)
        if d:
            lines.append(f"d = {fmt_num(d, 4)} Å   Q = {fmt_num(2 * math.pi / d, 4)} Å⁻¹")
        lines.append(f"I = {fmt_num(yraw, 1 if p.simulated else 0)}")
        if p.simulated and p.reflections:
            r = min(p.reflections, key=lambda r: abs(r.two_theta + p.x_offset - xb))
            if abs(r.two_theta + p.x_offset - xb) < 0.4:
                lines.append(f"hkl = ({r.hkl})   m = {r.multiplicity}   I = {fmt_num(r.rel, 1)}%")
        return "\n".join(lines)

    def _on_click(self, ev) -> None:
        if ev.button() != Qt.MouseButton.LeftButton or not self._drawn or not self.cursor_mode:
            return
        pos = ev.scenePos()
        if not self.vb.sceneBoundingRect().contains(pos):
            return
        vx = self.vb.mapSceneToView(pos).x()
        log = self.settings.log_y
        best = None
        for e in self._drawn.values():
            X, Y = e["X"], e["Y"]
            if len(X) == 0:
                continue
            j = int(np.nanargmin(np.abs(X - vx)))
            for k in range(max(0, j - 40), min(len(X), j + 41)):
                yk = Y[k]
                if not np.isfinite(yk) or not np.isfinite(X[k]):
                    continue
                if log:
                    if yk <= 0:
                        continue
                    yk = math.log10(yk)
                sp = self.vb.mapViewToScene(pg.Point(X[k], yk))
                dist = math.hypot(sp.x() - pos.x(), sp.y() - pos.y())
                if best is None or dist < best[0]:
                    best = (dist, e, k, X[k], yk)
        if best is None or best[0] > 40:
            self._hide_marker()
            self.pointClicked.emit("Click closer to a curve to read its value.")
            return
        _, e, k, x, yv = best
        text = self._describe(e, k)
        self.marker.setData([x], [yv], brush=pg.mkBrush(e["p"].style.color))
        if self.marker not in self.plot.getPlotItem().items:
            self.plot.addItem(self.marker, ignoreBounds=True)
            self.plot.addItem(self.marker_text, ignoreBounds=True)
        self.marker_text.setText(text)
        (vx0, vx1), (vy0, vy1) = self.vb.viewRange()
        right = (x - min(vx0, vx1)) / (abs(vx1 - vx0) or 1) > 0.6
        upper = (yv - vy0) / ((vy1 - vy0) or 1) > 0.6
        self.marker_text.setAnchor((1.05 if right else -0.05, -0.1 if upper else 1.1))
        self.marker_text.setPos(x, yv)
        self.marker_text.show()
        self.pointClicked.emit(text.replace("\n", "  ·  "))
        self.patternClicked.emit(e["p"].pid)

    def _on_move(self, evt) -> None:
        pos = evt[0]
        if not self._drawn or not self.vb.sceneBoundingRect().contains(pos):
            return
        p = self.vb.mapSceneToView(pos)
        y = 10 ** p.y() if self.settings.log_y else p.y()
        name, u = {"2theta": ("2θ", "°"), "d": ("d", " Å"), "inv_d": ("1/d", " Å⁻¹"),
                   "q": ("Q", " Å⁻¹")}[self.settings.unit]
        self.cursorMoved.emit(f"{name} = {fmt_num(p.x(), 3)}{u}, I = {fmt_num(y, 1)}")

    def _hide_marker(self) -> None:
        self.marker.setData([], [])
        self.marker_text.hide()

    # =====================================================================
    #  Export: the displayed plot itself is rendered, so files match the screen
    # =====================================================================
    @contextmanager
    def _export_mode(self, scale: float):
        """Prepare the items for a drawing with ``scale`` pixels per screen point.

        All pens of the plot are cosmetic (fixed width in device pixels): in a larger
        image they would look thinner than on screen, so they are widened. The pens are
        replaced without the setters, which could trigger a new autoscale.
        """
        def wide(pen) -> QPen:
            pen = pg.mkPen(pen)               # a copy
            if pen.isCosmetic():
                pen.setWidthF((pen.widthF() or 1.0) * scale)
            return pen

        undo = []

        def swap(owner, key: str) -> None:
            is_dict = isinstance(owner, dict)
            old = owner.get(key) if is_dict else getattr(owner, key, None)
            if old is None:
                return
            put = owner.__setitem__ if is_dict else (lambda k, v: setattr(owner, k, v))
            put(key, wide(old))
            undo.append(lambda: put(key, old))

        exported = []
        try:
            for view in (self.plot, self.film):
                for it in view.scene().items():
                    if hasattr(it, "setExportMode"):       # symbols as shapes, not bitmaps
                        it.setExportMode(True, {"antialias": True, "resolutionScale": 1.0})
                        exported.append(it)
                    if scale == 1:
                        continue
                    if isinstance(it, (pg.PlotDataItem, pg.PlotCurveItem, pg.ScatterPlotItem)):
                        swap(it.opts, "pen")
                    elif isinstance(it, pg.TextItem):
                        swap(it, "border")
                    elif isinstance(it, pg.InfiniteLine):
                        swap(it, "currentPen")
                    elif isinstance(it, pg.AxisItem):
                        swap(it, "_pen")          # setPen() would also recolour the label
                        it.picture = None         # cached drawing of the axis
                        undo.append(lambda it=it: setattr(it, "picture", None))
            yield
        finally:
            for restore in reversed(undo):
                restore()
            for it in exported:
                it.setExportMode(False)

    def _paint(self, painter: QPainter, scale: float = 1.0) -> None:
        """Draw the plot (and the film strip if shown) as displayed, in screen points."""
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.TextAntialiasing)
        button = self.plot.getPlotItem().autoBtn      # small "A" shown under the mouse
        opacity = button.opacity()
        button.setOpacity(0)
        try:
            with self._export_mode(scale):
                for view in (self.plot, self.film):
                    if view.isHidden():
                        continue
                    area = view.viewport().rect()
                    corner = view.viewport().mapTo(self.split, QPoint(0, 0))
                    view.render(painter, QRectF(QRect(corner, area.size())), area)
        finally:
            button.setOpacity(opacity)

    def render_image(self, scale: float = EXPORT_SCALE) -> QImage:
        """The plot as displayed, with ``scale`` pixels per screen point."""
        size = self.split.size()
        img = QImage(QSize(round(size.width() * scale), round(size.height() * scale)),
                     QImage.Format.Format_RGB32)
        # Same logical resolution as the screen: fonts keep their relative size
        img.setDotsPerMeterX(round(self.logicalDpiX() / 0.0254))
        img.setDotsPerMeterY(round(self.logicalDpiY() / 0.0254))
        img.setDevicePixelRatio(scale)
        img.fill(QColor(self.settings.background))
        painter = QPainter(img)
        self._paint(painter, scale)
        painter.end()
        return img

    def export(self, path: str) -> None:
        """Save the plot as displayed. The format follows the file extension."""
        ext = path.lower().rsplit(".", 1)[-1]
        if ext in ("pdf", "svg"):
            self._export_vector(path, ext)
            return
        img = self.render_image()
        img.setDevicePixelRatio(1)
        img.setDotsPerMeterX(round(EXPORT_DPI / 0.0254))
        img.setDotsPerMeterY(round(EXPORT_DPI / 0.0254))
        writer = QImageWriter(path)
        if ext in ("tif", "tiff"):
            writer.setCompression(1)          # lossless (LZW)
        if not writer.write(img):
            raise OSError(f"cannot write {path}: {writer.errorString()}")

    def _export_vector(self, path: str, ext: str) -> None:
        size, dpi = self.split.size(), self.logicalDpiX()
        if ext == "pdf":
            device = QPdfWriter(path)
            device.setResolution(dpi)
            device.setTitle(self.settings.title or "XRD Viewer")
            page = QSizeF(size.width() * 72 / dpi, size.height() * 72 / dpi)
            device.setPageLayout(QPageLayout(
                QPageSize(page, QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch),
                QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0)))
        else:
            from PyQt6.QtSvg import QSvgGenerator
            device = QSvgGenerator()
            device.setFileName(path)
            device.setResolution(dpi)
            device.setSize(size)
            device.setViewBox(QRect(QPoint(0, 0), size))
            device.setTitle(self.settings.title or "XRD Viewer")
        painter = QPainter()
        if not painter.begin(device):
            raise OSError(f"cannot write {path}")
        painter.fillRect(QRect(QPoint(0, 0), size), QColor(self.settings.background))
        self._paint(painter)
        if not painter.end():
            raise OSError(f"cannot write {path}")

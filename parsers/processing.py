"""
Numerical tools for 1D patterns: x-axis unit conversion (diffraction),
smoothing, background estimation and peak search. Pure numpy (no scipy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

# ---------------------------------------------------------------------------
# Diffraction x-axis units (Radiation ▸ 2θ / d / 1/d / 2π/d)
# ---------------------------------------------------------------------------
UNITS = {
    "2theta": ("2θ", "2θ (°)"),
    "d": ("d", "d-spacing (Å)"),
    "inv_d": ("1/d", "1/d (Å⁻¹)"),
    "q": ("2π/d", "Q = 2π/d (Å⁻¹)"),
}


def convert_x(two_theta: np.ndarray, wavelength: Optional[float], unit: str) -> np.ndarray:
    """Convert 2θ (°) to another unit using the pattern's own wavelength (Å)."""
    if unit == "2theta" or not wavelength:
        return np.asarray(two_theta, float)
    sin_t = np.sin(np.radians(np.asarray(two_theta, float) / 2))
    with np.errstate(divide="ignore", invalid="ignore"):
        if unit == "d":
            return np.where(sin_t > 0, wavelength / (2 * sin_t), np.nan)
        if unit == "inv_d":
            return 2 * sin_t / wavelength
        if unit == "q":
            return 4 * math.pi * sin_t / wavelength
    return np.asarray(two_theta, float)


def to_two_theta(value: float, wavelength: Optional[float], unit: str) -> Optional[float]:
    """Inverse of ``convert_x`` for one value (None if impossible)."""
    if unit == "2theta" or not wavelength:
        return value
    if unit == "d":
        s = wavelength / (2 * value) if value > 0 else 2
    elif unit == "inv_d":
        s = value * wavelength / 2
    else:
        s = value * wavelength / (4 * math.pi)
    return math.degrees(2 * math.asin(s)) if 0 < s < 1 else None


def d_spacing(two_theta: float, wavelength: Optional[float]) -> Optional[float]:
    if not wavelength or not 0 < two_theta < 180:
        return None
    return wavelength / (2 * math.sin(math.radians(two_theta / 2)))


# ---------------------------------------------------------------------------
# Smoothing and background
# ---------------------------------------------------------------------------
def smooth(y: np.ndarray, radius: int) -> np.ndarray:
    """Savitzky-Golay smoothing (quadratic, window 2·radius+1). Keeps peak heights
    better than a moving average."""
    if radius < 1 or len(y) < 2 * radius + 3:
        return y
    x = np.arange(-radius, radius + 1)
    A = np.vander(x, 3, increasing=True)
    coef = np.linalg.pinv(A)[0]                       # value of the fit at the centre
    padded = np.pad(y, radius, mode="edge")
    return np.convolve(padded, coef[::-1], mode="valid")


def snip_background(y: np.ndarray, window_points: int) -> np.ndarray:
    """SNIP background (Ryan et al. 1988) on the LLS-transformed signal.

    ``window_points`` should be about the width of the broadest peak, in points.
    """
    m = int(max(2, min(window_points, len(y) // 3)))
    yy = np.clip(np.asarray(y, float), 0, None)
    v = np.log(np.log(np.sqrt(yy + 1) + 1) + 1)
    for p in range(1, m + 1):
        avg = 0.5 * (v[:-2 * p] + v[2 * p:])
        v[p:-p] = np.minimum(v[p:-p], avg)
    return (np.exp(np.exp(v) - 1) - 1) ** 2 - 1


# ---------------------------------------------------------------------------
# Peak search
# ---------------------------------------------------------------------------
@dataclass
class Peak:
    """A peak found in an experimental pattern (or a simulated line)."""

    x: float               # position in ° 2θ
    height: float          # intensity above the local baseline
    rel: float             # relative height (strongest = 100)
    fwhm: Optional[float] = None   # full width at half maximum (base units)
    hkl: str = ""          # Miller indices (simulated line, or matched reflection)
    d: Optional[float] = None
    phase: str = ""        # name of the simulated phase it was matched to


def find_peaks(x: np.ndarray, y: np.ndarray, min_rel: float = 5.0,
               min_separation: float = 0.1, smooth_radius: int = 2) -> list[Peak]:
    """Simple robust peak search.

    :param min_rel: minimum prominence, in % of the strongest peak
    :param min_separation: minimum distance between two peaks (x units)
    """
    if len(x) < 5:
        return []
    order = np.argsort(x)
    x, y = np.asarray(x, float)[order], np.asarray(y, float)[order]
    ys = smooth(y, smooth_radius)
    step = np.median(np.diff(x)) or 1.0
    half_win = max(3, int(round(min_separation * 3 / step)))
    # Candidate local maxima
    cand = np.nonzero((ys[1:-1] > ys[:-2]) & (ys[1:-1] >= ys[2:]))[0] + 1
    if len(cand) == 0:
        return []
    # Prominence ≈ height above the highest of the two side minima
    prom = np.empty(len(cand))
    for i, c in enumerate(cand):
        lo, hi = max(0, c - half_win), min(len(ys), c + half_win + 1)
        prom[i] = ys[c] - max(ys[lo:c + 1].min(), ys[c:hi].min())
    pmax = prom.max() or 1.0
    keep = prom >= pmax * min_rel / 100.0
    cand, prom = cand[keep], prom[keep]
    # Enforce the minimum separation, strongest first
    chosen: list[int] = []
    for i in np.argsort(-prom):
        if all(abs(x[cand[i]] - x[cand[j]]) >= min_separation for j in chosen):
            chosen.append(i)
    peaks = []
    for i in sorted(chosen, key=lambda j: x[cand[j]]):
        c = cand[i]
        base = ys[c] - prom[i]
        peaks.append(Peak(x=float(x[c]), height=float(prom[i]), rel=100 * prom[i] / pmax,
                          fwhm=_fwhm(x, ys, c, base + prom[i] / 2)))
    return peaks


def _fwhm(x: np.ndarray, y: np.ndarray, c: int, half: float) -> Optional[float]:
    """Width at ``half`` by linear interpolation on both sides of index c."""
    i = c
    while i > 0 and y[i] > half:
        i -= 1
    j = c
    while j < len(y) - 1 and y[j] > half:
        j += 1
    if i == 0 or j == len(y) - 1:
        return None
    xl = np.interp(half, [y[i], y[i + 1]], [x[i], x[i + 1]])
    xr = np.interp(half, [y[j], y[j - 1]], [x[j], x[j - 1]])
    return float(xr - xl)


def scherrer_size_nm(two_theta: float, fwhm_deg: Optional[float], wavelength: Optional[float],
                     instrumental_deg: float = 0.0, k: float = 0.9) -> Optional[float]:
    """Crystallite size (nm) from a peak width, Scherrer equation.

    The instrumental width is removed in quadrature. Gives an order of magnitude
    only (no strain separation).
    """
    if not fwhm_deg or not wavelength:
        return None
    beta2 = fwhm_deg**2 - instrumental_deg**2
    if beta2 <= 0:
        return None
    beta = math.radians(math.sqrt(beta2))
    return k * wavelength / (beta * math.cos(math.radians(two_theta / 2))) / 10.0

"""
Powder diffraction pattern simulation from a crystal structure (CIF).

Steps
-----
1. **Reflections** — every (h, k, l) with d ≥ d_min is generated
   (d_min = λ / 2 sin θ_max). Friedel pairs are merged, then reflections with
   the same d-spacing are grouped into one powder line whose multiplicity is
   the number of reflections it contains.
2. **Structure factors** — for each reflection
       F(hkl) = Σ_j occ_j · f_j(s) · exp(−B_j s²) · exp(2πi (h x_j + k y_j + l z_j))
   with s = sin θ / λ = 1 / 2d, over all atoms of the unit cell.
   f_j(s) comes from gemmi's tables: IT92 for X-rays, neutron scattering
   lengths (neutron92), or electron form factors (c4322).
3. **Integrated intensity** — I = m · |F|² · LP(θ), with the Lorentz-polarisation
   factor LP = (1 + cos² 2θ) / (sin² θ cos θ) for X-rays (unpolarised beam, no
   monochromator) and 1 / (sin² θ cos θ) for neutrons and electrons.
4. **Profile** — each line becomes a peak (Gaussian, Lorentzian or
   pseudo-Voigt) of width
       H = √(H_instr² + (β_size + β_strain)²)
   β_size = K λ / (L cos θ) (Scherrer, K = 0.9) and β_strain = 4 ε tan θ.
   With "Kα2" on, each line is doubled at λ₂ with the Kα2/Kα1 ratio.

Not modelled: preferred orientation, absorption, anomalous scattering,
anisotropic displacement (isotropic B only). Intensities are relative.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from .base import CrystalStructure

try:
    import gemmi   # type: ignore
except ImportError:   # pragma: no cover
    gemmi = None

RADIATIONS = {"xray": "X-rays", "neutron": "Neutrons", "electron": "Electrons"}
PROFILES = {"gaussian": "Gaussian", "lorentzian": "Lorentzian", "pseudo-voigt": "Pseudo-Voigt"}

# Common anode wavelengths (Kα1, Kα2) in Å
WAVELENGTH_PRESETS = {
    "Cu Kα": (1.540598, 1.544426),
    "Co Kα": (1.788965, 1.792850),
    "Fe Kα": (1.936042, 1.939980),
    "Cr Kα": (2.289700, 2.293606),
    "Mo Kα": (0.709300, 0.713590),
    "Ag Kα": (0.559410, 0.563810),
}


@dataclass
class SimulationSettings:
    """Parameters of the simulated pattern (edited in Inspector ▸ Parameters)."""

    radiation: str = "xray"
    wavelength: float = 1.540598           # Å (Kα1)
    wavelength2: float = 1.544426          # Å (Kα2)
    use_ka2: bool = False
    ka2_ratio: float = 0.5
    two_theta_min: float = 5.0
    two_theta_max: float = 90.0
    step: float = 0.01                     # ° 2θ
    profile: str = "pseudo-voigt"
    eta: float = 0.5                       # Lorentzian fraction of the pseudo-Voigt
    fwhm: float = 0.10                     # instrumental width, ° 2θ
    particle_size_nm: float = 0.0          # 0 = no size broadening
    strain_percent: float = 0.0            # 0 = no microstrain
    use_displacement: bool = True          # use Uiso/Biso from the CIF
    b_global: float = 0.0                  # Å², used when the CIF has none
    min_rel_intensity: float = 0.05        # % — weaker lines are dropped (Reflexions Limit)
    auto_from_experiment: bool = True      # copy λ and 2θ range from loaded patterns

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "SimulationSettings":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class Reflection:
    """One powder line (all symmetry-equivalent reflections merged)."""

    h: int
    k: int
    l: int
    d: float
    two_theta: float           # for the current Kα1 wavelength
    multiplicity: int
    f2: float                  # |F|² of one reflection
    intensity: float           # integrated intensity m·|F|²·LP (arbitrary units)
    rel: float = 0.0           # relative intensity, strongest = 100

    @property
    def hkl(self) -> str:
        """Miller indices as text, e.g. "1 1 1" or "1 -1 0" (spaces for clarity)."""
        if all(abs(v) < 10 for v in (self.h, self.k, self.l)):
            # Negative index written with a combining overline (crystallographic style)
            return "".join(f"{v}" if v >= 0 else f"{-v}̅" for v in (self.h, self.k, self.l))
        return f"{self.h} {self.k} {self.l}"


@dataclass
class _LineCache:
    dmin: float
    d: np.ndarray
    f2: np.ndarray
    mult: np.ndarray
    hkl: np.ndarray            # representative indices (n, 3)


class PowderSimulator:
    """Simulates patterns and caches structure factors between calls.

    Changing only the peak shape, wavelength (within the cached d range) or
    Kα2 is fast because |F|² is not recomputed.
    """

    MAX_WORK = 4e8   # reflections × atoms above which the computation is refused

    def __init__(self):
        self._cache: dict = {}

    # ------------------------------------------------------------------ public
    def simulate(self, st: CrystalStructure, s: SimulationSettings
                 ) -> tuple[np.ndarray, np.ndarray, list[Reflection]]:
        """Return (2θ, intensity scaled to max = 100, reflection list)."""
        lam = s.wavelength
        tmax = min(s.two_theta_max, 179.0)
        dmin = lam / (2 * math.sin(math.radians(tmax / 2)))
        lines = self._lines(st, s, dmin)
        refl = self._reflections(lines, s)
        x, y = self._profile(refl, s)
        return x, y, refl

    # ------------------------------------------------------------------ steps
    def _lines(self, st: CrystalStructure, s: SimulationSettings, dmin: float) -> _LineCache:
        key = (id(st), s.radiation, s.use_displacement and st.has_displacement,
               round(s.b_global, 4))
        cached = self._cache.get(key)
        if cached is not None and cached.dmin <= dmin + 1e-9:
            keep = cached.d >= dmin
            return _LineCache(dmin, cached.d[keep], cached.f2[keep], cached.mult[keep],
                              cached.hkl[keep])
        # Compute a little beyond what is needed so small changes reuse the cache
        lines = self._compute_lines(st, s, dmin * 0.97)
        self._cache[key] = lines
        keep = lines.d >= dmin
        return _LineCache(dmin, lines.d[keep], lines.f2[keep], lines.mult[keep], lines.hkl[keep])

    def _compute_lines(self, st: CrystalStructure, s: SimulationSettings, dmin: float) -> _LineCache:
        if not st.cell_atoms:
            raise ValueError("The structure contains no atoms.")
        # Reciprocal metric tensor G* = (Gᵀ)⁻¹ with G = MᵀM
        M = st.orth_matrix
        g_star = np.linalg.inv(M.T @ M)
        hmax = [int(math.floor(L / dmin)) + 1 for L in (st.a, st.b, st.c)]
        hh, kk, ll = np.meshgrid(*(np.arange(-m, m + 1) for m in hmax), indexing="ij")
        hkl = np.stack([hh.ravel(), kk.ravel(), ll.ravel()], axis=1)
        # Half of reciprocal space: Friedel mates have the same |F|²
        pos = (hkl[:, 0] > 0) | ((hkl[:, 0] == 0) & (hkl[:, 1] > 0)) | \
              ((hkl[:, 0] == 0) & (hkl[:, 1] == 0) & (hkl[:, 2] > 0))
        hkl = hkl[pos]
        inv_d2 = np.einsum("ij,jk,ik->i", hkl, g_star, hkl)
        keep = inv_d2 <= 1.0 / dmin**2
        hkl, inv_d2 = hkl[keep], inv_d2[keep]
        n_atoms = len(st.cell_atoms)
        if len(hkl) * n_atoms > self.MAX_WORK:
            raise ValueError(f"Too many reflections ({len(hkl)}) for {n_atoms} atoms: reduce "
                             "the 2θ range (Radiation ▸ Reflexions Limit…).")
        s_val = 0.5 * np.sqrt(inv_d2)                      # sin θ / λ = 1 / 2d

        frac = np.array([a.frac for a in st.cell_atoms])
        occ = np.array([a.occupancy for a in st.cell_atoms])
        use_b = s.use_displacement and st.has_displacement
        b_iso = np.array([a.b_iso if use_b else s.b_global for a in st.cell_atoms])
        elements = [a.element for a in st.cell_atoms]
        uniq = sorted(set(elements))
        el_index = np.array([uniq.index(e) for e in elements])

        f2 = np.empty(len(hkl))
        chunk = max(1, int(2e6 // max(n_atoms, 1)))
        for start in range(0, len(hkl), chunk):
            sl = slice(start, start + chunk)
            ss = s_val[sl]
            fel = np.stack([form_factor(e, ss, s.radiation) for e in uniq], axis=1)  # (n, n_el)
            f_atoms = fel[:, el_index]                                               # (n, N)
            dw = np.exp(-np.outer(ss**2, b_iso))
            phase = np.exp(2j * np.pi * (hkl[sl] @ frac.T))
            F = (occ * f_atoms * dw * phase).sum(axis=1)
            f2[sl] = (F * F.conj()).real

        # Group reflections of equal d into powder lines
        d = 1.0 / np.sqrt(inv_d2)
        key = np.round(d, 5)
        order = np.lexsort((-f2, key))
        key_sorted = key[order]
        starts = np.r_[0, np.nonzero(np.diff(key_sorted))[0] + 1]
        ends = np.r_[starts[1:], len(order)]
        out_d, out_f2, out_m, out_hkl = [], [], [], []
        for a, b in zip(starts, ends):
            idx = order[a:b]
            m = 2 * len(idx)                                 # × 2: Friedel mates
            total = f2[idx].sum() * 2
            if total < 1e-10 * max(f2.max(), 1e-30):
                continue                                     # systematic absence
            members = np.vstack([hkl[idx], -hkl[idx]])
            out_d.append(d[idx[0]])
            out_f2.append(total / m)
            out_m.append(m)
            out_hkl.append(_nice_hkl(members))
        return _LineCache(dmin, np.array(out_d), np.array(out_f2), np.array(out_m, int),
                          np.array(out_hkl, int).reshape(-1, 3))

    def _reflections(self, lines: _LineCache, s: SimulationSettings) -> list[Reflection]:
        lam = s.wavelength
        sin_t = np.clip(lam / (2 * lines.d), 0, 1)
        theta = np.arcsin(sin_t)
        tt = np.degrees(2 * theta)
        lp = 1.0 / (np.sin(theta) ** 2 * np.cos(theta))
        if s.radiation == "xray":
            lp *= 1 + np.cos(2 * theta) ** 2
        inten = lines.mult * lines.f2 * lp
        keep = (tt >= s.two_theta_min) & (tt <= s.two_theta_max)
        if not keep.any():
            return []
        imax = inten[keep].max() or 1.0
        out = []
        for i in np.nonzero(keep)[0]:
            rel = 100.0 * inten[i] / imax
            if rel < s.min_rel_intensity:
                continue
            h, k, l = (int(v) for v in lines.hkl[i])
            out.append(Reflection(h, k, l, float(lines.d[i]), float(tt[i]),
                                  int(lines.mult[i]), float(lines.f2[i]), float(inten[i]), rel))
        out.sort(key=lambda r: r.two_theta)
        return out

    def _profile(self, refl: list[Reflection], s: SimulationSettings
                 ) -> tuple[np.ndarray, np.ndarray]:
        x = np.arange(s.two_theta_min, s.two_theta_max + s.step / 2, s.step)
        y = np.zeros_like(x)
        if not refl:
            return x, y
        components = [(s.wavelength, 1.0)]
        if s.use_ka2 and s.radiation == "xray" and s.wavelength2 > 0:
            components.append((s.wavelength2, s.ka2_ratio))
        lorentz_tail = s.profile != "gaussian"
        for lam, weight in components:
            for r in refl:
                st = lam / (2 * r.d)
                if st >= 1:
                    continue
                theta = math.asin(st)
                pos = math.degrees(2 * theta)
                H = peak_fwhm(theta, lam, s)
                half = H * (25 if lorentz_tail else 4)
                i0, i1 = np.searchsorted(x, (pos - half, pos + half))
                if i1 <= i0:
                    continue
                y[i0:i1] += weight * r.intensity * profile_shape(x[i0:i1] - pos, H, s)
        m = y.max()
        if m > 0:
            y *= 100.0 / m
        return x, y


def peak_fwhm(theta: float, lam: float, s: SimulationSettings) -> float:
    """Total peak width (° 2θ) from instrument, crystallite size and strain."""
    beta = 0.0
    if s.particle_size_nm > 0:
        beta += 0.9 * lam / (s.particle_size_nm * 10.0 * math.cos(theta))   # radians
    if s.strain_percent > 0:
        beta += 4 * (s.strain_percent / 100.0) * math.tan(theta)
    return math.sqrt(max(s.fwhm, 1e-4) ** 2 + math.degrees(beta) ** 2)


def profile_shape(dx: np.ndarray, H: float, s: SimulationSettings) -> np.ndarray:
    """Area-normalised peak profile (so peak areas equal integrated intensities)."""
    g = (2 / H) * math.sqrt(math.log(2) / math.pi) * np.exp(-4 * math.log(2) * dx**2 / H**2)
    if s.profile == "gaussian":
        return g
    lor = (2 / (math.pi * H)) / (1 + 4 * dx**2 / H**2)
    if s.profile == "lorentzian":
        return lor
    eta = min(max(s.eta, 0.0), 1.0)
    return eta * lor + (1 - eta) * g


_FF_CACHE: dict = {}


def form_factor(element: str, s: np.ndarray, radiation: str) -> np.ndarray:
    """Scattering factor of one element at s = sin θ / λ."""
    key = (element, radiation)
    coefs = _FF_CACHE.get(key)
    if coefs is None:
        coefs = _coefficients(element, radiation)
        _FF_CACHE[key] = coefs
    kind, c = coefs
    if kind == "const":
        return np.full_like(s, c, dtype=float)
    a, b, c0 = c
    s2 = s[:, None] ** 2
    return (a * np.exp(-b * s2)).sum(axis=1) + c0


def _coefficients(element: str, radiation: str):
    if gemmi is None:
        z = _ATOMIC_NUMBERS.get(element, 6)
        return ("const", float(z))
    try:
        el = gemmi.Element(element)
    except Exception:
        el = gemmi.Element("C")
    if radiation == "neutron":
        b = el.neutron92.get_coefs()
        return ("const", float(b[0]) if b else 1.0)
    if radiation == "electron":
        c = np.array(el.c4322.get_coefs(), float)
        return ("gauss", (c[:5], c[5:10], 0.0))
    c = np.array(el.it92.get_coefs(), float)
    return ("gauss", (c[:4], c[4:8], c[8]))


def _nice_hkl(members: np.ndarray) -> tuple[int, int, int]:
    """Pick the most readable representative of equivalent reflections
    (as many non-negative indices as possible, then largest h, k, l)."""
    nonneg = (members >= 0).sum(axis=1)
    order = np.lexsort((members[:, 2], members[:, 1], members[:, 0], nonneg))
    h, k, l = members[order[-1]]
    return int(h), int(k), int(l)


# Fallback only (no gemmi): atomic numbers of common elements
_ATOMIC_NUMBERS = {e: i + 1 for i, e in enumerate(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga "
    "Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
    "Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi".split())}

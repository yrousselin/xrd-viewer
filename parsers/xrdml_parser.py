"""
Reader for XRDML files (powder X-ray diffraction, PANalytical / Malvern
Panalytical: X'Pert, Empyrean, Aeris...).

XRDML is XML. Its namespace changes with the software version (1.0 to 2.x),
so it is ignored altogether: only the local tag names are used.

Simplified layout:

    xrdMeasurements
    ├── comment/entry          → system, goniometer (free text)
    ├── sample                 → sample id / name
    └── xrdMeasurement
        ├── usedWavelength     → kAlpha1, kAlpha2, kBeta, ratio
        ├── incidentBeamPath   → tube (anode, kV, mA), slits, mirror
        ├── diffractedBeamPath → detector
        └── scan (one or more)
            └── dataPoints
                ├── positions axis="2Theta" (start/end or list)
                ├── commonCountingTime
                └── counts | intensities
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

from .base import (KIND_XRD, Candidate, Curve, Dataset, ParamGroup,
                   UserFacingError, fmt_num)


# ---------------------------------------------------------------------------
# Namespace-independent XML helpers
# ---------------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(elem: Optional[ET.Element], name: str) -> Optional[ET.Element]:
    if elem is None:
        return None
    for c in elem:
        if _local(c.tag) == name:
            return c
    return None


def _children(elem: Optional[ET.Element], name: str) -> list[ET.Element]:
    return [] if elem is None else [c for c in elem if _local(c.tag) == name]


def _find(elem: Optional[ET.Element], name: str) -> Optional[ET.Element]:
    if elem is None:
        return None
    for c in elem.iter():
        if _local(c.tag) == name:
            return c
    return None


def _text(elem: Optional[ET.Element]) -> str:
    return (elem.text or "").strip() if elem is not None else ""


def _float(elem: Optional[ET.Element]) -> Optional[float]:
    try:
        return float(_text(elem))
    except ValueError:
        return None


# Reference Kα1 wavelengths (Å) to recognise the anode from λ
KNOWN_ANODES = {
    "Cu": 1.54060, "Co": 1.78897, "Mo": 0.70932,
    "Fe": 1.93604, "Cr": 2.28970, "Ag": 0.55941,
}


def quick_check(path: Path) -> Candidate:
    """Check that a file is a valid XRDML and summarise it for the assistant."""
    ds = load_xrdml(path)
    curve = ds.curves[0]
    desc = (f"Diffraction pattern with {len(curve.x)} points, 2θ from "
            f"{fmt_num(curve.x.min(), 2)}° to {fmt_num(curve.x.max(), 2)}°")
    if len(ds.curves) > 1:
        desc += f" ({len(ds.curves)} scans in the file)"
    if ds.extra.get("radiation"):
        desc += f", {ds.extra['radiation']} radiation"
    return Candidate(kind=KIND_XRD, path=path, display_name=path.name, description=desc,
                     recommended=True, loader="xrdml", instrument=ds.instrument,
                     reason="Valid XRDML file: it contains the measured data and the "
                            "instrument settings.")


def load_xrdml(path: Path) -> Dataset:
    """Read a .xrdml file and return a ``Dataset`` ready to plot."""
    path = Path(path)
    if path.is_dir():
        raise UserFacingError(
            "This is a folder",
            f"“{path.name}” is a folder, not a diffraction file.",
            "Open the folder in Finder and select the file ending in .xrdml.")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise UserFacingError(
            "Unreadable XRDML file",
            f"“{path.name}” is not valid XML ({exc}).",
            "The file may be truncated (interrupted copy). Copy it again from the "
            "diffractometer computer.")
    except OSError as exc:
        raise UserFacingError("Cannot read file", f"Cannot read “{path.name}”: {exc}")

    if _local(root.tag) != "xrdMeasurements":
        raise UserFacingError(
            "Not an XRDML file",
            f"“{path.name}” is an XML file but not a PANalytical measurement "
            "(no “xrdMeasurements” element).",
            "Export the measurement as .xrdml from Data Collector.")

    meas = _find(root, "xrdMeasurement")
    if meas is None:
        raise UserFacingError("Empty XRDML file", "The file contains no measurement.")

    ds = Dataset(kind=KIND_XRD, source_path=path, title=path.stem,
                 x_label="2θ (°)", y_label="Intensity (counts)")

    # ------------------------------------------------------------ free text
    comments = {}
    for entry in _children(_child(root, "comment"), "entry"):
        for part in re.split(r"[;\n]", _text(entry)):
            if "=" in part:
                k, v = part.split("=", 1)
                comments[k.strip()] = v.strip()
    system = comments.get("Diffractometer system", "")
    goniometer = comments.get("Goniometer", "")

    # ------------------------------------------------------------ wavelength
    wl = _child(meas, "usedWavelength")
    ka1 = _float(_child(wl, "kAlpha1"))
    ka2 = _float(_child(wl, "kAlpha2"))
    kb = _float(_child(wl, "kBeta"))
    ratio = _float(_child(wl, "ratioKAlpha2KAlpha1"))
    intended = wl.get("intended", "") if wl is not None else ""

    # ------------------------------------------------------------ tube
    inc = _child(meas, "incidentBeamPath")
    tube = _find(inc, "xRayTube")
    anode = _text(_child(tube, "anodeMaterial"))
    if not anode and ka1:
        anode = next((el for el, lam in KNOWN_ANODES.items() if abs(lam - ka1) < 0.01), "")
    tension = _float(_child(tube, "tension"))
    current = _float(_child(tube, "current"))
    focus = _child(tube, "focus")
    focus_type = focus.get("type", "") if focus is not None else ""
    tube_name = tube.get("name", "") if tube is not None else ""

    radiation = f"{anode} Kα" if anode else ""
    ds.extra.update(radiation=radiation, wavelength=ka1, wavelength2=ka2,
                    ka2_ratio=ratio, anode=anode)

    # ------------------------------------------------------------ geometry
    inc_tags = {_local(e.tag).lower() for e in inc.iter()} if inc is not None else set()
    geometry = ("Parallel beam (mirror)" if any("mirror" in t for t in inc_tags)
                else "Bragg-Brentano (focusing)")
    if "Theta/Theta" in goniometer:
        geometry += " — θ/θ"
    elif "Theta/2Theta" in goniometer:
        geometry += " — θ/2θ"
    radius = _float(_child(inc, "radius"))
    div_slit = _find(inc, "divergenceSlit")
    div_height = _float(_child(div_slit, "height")) if div_slit is not None else None

    # ------------------------------------------------------------ detector
    det = _find(_child(meas, "diffractedBeamPath"), "detector")
    det_name = (det.get("name", "") or _text(_child(det, "name"))) if det is not None else ""
    det_mode = _text(_find(det, "mode")) if det is not None else ""

    # ------------------------------------------------------------ sample
    sample = _child(root, "sample")
    sample_id = _text(_child(sample, "id"))
    sample_name = _text(_child(sample, "name"))

    # ------------------------------------------------------------ scans
    scans = _children(meas, "scan")
    if not scans:
        raise UserFacingError("No data", "The XRDML file contains no scan.")

    info: dict = {}
    for idx, scan in enumerate(scans):
        dp = _child(scan, "dataPoints")
        if dp is None:
            continue
        # <counts> (recent versions) or <intensities> (older ones).
        # Careful: an XML element without children is falsy, hence "is None".
        counts_el = _child(dp, "counts")
        if counts_el is None:
            counts_el = _child(dp, "intensities")
        if counts_el is None:
            continue
        try:
            y = np.array(_text(counts_el).split(), dtype=float)
        except ValueError:
            raise UserFacingError("Corrupted data", "The intensities are not numbers.")
        n = len(y)
        if n == 0:
            continue

        att = _child(dp, "beamAttenuationFactors")
        if att is not None:
            try:
                f = np.array(_text(att).split(), dtype=float)
                if len(f) == n and not np.allclose(f, 1.0):
                    y = y * f
                    if idx == 0:
                        ds.warnings.append("Intensities were corrected for the beam "
                                           "attenuation factors.")
            except ValueError:
                pass

        positions = {p.get("axis", ""): p for p in _children(dp, "positions")}
        axis_name = "2Theta" if "2Theta" in positions else None
        if axis_name is None:
            for name, p in positions.items():
                if _child(p, "listPositions") is not None or (
                        _float(_child(p, "startPosition")) != _float(_child(p, "endPosition"))):
                    axis_name = name
                    break
        if axis_name is None:
            raise UserFacingError("Axis not found", "Cannot find the scan axis.")
        pos = positions[axis_name]
        lst = _child(pos, "listPositions")
        if lst is not None:
            x = np.array(_text(lst).split(), dtype=float)
        else:
            x = np.linspace(_float(_child(pos, "startPosition")),
                            _float(_child(pos, "endPosition")), n)
        if len(x) != n:
            x = np.linspace(x[0], x[-1], n)
        if axis_name != "2Theta":
            ds.x_label = f"{axis_name} (°)"
            ds.warnings.append(f"This scan is not in 2θ but in “{axis_name}”.")

        label = path.stem if len(scans) == 1 else f"{path.stem} — scan {idx + 1}"
        ds.curves.append(Curve(x=x, y=y, label=label))

        if not info:
            info = {
                "step": (x[-1] - x[0]) / (n - 1) if n > 1 else None,
                "time": _float(_child(dp, "commonCountingTime")), "n": n,
                "start": x[0], "end": x[-1], "mode": scan.get("mode", ""),
                "axis": scan.get("scanAxis", ""),
                "date": _text(_find(scan, "startTimeStamp")),
                "end_date": _text(_find(scan, "endTimeStamp")),
                "unit": counts_el.get("unit", "counts"),
            }

    if not ds.curves:
        raise UserFacingError("No data", "No usable scan was found in the file.")
    if info.get("unit", "").lower() in ("counts/s", "cps"):
        ds.y_label = "Intensity (counts/s)"

    # ------------------------------------------------------------ instrument
    up = system.upper()
    instrument = system or "PANalytical diffractometer"
    if "XPERT" in up:
        instrument = "PANalytical X'Pert PRO"
    elif "EMPYREAN" in up:
        instrument = "Malvern Panalytical Empyrean"
    elif "AERIS" in up:
        instrument = "Malvern Panalytical Aeris"
    ds.instrument = instrument

    # ------------------------------------------------------------ info panel
    g = ParamGroup("X-ray radiation")
    g.add("Radiation", radiation + (f" ({intended})" if intended else ""),
          "Anode element of the tube and emission line used. Cu Kα is the most common.")
    g.add("Wavelength λ (Kα1)", fmt_num(ka1, 5), unit="Å",
          help="Main X-ray wavelength. It converts a 2θ angle into a d-spacing "
               "(Bragg's law: λ = 2d sin θ).")
    g.add("Wavelength Kα2", fmt_num(ka2, 5), unit="Å",
          help="Second emission line, very close to Kα1: it splits peaks at high angles.")
    g.add("Kα2/Kα1 ratio", fmt_num(ratio, 3), help="Relative intensity of Kα2 (≈ 0.5 for Cu).")
    g.add("Wavelength Kβ", fmt_num(kb, 5), unit="Å",
          help="Kβ line, normally removed by a filter or a monochromator.")
    ds.param_groups.append(g)

    g = ParamGroup("X-ray tube")
    g.add("Anode", anode, "Metal hit by the electrons to produce X-rays.")
    g.add("Voltage", fmt_num(tension, 1), unit="kV", help="Electron acceleration voltage.")
    g.add("Current", fmt_num(current, 1), unit="mA",
          help="Tube current: the higher it is, the stronger the signal.")
    g.add("Focus", focus_type, "Shape of the source spot (Line or Point).")
    g.add("Tube reference", tube_name)
    ds.param_groups.append(g)

    g = ParamGroup("Geometry and detector")
    g.add("Instrument", instrument, "Diffractometer, as written in the file.")
    g.add("Goniometer", goniometer, "Moving arm carrying the source and the detector.")
    g.add("Geometry (inferred)", geometry,
          "Bragg-Brentano: standard geometry for powders. Parallel beam: used with a "
          "mirror (thin films, non-flat samples).")
    g.add("Goniometer radius", fmt_num(radius, 1), unit="mm")
    g.add("Divergence slit", fmt_num(div_height, 4), unit="mm",
          help="Opening that limits the width of the incident beam.")
    g.add("Detector", det_name, "Detector counting the diffracted photons.")
    g.add("Detector mode", det_mode)
    ds.param_groups.append(g)

    g = ParamGroup("Scan")
    g.add("Scan axis", info.get("axis"), "Gonio = coupled 2θ/θ (standard case).")
    g.add("Mode", info.get("mode"),
          "Continuous: the detector moves continuously. Pre-set time: step by step.")
    g.add("Start", fmt_num(info.get("start"), 3), unit="° 2θ")
    g.add("End", fmt_num(info.get("end"), 3), unit="° 2θ")
    g.add("Step size", fmt_num(info.get("step"), 5), unit="°",
          help="Angular distance between two consecutive points.")
    g.add("Counting time per step", fmt_num(info.get("time"), 3), unit="s",
          help="Acquisition time per point. With a strip detector (X'Celerator, PIXcel) "
               "it is an “effective” time: the real scan is much shorter.")
    g.add("Number of points", info.get("n"))
    duration = _duration_from_stamps(info.get("date"), info.get("end_date"))
    if duration is not None:
        g.add("Scan duration", _fmt_duration(duration),
              "Computed from the recorded start and end times.")
    g.add("Date", (info.get("date") or "").replace("T", " ")[:19])
    ds.param_groups.append(g)

    g = ParamGroup("Sample")
    g.add("Identifier", sample_id)
    g.add("Name", sample_name)
    g.add("File", path.name)
    ds.param_groups.append(g)
    return ds


def _duration_from_stamps(start: Optional[str], end: Optional[str]) -> Optional[float]:
    try:
        d = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
        return d if d > 0 else None
    except (TypeError, ValueError):
        return None


def _fmt_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h} h {m:02d} min"
    return f"{m} min {s:02d} s" if m else f"{s} s"


def is_xrdml_content(path: Path) -> bool:
    """True if a file (even badly named) contains XRDML."""
    try:
        with open(path, "rb") as fh:
            return "xrdMeasurements" in fh.read(2048).decode("utf-8", errors="ignore")
    except OSError:
        return False

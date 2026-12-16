"""
Automatic detection of the data type and unified loading.

Used by the open assistant ("I don't know" option), drag and drop, Open Recent
and saved sessions. Detection looks at the content, not only the extension:
a badly named file is still recognised (PANalytical XML, CIF tags...).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import cif_parser, xrd_text_parser, xrdml_parser
from .base import (KIND_CIF, KIND_LABELS, KIND_XRD, Analysis, Candidate, Dataset,
                   UserFacingError)


def guess_kind(path: Path, expected_kind: Optional[str] = None) -> Optional[str]:
    """Guess the data type of a file without reading everything (None if unknown)."""
    path = Path(path)
    if path.is_dir():
        return None
    ext = path.suffix.lower()
    if ext == ".xrdml" or xrdml_parser.is_xrdml_content(path):
        return KIND_XRD
    if ext == ".cif" or cif_parser.is_cif_content(path):
        return KIND_CIF
    if ext in xrd_text_parser.XRD_TEXT_EXTENSIONS:
        return KIND_XRD
    return None


def analyze_path(path: Path, expected_kind: Optional[str] = None) -> Analysis:
    """Analyse a path and return the candidates to open, with explanations."""
    path = Path(path)
    res = Analysis(selected_path=path)
    if path.is_dir():
        res.error = UserFacingError(
            "This is a folder",
            f"“{path.name}” is a folder. This application opens individual files.",
            "Open the folder in Finder and choose the .xrdml, .xy or .cif file inside it.")
        return res
    kind = guess_kind(path, expected_kind)
    if kind is None:
        res.error = UserFacingError(
            "Unrecognised file type",
            f"“{path.name}” is neither a diffraction file (.xrdml, .xy) nor a structure "
            "file (.cif).",
            "Accepted formats: .xrdml, .xy, .xye, .dat, .txt, .csv (X-ray diffraction) and "
            ".cif (crystal structure).")
        return res
    if expected_kind and kind != expected_kind:
        res.messages.append((
            "warn",
            f"You chose “{KIND_LABELS[expected_kind]}”, but this file looks like a "
            f"“{KIND_LABELS[kind]}” file. It will be opened as such; go back to step 1 if "
            "this is not what you wanted."))

    try:
        if kind == KIND_XRD:
            checker = (xrdml_parser.quick_check if path.suffix.lower() == ".xrdml"
                       or xrdml_parser.is_xrdml_content(path) else xrd_text_parser.quick_check)
        else:
            checker = cif_parser.quick_check
        cand = checker(path)
        res.messages.insert(0, ("ok", f"File detected: {cand.display_name} — {cand.description}"))
        res.candidates.append(cand)
    except UserFacingError as exc:
        res.error = exc
    except Exception as exc:
        res.error = UserFacingError("Cannot read file",
                                    f"Unexpected error while reading “{path.name}”: {exc}")
    return res


def load_candidate(c: Candidate) -> Dataset:
    """Actually load a candidate's data."""
    if c.kind == KIND_XRD:
        if c.loader == "xrd_text":
            return xrd_text_parser.load_xrd_text(c.path)
        return xrdml_parser.load_xrdml(c.path)
    if c.kind == KIND_CIF:
        return cif_parser.load_cif(c.path)
    raise UserFacingError("Unknown type", f"Unknown data type: {c.kind}")

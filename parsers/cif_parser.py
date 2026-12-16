"""
Reader for CIF files (Crystallographic Information File).

A CIF describes a crystal structure:
  * the **unit cell**: lengths a, b, c (Å) and angles α, β, γ (°);
  * the **space group** (set of symmetry operations);
  * the **atoms of the asymmetric unit** in fractional coordinates.

Applying the symmetry operations to the asymmetric unit gives ALL atoms of
the cell, which are drawn in 3D and used to simulate the powder pattern.

Library: **gemmi** (fast, light). Without gemmi, a minimal fallback reader
gets the cell and the atoms but does not apply symmetry (the user is warned).
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np

from .base import (KIND_CIF, Atom, Candidate, CrystalStructure, Dataset,
                   ParamGroup, UserFacingError, fmt_num)

try:
    import gemmi   # type: ignore
except ImportError:   # pragma: no cover
    gemmi = None


def orthogonalization_matrix(a, b, c, alpha, beta, gamma) -> np.ndarray:
    """Matrix M such that r_cartesian = M · r_fractional (a along x, b in the xy plane)."""
    al, be, ga = np.radians([alpha, beta, gamma])
    ca, cb, cg, sg = np.cos(al), np.cos(be), np.cos(ga), np.sin(ga)
    v = np.sqrt(max(1 - ca**2 - cb**2 - cg**2 + 2 * ca * cb * cg, 1e-12))
    return np.array([[a, b * cg, c * cb],
                     [0, b * sg, c * (ca - cb * cg) / sg],
                     [0, 0, c * v / sg]])


_SYSTEMS = {"triclinic": "Triclinic", "monoclinic": "Monoclinic",
            "orthorhombic": "Orthorhombic", "tetragonal": "Tetragonal",
            "trigonal": "Trigonal", "hexagonal": "Hexagonal", "cubic": "Cubic"}


def _system_from_number(n: int) -> str:
    for limit, name in ((2, "triclinic"), (15, "monoclinic"), (74, "orthorhombic"),
                        (142, "tetragonal"), (167, "trigonal"), (194, "hexagonal"),
                        (230, "cubic")):
        if n <= limit:
            return _SYSTEMS[name]
    return ""


def quick_check(path: Path) -> Candidate:
    ds = load_cif(path)
    s = ds.structure
    desc = (f"Structure {s.formula or ''} — space group {s.space_group or '?'}, "
            f"a = {fmt_num(s.a, 3)} Å, b = {fmt_num(s.b, 3)} Å, c = {fmt_num(s.c, 3)} Å, "
            f"{len(s.asym_atoms)} atom(s) in the asymmetric unit. Its powder pattern will "
            "be simulated and overlaid on your diffraction patterns.")
    return Candidate(kind=KIND_CIF, path=path, display_name=path.name, description=desc,
                     recommended=True, loader="cif",
                     reason="Valid CIF file: unit cell and atomic positions found.")


def load_cif(path: Path) -> Dataset:
    path = Path(path)
    if path.is_dir():
        raise UserFacingError("This is a folder", f"“{path.name}” is a folder, not a .cif file.")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise UserFacingError("Cannot read file", f"“{path.name}”: {exc}")
    if "_cell_length_a" not in text:
        raise UserFacingError(
            "No unit cell in this CIF",
            f"“{path.name}” has no unit cell parameters (_cell_length_a...).",
            "It may be a macromolecular CIF (mmCIF/PDB) or an incomplete file. Download "
            "the crystal structure CIF (ICSD, COD, Materials Project...).")

    st = _load_with_gemmi(text, path) if gemmi is not None else _load_fallback(text)
    ds = Dataset(kind=KIND_CIF, source_path=path, title=path.stem,
                 instrument="Crystallographic file")
    ds.structure = st
    if not st.symmetry_applied:
        ds.warnings.append("The “gemmi” library is not installed: only the asymmetric unit "
                           "is shown and the simulated pattern is wrong. Install it: "
                           "pip install gemmi")

    g = ParamGroup("Composition")
    g.add("Formula", st.formula, "Chemical formula declared in the file.")
    g.add("Z", st.z, "Number of formula units per cell.")
    g.add("Atoms (asymmetric unit)", len(st.asym_atoms),
          "Independent atoms: all others follow by symmetry.")
    g.add("Atoms in the cell", len(st.cell_atoms))
    if gemmi is not None and st.cell_atoms:
        try:
            mass = sum(gemmi.Element(a.element).weight * a.occupancy for a in st.cell_atoms)
            g.add("Calculated density", fmt_num(mass * 1.66054 / st.volume, 3), unit="g/cm³",
                  help="Computed from the cell content.")
        except Exception:
            pass
    ds.param_groups.append(g)

    g = ParamGroup("Symmetry")
    g.add("Space group", st.space_group,
          "Hermann-Mauguin symbol of the crystal symmetry (e.g. Fm-3m, P21/c).")
    g.add("Number (International Tables)", st.space_group_number,
          "Space group number, 1 to 230.")
    g.add("Crystal system", st.crystal_system,
          "Shape family of the cell: cubic, hexagonal, monoclinic...")
    ds.param_groups.append(g)

    g = ParamGroup("Unit cell")
    g.add("a", fmt_num(st.a, 4), unit="Å", help="Length of the first cell edge.")
    g.add("b", fmt_num(st.b, 4), unit="Å")
    g.add("c", fmt_num(st.c, 4), unit="Å")
    g.add("α (between b and c)", fmt_num(st.alpha, 3), unit="°")
    g.add("β (between a and c)", fmt_num(st.beta, 3), unit="°")
    g.add("γ (between a and b)", fmt_num(st.gamma, 3), unit="°")
    g.add("Volume", fmt_num(st.volume, 3), unit="Å³")
    ds.param_groups.append(g)
    return ds


def _load_with_gemmi(text: str, path: Path) -> CrystalStructure:
    try:
        doc = gemmi.cif.read_string(text)
        block = next((b for b in doc if b.find_value("_cell_length_a")), doc.sole_block())
        st = gemmi.make_small_structure_from_block(block)
    except Exception as exc:
        raise UserFacingError("Unreadable CIF file",
                              f"“{path.name}” has a CIF syntax error: {exc}",
                              "Open it in a text editor to check that it is not truncated.")
    cell = st.cell
    M = orthogonalization_matrix(cell.a, cell.b, cell.c, cell.alpha, cell.beta, cell.gamma)

    sg = getattr(st, "spacegroup", None)   # gemmi ≥ 0.7
    if sg is None and hasattr(st, "find_spacegroup"):
        try:
            sg = st.find_spacegroup()
        except Exception:
            sg = None
    number = sg.number if sg else None

    def clean(v):
        return gemmi.cif.as_string(v) if v else ""

    formula = (clean(block.find_value("_chemical_formula_sum"))
               or clean(block.find_value("_chemical_formula_structural")))

    def to_atom(site) -> Atom:
        f = (site.fract.x % 1.0, site.fract.y % 1.0, site.fract.z % 1.0)
        el = site.element.name if site.element.name != "X" else re.sub(r"[^A-Za-z].*", "", site.label)
        b_iso = 8 * math.pi**2 * site.u_iso if site.u_iso > 0 else 0.0
        return Atom(site.label, el, f, tuple(M @ np.array(f)), site.occ, b_iso)

    asym = [to_atom(s) for s in st.sites]
    return CrystalStructure(
        a=cell.a, b=cell.b, c=cell.c, alpha=cell.alpha, beta=cell.beta, gamma=cell.gamma,
        volume=cell.volume, space_group=(sg.hm if sg else "") or st.spacegroup_hm,
        space_group_number=number,
        crystal_system=(_SYSTEMS.get(sg.crystal_system_str(), "") if sg else "")
        or (_system_from_number(number) if number else ""),
        formula=formula, z=clean(block.find_value("_cell_formula_units_Z")), orth_matrix=M,
        asym_atoms=asym, cell_atoms=[to_atom(s) for s in st.get_all_unit_cell_sites()],
        symmetry_applied=True, has_displacement=any(a.b_iso > 0 for a in asym))


# ---------------------------------------------------------------------------
# Fallback reader (no gemmi)
# ---------------------------------------------------------------------------
def _num(value: str) -> float:
    """'5.4307(2)' → 5.4307 (standard uncertainty removed)."""
    return float(re.sub(r"\(.*?\)", "", value))


def _load_fallback(text: str) -> CrystalStructure:
    def tag(name):
        m = re.search(rf"^\s*{re.escape(name)}\s+(.+)$", text, re.M)
        return m.group(1).strip().strip("'\"") if m else ""

    try:
        a, b, c = (_num(tag(f"_cell_length_{k}")) for k in "abc")
        al, be, ga = (_num(tag(f"_cell_angle_{k}")) for k in ("alpha", "beta", "gamma"))
    except ValueError:
        raise UserFacingError("Incomplete cell", "The six cell parameters could not be read.")
    M = orthogonalization_matrix(a, b, c, al, be, ga)
    atoms: list[Atom] = []
    pattern = r"loop_\s*\n((?:\s*_atom_site_\S+\s*\n)+)(.*?)(?=\n\s*(?:loop_|_|data_|#)|\Z)"
    for loop in re.finditer(pattern, text, re.S):
        headers = loop.group(1).split()
        if "_atom_site_fract_x" not in headers:
            continue
        ix, iy, iz = (headers.index(f"_atom_site_fract_{k}") for k in "xyz")
        il = headers.index("_atom_site_label") if "_atom_site_label" in headers else 0
        it = headers.index("_atom_site_type_symbol") if "_atom_site_type_symbol" in headers else None
        io = headers.index("_atom_site_occupancy") if "_atom_site_occupancy" in headers else None
        for row in loop.group(2).strip().splitlines():
            t = row.split()
            if len(t) < len(headers):
                continue
            try:
                f = (_num(t[ix]) % 1, _num(t[iy]) % 1, _num(t[iz]) % 1)
            except ValueError:
                continue
            el = re.sub(r"[^A-Za-z].*", "", t[it] if it is not None else t[il])
            occ = _num(t[io]) if io is not None and t[io] not in ("?", ".") else 1.0
            atoms.append(Atom(t[il], el.capitalize(), f, tuple(M @ np.array(f)), occ))
    number = tag("_space_group_IT_number") or tag("_symmetry_Int_Tables_number")
    n = int(number) if number.isdigit() else None
    return CrystalStructure(
        a=a, b=b, c=c, alpha=al, beta=be, gamma=ga, volume=float(abs(np.linalg.det(M))),
        space_group=tag("_space_group_name_H-M_alt") or tag("_symmetry_space_group_name_H-M"),
        space_group_number=n, crystal_system=_system_from_number(n) if n else "",
        formula=tag("_chemical_formula_sum"), z=tag("_cell_formula_units_Z"),
        orth_matrix=M, asym_atoms=atoms, cell_atoms=list(atoms), symmetry_applied=False)


def is_cif_content(path: Path) -> bool:
    try:
        head = Path(path).read_text(encoding="utf-8", errors="ignore")[:20000]
        return "data_" in head and "_cell_length_a" in head
    except OSError:
        return False

"""
Creates EXAMPLE files to try the application without real data.

    python tools/make_examples.py            → creates the "examples/" folder

  examples/
  ├── silicon.xrdml                 simulated silicon pattern (Cu Kα)
  ├── quartz.xrdml                  second pattern (for overlays)
  ├── Si.cif, quartz.cif, NaCl.cif  structures (their patterns are simulated on opening)
  └── NaCl.xy                       two-column text pattern (2θ, intensity), no wavelength

The data are synthetic: they do not come from any real measurement.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent.parent / "examples"


def _pseudo_voigt(x, x0, fwhm, amp):
    g = np.exp(-4 * np.log(2) * (x - x0) ** 2 / fwhm**2)
    l = 1 / (1 + 4 * (x - x0) ** 2 / fwhm**2)
    return amp * (0.5 * g + 0.5 * l)


def make_xrdml(path: Path, peaks, sample: str, seed: int) -> None:
    rng = np.random.default_rng(seed)
    x = np.arange(10, 80.0001, 0.0131303)
    y = 120 + 30 * np.exp(-x / 25)
    for pos, amp in peaks:
        y += _pseudo_voigt(x, pos, 0.08 + pos / 1500, amp)
        y += _pseudo_voigt(x, pos + 0.0025 * pos, 0.08 + pos / 1500, amp / 2)   # Kα2
    y = rng.poisson(y)
    counts = " ".join(str(int(v)) for v in y)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<xrdMeasurements xmlns="http://www.xrdml.com/XRDMeasurement/1.5" status="Completed">
  <comment>
    <entry>Configuration=Reflection-Transmission Spinner, Owner=User-1, Creation date=01/01/2020</entry>
    <entry>Goniometer=PW3050/60 (Theta/Theta); Minimum step size 2Theta:0.0001; Minimum step size Omega:0.0001</entry>
    <entry>Diffractometer system=XPERT-PRO</entry>
  </comment>
  <sample type="To be analyzed"><id>{sample}-01</id><name>{sample}</name></sample>
  <xrdMeasurement measurementType="Scan" status="Completed" sampleMode="Reflection">
    <usedWavelength intended="K-Alpha 1">
      <kAlpha1 unit="Angstrom">1.5405980</kAlpha1>
      <kAlpha2 unit="Angstrom">1.5444260</kAlpha2>
      <kBeta unit="Angstrom">1.3922500</kBeta>
      <ratioKAlpha2KAlpha1>0.5000</ratioKAlpha2KAlpha1>
    </usedWavelength>
    <incidentBeamPath>
      <radius unit="mm">240.00</radius>
      <xRayTube id="1" name="Cu LFF">
        <tension unit="kV">45</tension>
        <current unit="mA">40</current>
        <anodeMaterial>Cu</anodeMaterial>
        <focus type="Line"><length unit="mm">12.0</length><width unit="mm">0.4</width><takeOffAngle unit="deg">6.0</takeOffAngle></focus>
      </xRayTube>
      <divergenceSlit xsi:type="fixedDivergenceSlitType" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><height unit="mm">0.4354</height></divergenceSlit>
    </incidentBeamPath>
    <diffractedBeamPath>
      <radius unit="mm">240.00</radius>
      <detector name="X'Celerator" xsi:type="detectorType" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><mode>Scanning</mode></detector>
    </diffractedBeamPath>
    <scan appendNumber="0" mode="Continuous" scanAxis="Gonio" status="Completed">
      <header><startTimeStamp>2026-03-10T14:21:05+01:00</startTimeStamp><endTimeStamp>2026-03-10T14:52:41+01:00</endTimeStamp></header>
      <dataPoints>
        <positions axis="2Theta" unit="deg"><startPosition>{x[0]:.6f}</startPosition><endPosition>{x[-1]:.6f}</endPosition></positions>
        <positions axis="Omega" unit="deg"><startPosition>5.0</startPosition><endPosition>40.0</endPosition></positions>
        <commonCountingTime unit="seconds">39.780</commonCountingTime>
        <counts unit="counts">{counts}</counts>
      </dataPoints>
    </scan>
  </xrdMeasurement>
</xrdMeasurements>
"""
    path.write_text(xml, encoding="utf-8")


CIF_HEADER = """data_{name}
_chemical_name_common             '{common}'
_chemical_formula_sum             '{formula}'
_cell_length_a                    {a}
_cell_length_b                    {b}
_cell_length_c                    {c}
_cell_angle_alpha                 {al}
_cell_angle_beta                  {be}
_cell_angle_gamma                 {ga}
_cell_formula_units_Z             {z}
_space_group_name_H-M_alt         '{sg}'
_space_group_IT_number            {num}
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_U_iso_or_equiv
"""

CIFS = {
    "NaCl": (dict(name="NaCl", common="Halite (sodium chloride)", formula="Cl Na",
                  a="5.6402(1)", b="5.6402(1)", c="5.6402(1)", al=90, be=90, ga=90, z=4,
                  sg="F m -3 m", num=225),
             ["Na1 Na 0.0 0.0 0.0 1.0 0.0155", "Cl1 Cl 0.5 0.5 0.5 1.0 0.0127"]),
    # Diamond structure written in F-43m with two Si sites (avoids origin-choice issues)
    "Si": (dict(name="Si", common="Silicon", formula="Si", a="5.4309", b="5.4309", c="5.4309",
                al=90, be=90, ga=90, z=8, sg="F -4 3 m", num=216),
           ["Si1 Si 0.0 0.0 0.0 1.0 0.0059", "Si2 Si 0.25 0.25 0.25 1.0 0.0059"]),
    "quartz": (dict(name="quartz", common="alpha-Quartz", formula="O2 Si", a="4.9134",
                    b="4.9134", c="5.4052", al=90, be=90, ga=120, z=3, sg="P 31 2 1", num=152),
               ["Si1 Si 0.4697 0.0 0.333333 1.0 0.0066",
                "O1 O 0.4135 0.2669 0.1191 1.0 0.0136"]),
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    make_xrdml(OUT / "silicon.xrdml",
               [(28.44, 9000), (47.30, 5500), (56.12, 3200), (69.13, 800), (76.38, 1200)],
               "Silicon", 1)
    make_xrdml(OUT / "quartz.xrdml",
               [(20.86, 2200), (26.64, 9500), (36.54, 800), (39.46, 700), (40.29, 400),
                (42.45, 600), (45.79, 400), (50.14, 1300), (54.87, 450), (59.96, 800),
                (67.74, 600), (68.14, 700)], "Quartz", 2)
    for name, (head, atoms) in CIFS.items():
        (OUT / f"{name}.cif").write_text(CIF_HEADER.format(**head) + "\n".join(atoms) + "\n",
                                         encoding="utf-8")

    # A two-column .xy file (as exported by many programs), NaCl with Cu Kα
    rng = np.random.default_rng(5)
    x = np.arange(10, 80.0001, 0.02)
    y = 80 + sum(_pseudo_voigt(x, pos, 0.12, amp) for pos, amp in
                 ((27.33, 1300), (31.69, 10000), (45.45, 5500), (53.87, 300), (56.48, 1500),
                  (66.24, 600), (73.07, 150), (75.30, 1100)))
    y = rng.poisson(y)
    (OUT / "NaCl.xy").write_text("\n".join(f"{a:.4f} {b}" for a, b in zip(x, y)) + "\n",
                                 encoding="utf-8")
    print(f"Examples created in: {OUT}")


if __name__ == "__main__":
    main()

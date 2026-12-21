# XRD Viewer — User Manual

XRD Viewer displays and compares powder X-ray diffraction patterns and simulates the powder
pattern of crystal structures read from CIF files. This manual describes every window, menu and
setting. Installation is covered in [INSTALLATION.md](INSTALLATION.md).

Keyboard shortcuts are written for macOS (⌘ Command, ⇧ Shift, ⌥ Option, ⌃ Control). On Windows
and Linux, use **Ctrl** for ⌘ and **Alt** for ⌥.

## Contents

1. [Overview](#1-overview)
2. [Opening files](#2-opening-files)
3. [The main window](#3-the-main-window)
4. [The Patterns list](#4-the-patterns-list)
5. [Working with the plot](#5-working-with-the-plot)
6. [The Inspector](#6-the-inspector)
7. [Comparing patterns](#7-comparing-patterns)
8. [Simulated powder patterns from CIF](#8-simulated-powder-patterns-from-cif)
9. [Peak search and phase matching](#9-peak-search-and-phase-matching)
10. [Crystal structures](#10-crystal-structures)
11. [Exporting and printing](#11-exporting-and-printing)
12. [Sessions](#12-sessions)
13. [Menu reference](#13-menu-reference)
14. [Keyboard shortcuts](#14-keyboard-shortcuts)
15. [Supported file formats](#15-supported-file-formats)
16. [Troubleshooting and FAQ](#16-troubleshooting-and-faq)
17. [Glossary](#17-glossary)

---

## 1. Overview

What XRD Viewer does:

| Task | How |
|---|---|
| Look at a diffractogram and its instrument settings | open a `.xrdml` or `.xy` file |
| Compare several measurements | open several files; overlay, stack or normalise them |
| Check which phase is in a sample | open the CIF of the candidate phase: its simulated pattern is overlaid on the measurement |
| Get peak positions, d-spacings, widths | **Pattern ▸ Find Peaks…** |
| Make a figure for a report | **File ▸ Export Graphics…** |
| Send data to another program | **File ▸ Export Diffraction ▸ … as XY** |

The application never modifies your data files.

---

## 2. Opening files

### 2.1 The guided assistant

Click **Open a measurement (guided assistant)** on the welcome screen, the **Add** button of the
toolbar, or **File ▸ Open…** (⌘O). The assistant has three steps.

**Step 1 — Measurement type.** Click one card:

![Step 1](images/assistant_step1.png)

- **X-ray diffraction** — a `.xrdml` file from a PANalytical / Malvern Panalytical
  diffractometer, or a two-column text file (`.xy`, `.xye`, `.dat`, `.txt`, `.csv`);
- **Crystal structure** — a `.cif` file;
- **I don't know** — choose any file; the application recognises its type.

**Step 2 — File selection.** A box explains where such files usually come from. Click the blue
button to choose the file. The application reads it immediately and reports what it found:

![Step 2](images/assistant_step2.png)

- ✅ the file is valid, with a summary (number of points and 2θ range, or cell and space group);
- ⚠️ something to know (for example, you chose "X-ray diffraction" but the file is a CIF: it is
  opened as what it really is);
- ❌ the file cannot be opened, with the reason and a 💡 hint to fix it.

Click **Where are my files? (show help)** to show the explanations again.

**Step 3 — Check.** A summary lists the type, file, location, instrument detected and content.

![Step 3](images/assistant_step3.png)

If patterns are already displayed, choose:

- **Overlay** on the patterns already displayed (to compare), or
- **Replace** the patterns already displayed.

Click **Open and display**.

### 2.2 Drag and drop

Drop one or several files onto the window. Unambiguous files open directly; if something needs
your attention, the assistant opens at step 2. Dropping a `.mvsession` file reopens a saved
session. Folders are not accepted: open the files inside them.

### 2.3 Other ways

- **File ▸ Open Recent ▸** — the last ten files (**Clear Menu** empties the list).
- **File ▸ Add New Pattern ▸ Experimental Pattern… / Simulated Pattern from CIF…** — start the
  assistant directly at step 2.
- From a terminal: `python main.py file.xrdml` or `python main.py session.mvsession`.
- **Try with the example files** on the welcome screen opens the assistant in the `examples`
  folder (silicon and quartz patterns, Si, quartz and NaCl structures, a NaCl `.xy` file).

### 2.4 Wavelength of text files

`.xy` and other text files do not store the wavelength. Cu Kα1 (1.5406 Å) is assumed, and a
warning is shown in the Info tab. If the file has a header line such as `# wavelength = 0.7093`,
that value is used. To change it: select the pattern, then **Pattern ▸ Set Wavelength…** or
**Inspector ▸ Parameters ▸ Processing ▸ Wavelength**. The wavelength matters for d-spacings,
unit conversion and phase matching.

---

## 3. The main window

![Main window](images/main_overlay.png)

| Area | Content |
|---|---|
| **Toolbar** (top) | Patterns · Add · Cursor · Ruler · Labels · Zoom − / + · Autoscale · Stack · Film · Log · Peaks · Export · Updates · Inspector |
| **Patterns** (left) | list of patterns and structures, with check boxes |
| **Tabs** (centre) | **Diffraction** (the plot) and **Structure** (when a CIF is open) |
| **Inspector** (right) | Format, Parameters and Info tabs |
| **Peak List** (bottom, optional) | peaks or reflections of the selected pattern |
| **Status bar** (bottom) | messages, file name, type, instrument, cursor position |

Toolbar buttons:

| Button | Action |
|---|---|
| **Patterns** | show / hide the Patterns list |
| **Add** | open the assistant; the small arrow offers Open…, Experimental Pattern…, Simulated Pattern from CIF… |
| **Cursor** | click a curve to read its values (default tool) |
| **Ruler** | measure a distance along X |
| **Labels** | show / hide the peak labels of the selected pattern (⌘T) |
| **Zoom −** / **Zoom +** | horizontal zoom out / in (⌘− / ⌘+) |
| **Autoscale** | back to the full view, or to the Plot Range if one is set (⌘0) |
| **Stack** | stack the patterns vertically |
| **Film** | film strip under the plot |
| **Log** | logarithmic intensity axis |
| **Peaks** | Find Peaks… on the selected measured pattern |
| **Export** | Export Graphics… (⌘E) |
| **Updates** | check whether a newer version is available |
| **Inspector** | show / hide the Inspector |

Panels can be closed, reopened (**View ▸ Layout ▸**), and moved or detached by dragging their
title bar.

---

## 4. The Patterns list

The list has two groups:

- **Diffraction** — every curve: measured patterns and simulated patterns (marked
  *(simulated)*). The coloured square is the curve colour (striped for a dashed line).
- **Structures** — the CIF files, with their space group.

**The list mirrors the plot: the top of the list is the top of the stack and of the legend.**

| Action | How |
|---|---|
| Show / hide a pattern | tick / untick its box |
| Select a pattern (for the Inspector, Peak List, Pattern menu) | click it |
| Select several patterns | ⌘-click (one by one) or ⇧-click (a range) |
| Move up / down | **Pattern ▸ Bring Forward (Move Up)** ⌘] / **Send Backward (Move Down)** ⌘[, or right-click |
| Move to top / bottom | **Bring to Front** ⇧⌘] / **Send to Back** ⇧⌘[ |
| Rename | right-click ▸ Rename…, or **Pattern ▸ Rename…** |
| Remove from the display | select ▸ **Remove** button, ⌘⌫ or right-click ▸ Remove (files are never deleted) |
| Show a structure | click it in *Structures* (opens the Structure tab) |

Right-click a pattern for: Move Up / Down, Line Style, Line Width, Apply Line Style to All
Patterns, Rename, Colour, Show Labels, Find Peaks, Scale X Values, Export, Visualize Crystal
Structure, Remove. Right-click a structure for: Simulate Powder Pattern (if its simulation was
removed), Cell Coordinates (XYZ), Copy of the CIF File, Remove.

Removing a simulated pattern keeps its structure; removing a structure also removes its simulated
pattern.

---

## 5. Working with the plot

### 5.1 Navigation

| Mouse / key | Effect |
|---|---|
| Scroll wheel / two-finger scroll | zoom, centred on the pointer |
| Drag with the left button | pan |
| Right-click | pyqtgraph menu: zoom on X only or Y only, export, mouse mode |
| ⌘0 or **Autoscale** | full view: from the start to the end of the scans, or the Plot Range if one is set |
| ⌘+ / ⌘− | horizontal zoom in / out around the centre |
| ⌘L — **View ▸ Plot Range…** | type exact limits. They are kept by Stack and Autoscale, and saved in sessions, until you click **Whole Scan** in the same dialog or change the X axis unit. The intensity axis adjusts to the displayed area unless you untick the automatic option |
| ⌘G — **Pattern ▸ Go to Peak…** | centre the view on a position (e.g. `28.44`) or a reflection (`1 1 1`, `111`, `(2 0 0)`) |

### 5.2 Reading values (Cursor tool)

With **Cursor** active, click on or near a curve. A marker and a box show:

- the pattern name;
- 2θ, **d-spacing** (Bragg's law with the pattern's wavelength) and **Q = 2π/d**;
- the intensity;
- for a simulated pattern: the **hkl**, multiplicity and relative intensity of the nearest
  reflection.

The same text appears in the status bar. Clicking a curve also selects its pattern. The
pointer position is always shown at the right of the status bar.

### 5.3 Measuring (Ruler tool)

With **Ruler** active, a blue band appears. Drag the band or its edges: the line under the plot
shows the start, end and width (Δ2θ) and, in 2θ, the d-spacing at both edges. Click **Cursor**
to leave the ruler.

### 5.4 X-axis units

**Radiation ▸ 2θ / d / 1/d / 2π/d** changes the X axis:

| Unit | Meaning |
|---|---|
| 2θ (°) | diffraction angle (default) |
| d (Å) | interplanar spacing, λ / (2 sin θ) |
| 1/d (Å⁻¹) | inverse spacing |
| 2π/d = Q (Å⁻¹) | scattering vector |

Each pattern is converted with **its own wavelength**, so measurements made with different anodes
(Cu, Co, Mo…) can be compared directly in d or Q.

---

## 6. The Inspector

The Inspector edits the **selected** pattern and the plot. Sections can be folded by clicking
their title.

### 6.1 Format tab

**Text**

| Setting | Effect |
|---|---|
| Legend | show / hide the legend |
| Plot title + Title | show a title above the plot |
| Axes size, Colour | font size and colour of axes, tick labels and title |
| Legend size, corner | legend font size and position (Top right, Top left, Bottom right, Bottom left); the legend can also be dragged with the mouse |
| Reset | default fonts and colours |

**Plot** (selected pattern — or all selected patterns, see [4](#4-the-patterns-list))

| Setting | Effect |
|---|---|
| Colour / Reset colour | curve colour / back to its original colour |
| Line style, Width | Solid, Dashed, Dotted, Dash-dot, None; thickness in points |
| Marker style, Size | None, Circle, Square, Triangle, Diamond, Cross, Plus |
| Opacity | 5–100 % |
| Apply line style to all patterns | copies line style, width, markers and opacity to every pattern; colours are kept |

**Peak labels**

| Setting | Effect |
|---|---|
| Show labels on the selected pattern | labels on simulated reflections or on found peaks |
| Threshold | only peaks stronger than this % of the strongest are labelled |
| Label size, Bold | size of the labels (also used in exported graphics) |
| Content | any combination of hkl, d-spacing, x-value, relative intensity, phase name |
| Hide overlapping labels | weaker labels are hidden when they would overlap (updated when zooming) |
| Reflection markers | tick marks under each simulated pattern at every reflection position |

**Position & scale** (selected pattern)

| Setting | Effect |
|---|---|
| X offset | shift along 2θ — zero-shift or sample-displacement correction |
| Y offset | vertical shift, in % of the strongest displayed intensity |
| Y scale | multiply the intensities |
| Reset | removes the three corrections |

**Graph options**

| Setting | Effect |
|---|---|
| Background | plot background colour |
| Gridlines | None, Light, Strong |
| Stacked + Gap | stack the patterns, with a gap in % of the strongest intensity |
| Normalised | every pattern scaled to a maximum of 1 |
| Logarithmic Y | log intensity axis (shows weak peaks) |
| Film strip | grey bands under the plot, like a Debye-Scherrer film |

### 6.2 Parameters tab

![Parameters tab](images/inspector_parameters.png)

The first five sections control **all simulated patterns** (see [8](#8-simulated-powder-patterns-from-cif)).

| Section | Settings |
|---|---|
| Instrument (simulation) | Radiation (X-rays, Neutrons, Electrons); Wavelength with presets (Cu, Co, Fe, Cr, Mo, Ag Kα); Kα2 doublet; *Follow loaded patterns* (copy λ and 2θ range from the measured patterns) |
| Peak profile | Gaussian, Lorentzian or Pseudo-Voigt; Eta (Lorentzian fraction of the pseudo-Voigt); Peak width (instrumental FWHM, ° 2θ) |
| Particle size & strain | crystallite size (nm, Scherrer broadening; *off* = none); iso strain (%) |
| Temperature | use the displacement parameters (Uiso/Biso) of the CIF; B used when the CIF has none |
| Range | 2θ min, 2θ max, step, minimum relative intensity of the reflections kept |

The last section acts on the **selected measured pattern**:

| Processing | Effect |
|---|---|
| Wavelength | wavelength of this pattern (for `.xy` files) |
| Smoothing | Savitzky-Golay smoothing radius, in points (*off* = none) |
| Background: Show / Subtract | estimates the background (SNIP algorithm), draws it as a dashed line, or subtracts it |
| Window | width of the background estimator, about the width of the broadest hump (° 2θ) |
| Find Peaks… | peak search (see [9](#9-peak-search-and-phase-matching)) |

### 6.3 Info tab

Metadata read from the file, grouped by topic: X-ray radiation (anode, Kα1/Kα2/Kβ wavelengths),
X-ray tube (voltage, current, focus), geometry and detector, scan (axis, mode, range, step,
counting time, number of points, duration, date), sample. For a CIF: composition, calculated
density, symmetry, unit cell. Hover a line marked ⓘ for an explanation. **Copy** puts everything
on the clipboard (tab-separated, ready for Excel or a lab notebook).

---

## 7. Comparing patterns

- **Overlay** — open several files; each pattern gets its own colour from a colour-blind-safe
  palette. A colour stays attached to its pattern even when others are added or removed.
- **Stack** — toolbar **Stack**, **View ▸ Stacked** (⇧⌘K); back with **View ▸ Collapsed** (⌥⌘K).
  The order is that of the Patterns list (top of the list = top of the stack). Adjust the gap in
  **Format ▸ Graph options**, and individual positions with **Y offset**.
- **Normalise** — **View ▸ Normalised** (⌥⌘N) scales every pattern to a maximum of 1.
- **Log scale** — toolbar **Log** or **View ▸ Logarithmic Y-Axis**.
- **Film** — toolbar **Film**: each pattern becomes a grey band (dark = intense) under the plot,
  sharing the X axis.
- **Hide** a pattern with its check box; hidden patterns take no room in the stack.
- **d or Q axis** — compare data collected with different wavelengths.

![Stacked patterns on a d-spacing axis with the film strip](images/stacked_film.png)

---

## 8. Simulated powder patterns from CIF

### 8.1 What happens when a CIF is opened

1. The structure appears in the **Structure** tab and in the *Structures* group of the list.
2. Its powder pattern is simulated and added to the **Diffraction** tab as
   *name (simulated)*, with hkl labels and reflection markers.
3. If measured patterns are loaded and *Follow loaded patterns* is ticked, the simulation uses
   **their wavelength and 2θ range**, turns on the **Kα2 doublet** the first time (lab data
   contain it), and is **scaled to the strongest measured pattern**, so peaks line up directly.

Every change in **Inspector ▸ Parameters** or in the **Radiation** menu updates all simulated
patterns immediately.

### 8.2 The calculation

For each reflection hkl with d ≥ d<sub>min</sub> = λ / (2 sin θ<sub>max</sub>):

- **Structure factor** F(hkl) = Σ<sub>j</sub> occ<sub>j</sub> · f<sub>j</sub>(s) · exp(−B<sub>j</sub> s²) · exp(2πi(h x<sub>j</sub> + k y<sub>j</sub> + l z<sub>j</sub>)), summed over all atoms of the unit cell, with s = sin θ / λ = 1 / 2d.
  The scattering factors f<sub>j</sub> come from gemmi: IT92 (X-rays), neutron scattering
  lengths (neutrons), electron scattering factors (electrons).
- Reflections with the same d-spacing are merged into one **powder line**; the multiplicity m is
  the number of reflections merged. Systematic absences are dropped.
- **Integrated intensity** I = m · |F|² · LP, with LP = (1 + cos² 2θ) / (sin² θ cos θ) for
  X-rays (unpolarised beam, no monochromator) and 1 / (sin² θ cos θ) for neutrons and electrons.
- **Peak shape**: Gaussian, Lorentzian or pseudo-Voigt, normalised in area, of width
  H = √(H<sub>instr</sub>² + (β<sub>size</sub> + β<sub>strain</sub>)²) with
  β<sub>size</sub> = 0.9 λ / (L cos θ) (Scherrer) and β<sub>strain</sub> = 4 ε tan θ.
- With **Kα2**, each line is repeated at λ<sub>2</sub> with the Kα2/Kα1 ratio (0.5 for Cu).

Not modelled: preferred orientation, absorption, anomalous scattering, anisotropic displacement,
background. Intensities are relative (strongest line = 100). A large cell (e.g. a MOF of 270 atoms
in a 19 Å cubic cell) takes a fraction of a second.

### 8.3 Matching a measurement — practical tips

| Observation | Setting to adjust |
|---|---|
| Simulated peaks narrower / wider than measured | **Peak width**, or **Particle size** for nanocrystalline samples |
| Simulated peaks systematically shifted | the measured pattern may have a zero shift: **Pattern ▸ Scale X Values…** on the measurement |
| Shift growing with angle | the cell of the CIF differs (temperature, composition); compare in d to see it |
| High-angle peaks too strong | tick **Use displacement parameters** or set **B** (1–2 Å² is typical) |
| Relative intensities differ strongly at low angle | possibly preferred orientation (not modelled) |
| Simulated pattern too small / large | **Format ▸ Position & scale ▸ Y scale** on the simulated pattern |
| Neutron or electron data | **Radiation ▸ Neutrons / Electrons** and the right wavelength |

**Radiation ▸ Reflexions Limit…** sets the 2θ range, step and the weakest reflection kept;
**Radiation ▸ Instrumental Broadening…** groups the profile settings in one dialog;
**Radiation ▸ Wavelength…** sets λ (Kα1, Kα2, ratio) with presets.

The full list of reflections (hkl, d, 2θ, multiplicity, |F|², intensity) is shown in the
**Peak List** when a simulated pattern is selected, and can be exported (**File ▸ Export
Diffraction ▸ Reflection List…**).

---

## 9. Peak search and phase matching

Select a measured pattern, then toolbar **Peaks**, **Pattern ▸ Find Peaks…** (⌥⌘F) or the button
in **Inspector ▸ Parameters ▸ Processing**.

| Setting | Meaning |
|---|---|
| Minimum height | peaks smaller than this % of the strongest are ignored (default 3 %) |
| Minimum separation | two peaks closer than this are merged (default 0.1° 2θ) |
| Smoothing | points of smoothing before the search (default 2) |

Lower the minimum height to find weak peaks; raise it if noise is detected as peaks. Background
subtraction (Processing section) helps on patterns with a large hump.

The **Peak List** opens at the bottom:

![Peak list](images/peak_list.png)

| Column | Meaning |
|---|---|
| 2θ (°) | peak position (X offset included) |
| d (Å) | d-spacing from the pattern's wavelength |
| I rel (%) | height relative to the strongest peak |
| FWHM (°) | full width at half maximum |
| Size (nm) | Scherrer crystallite size, K = 0.9, instrumental width (Peak width setting) removed in quadrature — an order of magnitude only |
| Match (phase hkl) | the simulated reflection at the same d-spacing (within 0.12°), e.g. *Si (111)*; *Si Kα2 (220)* means the peak is the Kα2 shoulder of the 220 reflection |

Matching uses every **visible simulated pattern**: open the CIFs of the candidate phases, run
Find Peaks, and read which peaks are explained by which phase. Unmatched peaks point to another
phase or an impurity.

Labels are shown on the found peaks (content chosen in **Format ▸ Peak labels**).
Double-click a row to zoom on the peak. **Export CSV…** saves the table.

---

## 10. Crystal structures

![Structure tab](images/structure.png)

Click a structure in the list (or **Pattern ▸ Visualize Crystal Structure** on its simulated
pattern) to open the **Structure** tab:

- **Unit cell** table: a, b, c, α, β, γ, volume, space group and number, crystal system, formula;
- **Atoms of the asymmetric unit**: site, element, fractional x, y, z, occupancy;
- **3D view**: unit cell edges, a (red), b (green), c (blue) axes, atoms coloured by element,
  element legend.

Options: **Bonds** (atoms closer than the sum of covalent radii + 15 %), **Labels** (site names),
**Atoms on faces** (equivalent atoms on faces, edges and corners). Drag to rotate, scroll to zoom,
**Reset view** to return to the initial view. The **Info** tab adds the calculated density and
the number of atoms in the cell.

If gemmi is not installed, only the asymmetric unit is shown and the simulation is not reliable
(a warning says so).

---

## 11. Exporting and printing

| Command | Result |
|---|---|
| **File ▸ Export Graphics…** ⌘E | current plot **exactly as displayed** (zoom, proportions, styles, labels, legend, title, film strip), as **PNG** or **TIFF** (4 pixels per screen point, 300 dpi), **PDF** or **SVG** (vector). In the Structure tab, exports the 3D view |
| **Export Diffraction ▸ Selected Pattern as XY…** | two columns, space-separated, no header |
| **Export Diffraction ▸ Visible Patterns as XY (one file each)…** | one `.xy` file per visible pattern in a chosen folder |
| **Export Diffraction ▸ Visible Patterns as CSV (columns)…** | all visible patterns side by side (x, y pairs) |
| **Export Diffraction ▸ Reflection List of Selected Simulation (CSV)…** | h, k, l, d, 2θ, multiplicity, \|F\|², intensity, relative intensity |
| **Export Diffraction ▸ Peak List (CSV)…** | the Peak List table |
| **Export Crystal ▸ Cell Coordinates (XYZ)…** | Cartesian coordinates of all atoms of the cell (VESTA, Avogadro, Mercury) |
| **Export Crystal ▸ Copy of the CIF File…** | a copy of the CIF |
| **Export Crystal ▸ 3D View Image…** | PNG / PDF / SVG of the 3D view |
| **Edit ▸ Copy Graph as Image** ⇧⌘C | the plot as an image on the clipboard |
| **Edit ▸ Copy Visible Data** ⌥⌘C | visible patterns as tab-separated text (paste into Excel) |
| **Edit ▸ Copy Parameters** | the Info tab content |
| **File ▸ Page Setup…** ⇧⌘P / **Print…** ⌘P | prints the current plot or 3D view (landscape by default) |

The exported figure has the proportions of the plot on screen: resize the window, or hide the side
panels (**View ▸ Layout ▸**), to change its shape. What is shown on the plot, such as the ruler
band or a cursor readout, is exported too.

About XY exports:

- X is in the **current axis unit** (2θ unless you switched to d, 1/d or Q); the status bar
  says which.
- Y includes smoothing, background subtraction and Y scale, but **not** stacking offsets,
  Y offset or normalisation.
- The files are read by HighScore, Match!, FullProf, GSAS-II, Origin and Excel, and can be
  reopened in XRD Viewer.

---

## 12. Sessions

**File ▸ Save Session…** (⌘S) writes a `.mvsession` file that records:

- the files opened (paths, not copies of the data);
- the order of the Patterns list (patterns you removed stay removed);
- for every pattern: name, visibility, colour and line style, offsets and scale, smoothing,
  background options, found peaks, labels;
- the simulation parameters and the plot settings.

**File ▸ Open Session…** (⇧⌘O), drag and drop, or `python main.py file.mvsession` restores
everything. If files were moved or deleted, a message lists them and the rest is opened.
**Save Session As…** (⇧⌘S) saves under another name. **File ▸ New Window** (⌘N) opens an
independent window, useful to work on two comparisons side by side.

---

## 13. Menu reference

### File

| Item | Shortcut |
|---|---|
| New Window | ⌘N |
| Open… | ⌘O |
| Open Recent ▸ | |
| Add New Pattern ▸ Experimental Pattern… / Simulated Pattern from CIF… | |
| Close | ⌘W |
| Open Session… / Save Session… / Save Session As… | ⇧⌘O / ⌘S / ⇧⌘S |
| Export Graphics… | ⌘E |
| Export Diffraction ▸ (XY, CSV, reflection list, peak list) | |
| Export Crystal ▸ (XYZ, copy of CIF, 3D view image) | |
| Page Setup… / Print… | ⇧⌘P / ⌘P |
| Quit | ⌘Q |

### Edit

Copy Graph as Image (⇧⌘C) · Copy Visible Data (⌥⌘C) · Copy Parameters.

### View

| Item | Shortcut |
|---|---|
| Film | |
| Grid ▸ None / Light / Strong | |
| Logarithmic Y-Axis | |
| Stacked / Collapsed | ⇧⌘K / ⌥⌘K |
| Normalised | ⌥⌘N |
| Plot Range… | ⌘L |
| Autoscale | ⌘0 |
| Zoom In / Zoom Out | ⌘+ / ⌘− |
| Layout ▸ Patterns Panel / Inspector / Peak List | |
| Overlays ▸ Reflection Markers / Legend | |
| Annotation ▸ Plot Title… / Legend Position ▸ | |
| Enter Full Screen | ⌃⌘F |

### Radiation

X-Rays / Neutrons / Electrons (simulation) · 2θ / d / 1/d / 2π/d (X axis) · Peak Function ▸
Gaussian / Lorentzian / Pseudo-Voigt · Kα2 Doublet · Wavelength… · Instrumental Broadening… ·
Reflexions Limit…

### Pattern

| Item | Shortcut |
|---|---|
| Bring Forward (Move Up) / Bring to Front (Top) | ⌘] / ⇧⌘] |
| Send Backward (Move Down) / Send to Back (Bottom) | ⌘[ / ⇧⌘[ |
| Go to Peak… | ⌘G |
| Find Peaks… | ⌥⌘F |
| Show Labels | ⌘T |
| Label Content ▸ / Label Threshold ▸ / Label Size ▸ | |
| Line Style ▸ / Line Width ▸ / Marker Style ▸ / Marker Size ▸ | |
| Colour… / Apply Line Style to All Patterns | |
| Scale X Values… / Set Wavelength… / Rename… | |
| Remove | ⌘⌫ |
| Visualize Crystal Structure | |

### Help

Quick Guide · Check for Updates… · Check Automatically at Startup · About.

**Updates.** At startup, at most once a day, XRD Viewer asks GitHub for the number of the latest
release and tells you only if it is newer than yours. You can then download it, be reminded later
or skip that version. Nothing is installed automatically and none of your data is sent. Untick
**Check Automatically at Startup** to turn this off; the **Updates** button always works.

---

## 14. Keyboard shortcuts

| Shortcut | Action |
|---|---|
| ⌘O | Open (assistant) |
| ⌘N / ⌘W / ⌘Q | New window / Close / Quit |
| ⌘S / ⇧⌘S / ⇧⌘O | Save session / Save as / Open session |
| ⌘E | Export graphics |
| ⌘P / ⇧⌘P | Print / Page setup |
| ⇧⌘C / ⌥⌘C | Copy graph / Copy data |
| ⌘0 | Autoscale |
| ⌘+ / ⌘− | Zoom in / out |
| ⌘L | Plot range |
| ⌘G | Go to peak |
| ⌥⌘F | Find peaks |
| ⌘T | Show labels |
| ⇧⌘K / ⌥⌘K | Stacked / Collapsed |
| ⌥⌘N | Normalised |
| ⌘] / ⌘[ | Move pattern up / down |
| ⇧⌘] / ⇧⌘[ | Move pattern to top / bottom |
| ⌘⌫ | Remove pattern |
| ⌃⌘F | Full screen |

---

## 15. Supported file formats

| Format | Extensions | Read |
|---|---|---|
| PANalytical XRDML (all versions 1.0–2.x) | `.xrdml` | counts or intensities, 2θ positions (start/end or list), several scans per file, beam attenuation factors, wavelengths, tube, slits, detector, goniometer, sample, timestamps |
| Two-column text | `.xy`, `.xye`, `.dat`, `.txt`, `.csv`, `.asc`, `.tsv` | first two numeric columns (2θ, intensity); spaces, tabs, commas or semicolons; decimal comma accepted; header lines ignored; optional `wavelength = …` header |
| Crystallographic Information File | `.cif` | first data block with a unit cell; symmetry operations or space group symbol; atom sites, occupancies, Uiso/Biso |

Files are recognised by their content as well as their extension: a `.xrdml` file renamed
`.txt` is still read as XRDML.

---

## 16. Troubleshooting and FAQ

**The simulated peaks do not line up with my measurement.** Check the wavelength of the measured
pattern (Info tab; `.xy` files assume Cu Kα1), then see the table in
[8.3](#83-matching-a-measurement--practical-tips).

**Peaks are cut at the top of the plot / labels overlap.** Press ⌘0; reduce **Label size** or
raise the label **Threshold**; keep *Hide overlapping labels* ticked.

**Find Peaks finds too many / too few peaks.** Change *Minimum height*; enable smoothing or
background subtraction first.

**"This is a folder".** XRD Viewer opens files; open the folder in Finder and choose the
`.xrdml`, `.xy` or `.cif` file inside.

**"Unrecognised file type".** The file is not XRDML, CIF or numeric two-column text. Open it in a
text editor to check; export it again from the instrument software as `.xrdml` or `.xy`.

**"No unit cell in this CIF".** The file is probably a macromolecular CIF (mmCIF) or incomplete.
Download the crystal structure CIF from COD, ICSD, CCDC or Materials Project.

**"Too many reflections".** Very large cells with a wide 2θ range: reduce 2θ max in
**Radiation ▸ Reflexions Limit…**.

**The colours of my curves are hard to tell apart in print.** Use different line styles (select
several patterns with ⌘-click and change *Line style*) or the stacked view.

**Where are the settings stored?** In the system preferences of the user (recent files, last
folders). Sessions store the rest.

Installation problems: see [INSTALLATION.md](INSTALLATION.md#8-troubleshooting).

---

## 17. Glossary

| Term | Meaning |
|---|---|
| 2θ | angle between the incident and diffracted beams |
| d-spacing | distance between lattice planes; Bragg's law λ = 2 d sin θ |
| Q | scattering vector, 4π sin θ / λ = 2π / d |
| hkl | Miller indices of a family of lattice planes |
| Kα1, Kα2 | the two strongest emission lines of an X-ray tube anode; Kα2 gives a shoulder on the high-angle side of each peak |
| FWHM | full width at half maximum of a peak |
| Multiplicity | number of symmetry-equivalent reflections contributing to one powder line |
| Structure factor F | amplitude scattered by the unit cell for a reflection |
| Lorentz-polarisation (LP) | angle-dependent geometric and polarisation correction of intensities |
| Pseudo-Voigt | peak shape mixing a Gaussian and a Lorentzian; eta is the Lorentzian fraction |
| Scherrer equation | crystallite size L = K λ / (β cos θ) from peak broadening β |
| Uiso / Biso | isotropic atomic displacement parameter (B = 8π² U); larger values weaken high-angle peaks |
| Zero shift | constant 2θ offset of an instrument or sample position |
| SNIP | Statistics-sensitive Non-linear Iterative Peak-clipping, the background estimation algorithm used |
| Asymmetric unit | the atoms from which the whole cell is generated by symmetry |

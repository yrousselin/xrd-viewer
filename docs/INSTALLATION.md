# Installation guide

This guide installs XRD Viewer step by step. No programming knowledge is needed: you only copy
commands into a terminal.

- [1. What you need](#1-what-you-need)
- [2. macOS](#2-macos)
- [3. Windows](#3-windows)
- [4. Linux](#4-linux)
- [5. Starting the application](#5-starting-the-application)
- [6. Updating](#6-updating)
- [7. Optional: a double-clickable Mac application](#7-optional-a-double-clickable-mac-application)
- [8. Troubleshooting](#8-troubleshooting)
- [9. Uninstalling](#9-uninstalling)

---

## 1. What you need

| Item | Version | Notes |
|---|---|---|
| Python | 3.10 or newer (3.12 recommended) | via Anaconda/Miniconda or python.org |
| PyQt6 | ≥ 6.5 | user interface |
| pyqtgraph | ≥ 0.13.3 | interactive plots |
| NumPy | ≥ 1.24 | computations |
| matplotlib | ≥ 3.7 | 3D cell, graphics export, printing |
| gemmi | ≥ 0.6 | CIF reading, symmetry, scattering factors |

The packages are installed automatically from `requirements.txt` (step "Install the packages"
below). About 300 MB of disk space is needed for a fresh environment.

We recommend a **separate environment** for XRD Viewer (conda environment or Python virtual
environment). It keeps its packages apart from your other Python tools and avoids conflicts —
in particular with the Qt library shipped with Anaconda.

---

## 2. macOS

### 2.1 Install conda (once)

If you already use Anaconda or Miniconda (the Terminal prompt starts with `(base)`), skip this
step.

1. Download **Miniconda** for macOS from <https://docs.conda.io/en/latest/miniconda.html>
   (choose *Apple Silicon* for M1/M2/M3/M4 Macs, *Intel* otherwise — see  › About This Mac).
2. Open the downloaded `.pkg` file and follow the installer.
3. Close and reopen **Terminal** (Applications ▸ Utilities ▸ Terminal).

### 2.2 Download XRD Viewer

**Option A — with git** (recommended: easy updates). In Terminal:

```bash
cd ~/Documents
git clone https://github.com/yrousselin/xrd-viewer.git
cd xrd-viewer
```

If macOS asks to install the *command line developer tools*, accept, wait for the end of the
installation and run the commands again.

**Option B — without git.** On the GitHub page, click **Code ▸ Download ZIP**, unzip the file
(for example in `Documents`), then in Terminal:

```bash
cd ~/Documents/xrd-viewer-main
```

### 2.3 Create the environment and install the packages

```bash
conda create -n xrd python=3.12 -y
conda activate xrd
pip install -r requirements.txt
```

The prompt now starts with `(xrd)`.

### 2.4 Check the installation

```bash
python -c "import PyQt6, pyqtgraph, numpy, matplotlib, gemmi; print('All packages OK')"
python main.py
```

The welcome window opens. Click **Try with the example files** to explore the application
with the synthetic files of the `examples/` folder.

### 2.5 Without conda (python.org)

Install Python 3.12 from <https://www.python.org/downloads/macos/>, then:

```bash
cd ~/Documents/xrd-viewer
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

---

## 3. Windows

1. Install **Miniconda** for Windows from <https://docs.conda.io/en/latest/miniconda.html>.
2. Open **Anaconda Prompt** from the Start menu.
3. Download the code: with git (`git clone https://github.com/yrousselin/xrd-viewer.git`) or with
   **Code ▸ Download ZIP** on GitHub, unzipped for example in `Documents`.
4. Run:

```bat
cd %USERPROFILE%\Documents\xrd-viewer
conda create -n xrd python=3.12 -y
conda activate xrd
pip install -r requirements.txt
python main.py
```

On Windows, keyboard shortcuts use **Ctrl** where this documentation shows **⌘**, and **Alt**
where it shows **⌥**.

---

## 4. Linux

With conda, follow the macOS instructions. With the system Python (Debian/Ubuntu example):

```bash
sudo apt install python3-venv python3-pip git libxcb-cursor0
git clone https://github.com/yrousselin/xrd-viewer.git
cd xrd-viewer
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

`libxcb-cursor0` is needed by Qt 6 on many distributions (see Troubleshooting if the window does
not open).

---

## 5. Starting the application

Every time:

```bash
cd ~/Documents/xrd-viewer        # the folder where you installed it
conda activate xrd               # or: source .venv/bin/activate
python main.py
```

You can also open a file or a saved session directly:

```bash
python main.py ~/Data/sample_A.xrdml
python main.py ~/Data/my_comparison.mvsession
```

Tip (macOS): add an alias to `~/.zshrc` to start it with one word:

```bash
echo 'alias xrdviewer="cd ~/Documents/xrd-viewer && conda activate xrd && python main.py"' >> ~/.zshrc
```

then open a new Terminal window and type `xrdviewer`.

---

## 6. Updating

XRD Viewer tells you at startup when a new version is available (see also **Help ▸ Check for
Updates…**).

If you use the compiled application (`.exe` or `.app`), download the new one from the
[releases page](https://github.com/yrousselin/xrd-viewer/releases/latest), quit XRD Viewer and
replace the old application.

If you installed with git:

```bash
cd ~/Documents/xrd-viewer
git pull
conda activate xrd
pip install -r requirements.txt      # in case dependencies changed
```

If you downloaded a ZIP, download the new ZIP and replace the folder (your data files are not
inside it, so nothing is lost; saved sessions keep working).

---

## 7. Optional: a double-clickable Mac application

```bash
conda activate xrd
pip install pyinstaller
pyinstaller --windowed --name "XRD Viewer" main.py
```

The application is created in `dist/XRD Viewer.app`; move it to the Applications folder. The first
time, macOS may block it because it is not signed: right-click the app ▸ **Open** ▸ **Open**.

---

## 8. Troubleshooting

### `Could not find the Qt platform plugin "cocoa"` (macOS)

This comes from a conflict between PyQt6 and the Qt library of the Anaconda `base`
environment. `main.py` already works around it; if the message still appears:

1. make sure you are in the dedicated environment (`conda activate xrd`, the prompt shows
   `(xrd)`), not in `(base)`;
2. if needed, reinstall PyQt6 in that environment:

   ```bash
   pip install --force-reinstall PyQt6 PyQt6-Qt6
   ```

### `ModuleNotFoundError: No module named 'PyQt6'` (or `gemmi`, `pyqtgraph`…)

The environment is not active, or the packages were installed in another one. Run
`conda activate xrd` (or `source .venv/bin/activate`) and `pip install -r requirements.txt`.

### `command not found: conda`

Close and reopen Terminal after installing Miniconda. If it persists, run
`~/miniconda3/bin/conda init zsh` and reopen Terminal.

### The window does not open on Linux (`xcb` plugin error)

Install the missing system library: `sudo apt install libxcb-cursor0` (Debian/Ubuntu) or
`sudo dnf install xcb-util-cursor` (Fedora).

### Text is too small or too large

Plot fonts are set in **Inspector ▸ Format ▸ Text** (axes and legend) and **Peak labels**
(label size). The interface itself follows the system settings.

### Something else

The application shows unexpected errors in a dialog with a **Show Details…** button: copy the
details and open an issue at <https://github.com/yrousselin/xrd-viewer/issues>, with the file that
caused the problem if you can share it.

---

## 9. Uninstalling

```bash
conda remove -n xrd --all       # removes the environment and its packages
rm -rf ~/Documents/xrd-viewer   # removes the application folder
```

Settings (recent files, last folders) are stored by Qt in
`~/Library/Preferences/com.materialslab.XRD Viewer.plist` on macOS; delete it to reset
them.

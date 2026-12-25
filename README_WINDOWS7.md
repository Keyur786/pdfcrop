# Flipkart & Amazon PDF Label / Invoice Cropper (Windows 7 Edition)

A lightweight, **100% offline** desktop tool to cut out **Tax Invoices** and **Shipping Labels** from bulk **Flipkart**, **Amazon**, and **Meesho** PDFs. Designed specifically to run smoothly on **Windows 7 SP1 (32-bit & 64-bit)** as well as Windows 8, 10, 11, and macOS.

## Features
- **Smart Auto-Detect** — detects Flipkart, Amazon (both 2-page-per-order and 1-page combined formats), and Meesho PDFs automatically.
- **Accurate Invoice & Label Cutout** — locates `"Cut here"` lines, divider rules, `"Tax Invoice"` anchors, and whitespace gaps (with grayscale ink-density fallback for scanned PDFs).
- **Live Interactive Preview** — drag to move or resize the green **INVOICE** and amber **LABEL** crop rectangles right on the rendered PDF page.
- **100% Lossless Vector Output** — keeps invoice text and courier barcodes razor sharp for thermal and laser printers.
- **Batch Processing & Paper Saving** — process multiple PDFs at once, export **Invoice Only**, **Label Only**, **Both (2 separate PDFs)**, or **2-Up / 4-Up on A4** with optional dashed scissor cut borders.
- **Zero Extra Heavy Runtimes** — uses **PyQt5** + **PyMuPDF** only (no Chrome, no WebView2, no Poppler, no internet needed; crisp Retina UI on macOS too).
- **Built-in Sample PDFs** — click **Flipkart Sample** or **Amazon Sample** in the top bar to test immediately.

---

## Option 1: Run Directly on Windows 7 (from Source)
1. Install **Python 3.8.10** (the last official Python release for Windows 7):
   - https://www.python.org/downloads/release/python-3810/
   - During setup, **check `Add Python 3.8 to PATH`**.
2. Double-click **`run_windows7.bat`**.
   - On first run, it installs `PyMuPDF==1.24.11` and `PyQt5==5.15.10` from `requirements-win7.txt`.
   - Every launch after that opens instantly with no black console window.

## Option 2: Build a Standalone Portable `.exe` (No Python Needed on Target PCs)

### Method A — On a Windows PC
1. Install **Python 3.8.10** (pick **x86 32-bit** if you want the `.exe` to work on *both* 32-bit and 64-bit Windows 7 PCs).
2. Double-click **`build_windows7.bat`**.
3. Copy **`dist\LabelInvoiceCropper.exe`** to any Windows 7 PC and run it directly.

### Method B — Automated Cloud Build (from Mac / Linux)
Push this folder to a GitHub repository and run the included **`.github/workflows/build-win7.yml`** workflow (Actions tab → *Build Windows 7 EXE* → *Run workflow*). It automatically tests the engine and produces downloadable artifacts for both:
- `LabelInvoiceCropper-win7-x64` (64-bit Windows 7/8/10/11)
- `LabelInvoiceCropper-win7-x86` (32-bit & 64-bit Windows 7)

---

## Windows 7 Troubleshooting
If an older, unpatched Windows 7 PC shows a missing DLL error such as `api-ms-win-crt-runtime-l1-1-0.dll` or `kernel32.dll entry point not found`:
1. Make sure **Windows 7 Service Pack 1 (SP1)** is installed.
2. Install Microsoft Update **KB2533623** (safe DLL loading API update for `kernel32.dll`).
3. Install Microsoft Update **KB2999226** (Universal C Runtime for Windows 7) or the Visual C++ 2015–2019 Redistributable.
4. If PyMuPDF `1.24.11` still reports a newer DLL entry point on a very old Win7 image, edit `requirements-win7.txt` to use `PyMuPDF==1.22.5` and rebuild.

## Run on macOS / Linux (for Testing)
```bash
pip3 install -r requirements.txt
python3 main.py
```

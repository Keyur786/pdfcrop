# -*- coding: utf-8 -*-
"""
Entry point for Flipkart & Amazon PDF Label / Invoice Cropper (Windows 7 compatible).
"""

import ctypes
import sys


def _enable_windows_dpi_awareness() -> None:
    """Safely enable crisp DPI scaling on Windows 7 / 8 / 10 / 11 without failing."""
    if sys.platform != "win32":
        return
    try:
        # Windows 8.1+ per-monitor DPI awareness
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            # Windows Vista / Windows 7 fallback
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> None:
    _enable_windows_dpi_awareness()
    from app_gui import PDFCropperApp

    app = PDFCropperApp()
    app.run()


if __name__ == "__main__":
    main()

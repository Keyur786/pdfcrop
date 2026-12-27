# -*- coding: utf-8 -*-
"""
PyQt5 Desktop GUI for Flipkart, Amazon, and Meesho PDF Label / Invoice Cropper.

Compatible with:
  - Windows 7 SP1 (32-bit & 64-bit) with Python 3.8.10 + PyQt5 5.15.10
  - Windows 8 / 10 / 11
  - macOS (crisp Retina rendering; avoids Apple's broken deprecated system Tk 8.5)
  - Linux
"""

import os
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

import fitz  # PyMuPDF
from PyQt5.QtCore import QPointF, QRectF, Qt, QThread, pyqtSignal
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QImage,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QShortcut,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from meesho_tab import MeeshoImageGeneratorTab
from pdf_engine import (
    PRESETS,
    PT_PER_MM,
    NormRect,
    clamp,
    clamp_rect,
    create_sample_amazon_pdf,
    create_sample_flipkart_pdf,
    detect_platform,
    detect_regions_on_page,
    export_cropped_pdfs,
)


FORMAT_OPTIONS = [
    ("Tight Crop (Exact Size)", "fit"),
    ("A4 Portrait (210 × 297 mm)", "a4"),
    ("A5 Portrait (148 × 210 mm)", "a5"),
    ('4×6" Thermal Label (102 × 152 mm)', "thermal_4x6"),
    ("2-Up on A4 (Save Paper)", "nup_2"),
    ("4-Up on A4 (Save Paper)", "nup_4"),
]

PLATFORM_OPTIONS = [
    ("Auto-Detect", "auto"),
    ("Flipkart", "flipkart"),
    ("Amazon", "amazon"),
    ("Meesho", "meesho"),
    ("Custom", "custom"),
]

SCOPE_OPTIONS = [
    ("All Pages", "all"),
    ("Odd (1, 3, 5...)", "odd"),
    ("Even (2, 4, 6...)", "even"),
    ("Current Page", "current"),
    ("Custom Range", "range"),
]

INVOICE_COLOR = QColor("#059669")
LABEL_COLOR = QColor("#d97706")
PRIMARY_COLOR = QColor("#3730a3")

STYLESHEET = """
QMainWindow, QWidget#rootBody {
    background-color: #f1f5f9;
    color: #0f172a;
}
QFrame#headerBar {
    background-color: #ffffff;
    border-bottom: 1px solid #cbd5e1;
}
QFrame#toolbarBar {
    background-color: #ffffff;
    border-bottom: 1px solid #e2e8f0;
}
QFrame#detectBanner {
    background-color: #eef2ff;
    border-bottom: 1px solid #c7d2fe;
}
QFrame#sidebar {
    background-color: #ffffff;
    border-left: 1px solid #cbd5e1;
}
QFrame#sidebarFooter {
    background-color: #ffffff;
    border-top: 1px solid #e2e8f0;
}
QFrame#statusBar {
    background-color: #ffffff;
    border-top: 1px solid #cbd5e1;
}
QFrame.divider {
    background-color: #e2e8f0;
    max-height: 1px;
    min-height: 1px;
}
QLabel {
    color: #0f172a;
}
QLabel#brandTitle {
    font-size: 15px;
    font-weight: 700;
    color: #0f172a;
}
QLabel#winBadge {
    background-color: #e0e7ff;
    color: #312e81;
    border-radius: 4px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#sectionTitle {
    font-size: 11px;
    font-weight: 700;
    color: #334155;
    letter-spacing: 0.4px;
}
QLabel#muted {
    color: #64748b;
    font-size: 11px;
}
QLabel#detectText {
    color: #312e81;
    font-size: 11px;
    font-weight: 600;
}
QLabel#detectHint {
    color: #4f46e5;
    font-size: 11px;
}
QPushButton {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px 11px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #f8fafc;
    border-color: #94a3b8;
}
QPushButton:pressed {
    background-color: #e2e8f0;
}
QPushButton:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
    border-color: #e2e8f0;
}
QPushButton#primaryBtn {
    background-color: #3730a3;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background-color: #312e81;
}
QPushButton#primaryBtn:pressed {
    background-color: #1e1b4b;
}
QPushButton#exportBtn {
    background-color: #059669;
    color: #ffffff;
    border: none;
    border-radius: 7px;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 700;
}
QPushButton#exportBtn:hover {
    background-color: #047857;
}
QPushButton#exportBtn:disabled {
    background-color: #94a3b8;
    color: #f8fafc;
}
QComboBox, QDoubleSpinBox, QLineEdit {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    padding: 4px 7px;
    font-size: 12px;
    color: #0f172a;
}
QComboBox:disabled, QLineEdit:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
}
QRadioButton, QCheckBox {
    font-size: 12px;
    color: #1e293b;
    spacing: 6px;
}
QProgressBar {
    background-color: #e2e8f0;
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
}
QProgressBar::chunk {
    background-color: #059669;
    border-radius: 4px;
}
QScrollArea {
    border: none;
    background-color: #ffffff;
}
QTabWidget::pane {
    border: none;
    background-color: #f1f5f9;
}
QTabBar::tab {
    background-color: #e2e8f0;
    color: #334155;
    padding: 8px 18px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-size: 12px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #3730a3;
    border-bottom: 2px solid #3730a3;
}
QTabBar::tab:hover:!selected {
    background-color: #cbd5e1;
}
"""


def _open_path_in_os(path: str) -> None:
    folder = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
    try:
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
    except Exception:
        pass


class ExportWorker(QThread):
    """Background worker so the GUI stays responsive while processing large PDFs."""

    progress = pyqtSignal(float, str)
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, params: Dict[str, object]) -> None:
        super().__init__()
        self.params = params

    def run(self) -> None:
        def cb(done: int, total: int, msg: str) -> None:
            pct = (done / float(max(1, total))) * 100.0
            self.progress.emit(pct, msg)

        try:
            summary = export_cropped_pdfs(progress_cb=cb, **self.params)
            self.finished_ok.emit(summary)
        except Exception as exc:
            self.failed.emit(str(exc))


class PDFPreviewCanvas(QWidget):
    """
    Crisp interactive PDF canvas with:
      - Retina / HiDPI rendering via PyMuPDF
      - True semi-transparent dark mask outside the crop rectangle
      - Anti-aliased dashed crop borders for INVOICE (emerald) & LABEL (amber)
      - 8 draggable resize handles + drag-inside to move + drag-outside to draw
      - File drag-and-drop directly onto the canvas
    """

    rectChanged = pyqtSignal(str, tuple)  # (box_key, norm_rect)
    manualEditFinished = pyqtSignal(str)  # (box_key)
    filesDropped = pyqtSignal(list)       # (list of pdf paths)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(420, 380)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.pixmap: Optional[QPixmap] = None
        self.page_size_pt: Tuple[float, float] = (595.28, 841.89)
        self.img_rect = QRectF(0, 0, 1, 1)
        self.zoom_factor: float = 1.0

        self.invoice_rect: NormRect = PRESETS["flipkart"]["invoice"]
        self.label_rect: NormRect = PRESETS["flipkart"]["label"]
        self.visible_boxes: List[str] = ["invoice"]
        self.active_box: str = "invoice"

        self._drag_mode: Optional[str] = None
        self._drag_key: Optional[str] = None
        self._drag_start_norm: Tuple[float, float] = (0.0, 0.0)
        self._drag_orig_rect: NormRect = (0.0, 0.0, 1.0, 1.0)
        self._has_doc: bool = False

    def clear_page(self) -> None:
        self._has_doc = False
        self.pixmap = None
        self.update()

    def set_page(self, page: fitz.Page, zoom_factor: float = 1.0) -> None:
        self._has_doc = True
        self.zoom_factor = zoom_factor
        pr = page.rect
        self.page_size_pt = (pr.width, pr.height)

        # Render at crisp resolution (2x base DPR scaled cleanly by QPainter)
        dpr = 2.0
        try:
            dpr = max(1.0, float(self.devicePixelRatioF()))
        except Exception:
            pass
        render_scale = min(3.0, max(1.2, (1.15 * zoom_factor) * dpr))
        pix = page.get_pixmap(matrix=fitz.Matrix(render_scale, render_scale), alpha=False)
        img_bytes = pix.samples
        img = QImage(img_bytes, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        self.pixmap = QPixmap.fromImage(img)
        self.update()

    def set_boxes(
        self,
        invoice_rect: NormRect,
        label_rect: NormRect,
        visible_boxes: List[str],
        active_box: str,
    ) -> None:
        self.invoice_rect = invoice_rect
        self.label_rect = label_rect
        self.visible_boxes = visible_boxes
        self.active_box = active_box
        self.update()

    def _compute_img_rect(self) -> QRectF:
        if self.pixmap is None or self.pixmap.isNull():
            return QRectF(0, 0, 1, 1)
        pad = 24.0
        avail_w = max(80.0, self.width() - pad * 2)
        avail_h = max(80.0, self.height() - pad * 2)
        pw = float(self.page_size_pt[0])
        ph = float(self.page_size_pt[1])
        fit_scale = min(avail_w / pw, avail_h / ph) * self.zoom_factor
        dw = pw * fit_scale
        dh = ph * fit_scale
        x0 = (self.width() - dw) / 2.0
        y0 = (self.height() - dh) / 2.0
        return QRectF(x0, y0, dw, dh)

    def _norm_to_widget(self, rect: NormRect) -> QRectF:
        r = self.img_rect
        return QRectF(
            r.left() + rect[0] * r.width(),
            r.top() + rect[1] * r.height(),
            (rect[2] - rect[0]) * r.width(),
            (rect[3] - rect[1]) * r.height(),
        )

    def _widget_to_norm(self, pt: QPointF) -> Tuple[float, float]:
        r = self.img_rect
        if r.width() <= 1 or r.height() <= 1:
            return (0.0, 0.0)
        return (
            clamp((pt.x() - r.left()) / r.width()),
            clamp((pt.y() - r.top()) / r.height()),
        )

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        # Workspace background
        painter.fillRect(self.rect(), QColor("#dde3ec"))

        if not self._has_doc or self.pixmap is None:
            self._paint_empty_state(painter)
            return

        self.img_rect = self._compute_img_rect()
        r = self.img_rect

        # Drop shadow under page
        painter.fillRect(r.translated(4, 5), QColor(15, 23, 42, 42))
        painter.drawPixmap(r, self.pixmap, QRectF(0, 0, self.pixmap.width(), self.pixmap.height()))
        painter.setPen(QPen(QColor("#64748b"), 1.0))
        painter.drawRect(r)

        # Dimmed semi-transparent mask outside single active box
        if len(self.visible_boxes) == 1:
            key = self.visible_boxes[0]
            br = self._norm_to_widget(self.invoice_rect if key == "invoice" else self.label_rect)
            mask = QColor(15, 23, 42, 105)
            # Top, bottom, left, right strips
            painter.fillRect(QRectF(r.left(), r.top(), r.width(), max(0.0, br.top() - r.top())), mask)
            painter.fillRect(QRectF(r.left(), br.bottom(), r.width(), max(0.0, r.bottom() - br.bottom())), mask)
            painter.fillRect(QRectF(r.left(), br.top(), max(0.0, br.left() - r.left()), br.height()), mask)
            painter.fillRect(QRectF(br.right(), br.top(), max(0.0, r.right() - br.right()), br.height()), mask)

        pw_mm = self.page_size_pt[0] / PT_PER_MM
        ph_mm = self.page_size_pt[1] / PT_PER_MM

        for key in self.visible_boxes:
            rect = self.invoice_rect if key == "invoice" else self.label_rect
            color = INVOICE_COLOR if key == "invoice" else LABEL_COLOR
            label_name = "INVOICE" if key == "invoice" else "LABEL"
            br = self._norm_to_widget(rect)

            w_mm = (rect[2] - rect[0]) * pw_mm
            h_mm = (rect[3] - rect[1]) * ph_mm

            # Reset brush every iteration so previous handle's white brush never fills the box!
            painter.setBrush(Qt.NoBrush)

            # Subtle interior tint when showing both boxes
            if len(self.visible_boxes) > 1:
                tint = QColor(color)
                tint.setAlpha(24)
                painter.fillRect(br, tint)

            # High-contrast white halo + crisp colored dashed cutout line
            painter.setPen(QPen(QColor(255, 255, 255, 220), 4.0, Qt.SolidLine))
            painter.drawRect(br)

            dash_pen = QPen(color, 2.2, Qt.CustomDashLine)
            dash_pen.setDashPattern([5.0, 3.0])
            painter.setPen(dash_pen)
            painter.drawRect(br)

            # Corner & edge badge pill
            badge_text = "%s  %.0f × %.0f mm" % (label_name, w_mm, h_mm)
            font = QFont(self.font())
            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(badge_text) if hasattr(fm, "horizontalAdvance") else fm.width(badge_text)
            th = fm.height()
            by = br.top() - th - 6 if br.top() > r.top() + th + 10 else br.top() + 5
            pill = QRectF(br.left() + 4, by, tw + 14, th + 4)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(color))
            painter.drawRoundedRect(pill, 4, 4)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(pill, Qt.AlignCenter, badge_text)

            # 8 resize handles
            hs = 5.0
            pts = [
                QPointF(br.left(), br.top()),
                QPointF(br.center().x(), br.top()),
                QPointF(br.right(), br.top()),
                QPointF(br.right(), br.center().y()),
                QPointF(br.right(), br.bottom()),
                QPointF(br.center().x(), br.bottom()),
                QPointF(br.left(), br.bottom()),
                QPointF(br.left(), br.center().y()),
            ]
            painter.setPen(QPen(color, 2.0))
            painter.setBrush(QBrush(QColor("#ffffff")))
            for pt in pts:
                painter.drawRect(QRectF(pt.x() - hs, pt.y() - hs, hs * 2, hs * 2))

    def _paint_empty_state(self, painter: QPainter) -> None:
        cw, ch = float(self.width()), float(self.height())
        card_w = min(500.0, cw - 60.0)
        card_h = 260.0
        card = QRectF((cw - card_w) / 2.0, (ch - card_h) / 2.0, card_w, card_h)

        painter.setBrush(QBrush(QColor("#ffffff")))
        pen = QPen(QColor("#94a3b8"), 2.0, Qt.DashLine)
        painter.setPen(pen)
        painter.drawRoundedRect(card, 14, 14)

        f_icon = QFont(self.font())
        f_icon.setPointSize(32)
        painter.setFont(f_icon)
        painter.setPen(PRIMARY_COLOR)
        painter.drawText(QRectF(card.left(), card.top() + 34, card.width(), 54), Qt.AlignCenter, "PDF ✂")

        f_title = QFont(self.font())
        f_title.setPointSize(14)
        f_title.setBold(True)
        painter.setFont(f_title)
        painter.setPen(QColor("#0f172a"))
        painter.drawText(
            QRectF(card.left() + 24, card.top() + 98, card.width() - 48, 34),
            Qt.AlignCenter,
            "Drop Flipkart or Amazon PDF(s) Here",
        )

        f_body = QFont(self.font())
        f_body.setPointSize(10)
        painter.setFont(f_body)
        painter.setPen(QColor("#475569"))
        painter.drawText(
            QRectF(card.left() + 30, card.top() + 136, card.width() - 60, 48),
            Qt.AlignCenter | Qt.TextWordWrap,
            "Automatically detects and cuts out Tax Invoices & Shipping Labels.\n100% offline — your PDFs never leave your computer.",
        )

        f_tip = QFont(self.font())
        f_tip.setPointSize(10)
        f_tip.setBold(True)
        painter.setFont(f_tip)
        painter.setPen(INVOICE_COLOR)
        painter.drawText(
            QRectF(card.left() + 24, card.top() + 198, card.width() - 48, 30),
            Qt.AlignCenter,
            "No PDF handy? Click  “Flipkart Sample”  or  “Amazon Sample”  above.",
        )

    def _hit_test(self, pos: QPointF) -> Optional[Tuple[str, str]]:
        if not self._has_doc:
            return None
        tol = 11.0
        keys = list(self.visible_boxes)
        if self.active_box in keys:
            keys.remove(self.active_box)
            keys.insert(0, self.active_box)

        for key in keys:
            br = self._norm_to_widget(self.invoice_rect if key == "invoice" else self.label_rect)
            xm, ym = br.center().x(), br.center().y()
            handles = [
                ("nw", br.left(), br.top()),
                ("ne", br.right(), br.top()),
                ("se", br.right(), br.bottom()),
                ("sw", br.left(), br.bottom()),
                ("n", xm, br.top()),
                ("s", xm, br.bottom()),
                ("e", br.right(), ym),
                ("w", br.left(), ym),
            ]
            for mode, hx, hy in handles:
                if abs(pos.x() - hx) <= tol and abs(pos.y() - hy) <= tol:
                    return (key, mode)
            if br.contains(pos):
                return (key, "move")
        return None

    def _cursor_for_mode(self, mode: Optional[str]):
        mapping = {
            "nw": Qt.SizeFDiagCursor,
            "se": Qt.SizeFDiagCursor,
            "ne": Qt.SizeBDiagCursor,
            "sw": Qt.SizeBDiagCursor,
            "n": Qt.SizeVerCursor,
            "s": Qt.SizeVerCursor,
            "e": Qt.SizeHorCursor,
            "w": Qt.SizeHorCursor,
            "move": Qt.SizeAllCursor,
        }
        return mapping.get(mode, Qt.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        if not self._has_doc or event.button() != Qt.LeftButton:
            return
        pos = QPointF(event.pos())
        hit = self._hit_test(pos)
        if hit is not None:
            key, mode = hit
            self.active_box = key
            self._drag_key = key
            self._drag_mode = mode
            self._drag_start_norm = self._widget_to_norm(pos)
            self._drag_orig_rect = self.invoice_rect if key == "invoice" else self.label_rect
            return

        if self.img_rect.contains(pos):
            key = self.active_box if self.active_box in self.visible_boxes else self.visible_boxes[0]
            nx, ny = self._widget_to_norm(pos)
            self._drag_key = key
            self._drag_mode = "draw"
            self._drag_start_norm = (nx, ny)
            self._drag_orig_rect = (nx, ny, nx, ny)

    def mouseMoveEvent(self, event) -> None:
        pos = QPointF(event.pos())
        if self._drag_mode is None:
            hit = self._hit_test(pos)
            self.setCursor(self._cursor_for_mode(hit[1] if hit else None))
            return

        nx, ny = self._widget_to_norm(pos)
        sx, sy = self._drag_start_norm
        ox0, oy0, ox1, oy1 = self._drag_orig_rect
        mode = self._drag_mode
        key = self._drag_key or "invoice"

        if mode == "draw":
            new_rect = clamp_rect((sx, sy, nx, ny), min_size=0.04)
        elif mode == "move":
            w, h = ox1 - ox0, oy1 - oy0
            x0 = clamp(ox0 + (nx - sx), 0.0, 1.0 - w)
            y0 = clamp(oy0 + (ny - sy), 0.0, 1.0 - h)
            new_rect = (x0, y0, x0 + w, y0 + h)
        else:
            x0, y0, x1, y1 = ox0, oy0, ox1, oy1
            if "w" in mode:
                x0 = clamp(nx, 0.0, x1 - 0.04)
            if "e" in mode:
                x1 = clamp(nx, x0 + 0.04, 1.0)
            if "n" in mode:
                y0 = clamp(ny, 0.0, y1 - 0.04)
            if "s" in mode:
                y1 = clamp(ny, y0 + 0.04, 1.0)
            new_rect = (x0, y0, x1, y1)

        if key == "invoice":
            self.invoice_rect = new_rect
        else:
            self.label_rect = new_rect
        self.rectChanged.emit(key, new_rect)
        self.update()

    def mouseReleaseEvent(self, _event) -> None:
        if self._drag_mode is not None:
            key = self._drag_key or "invoice"
            self._drag_mode = None
            self._drag_key = None
            self.setCursor(Qt.ArrowCursor)
            self.manualEditFinished.emit(key)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(".pdf"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        pdfs = []
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if p.lower().endswith(".pdf") and os.path.isfile(p):
                pdfs.append(p)
        if pdfs:
            self.filesDropped.emit(pdfs)


class PDFCropperWindow(QMainWindow):
    """Main desktop window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Seller Toolkit — PDF Cropper & Meesho Image Generator")
        self.resize(1260, 840)
        self.setMinimumSize(960, 640)

        # State
        self.file_paths: List[str] = []
        self.active_file_index: int = 0
        self.doc: Optional[fitz.Document] = None
        self.page_index: int = 0
        self.zoom_factor: float = 1.0
        self.detected_platform: str = "flipkart"
        self.invoice_rect: NormRect = PRESETS["flipkart"]["invoice"]
        self.label_rect: NormRect = PRESETS["flipkart"]["label"]
        self._temp_files: List[str] = []
        self._updating_spins: bool = False
        self._worker: Optional[ExportWorker] = None

        self._build_ui()
        self.setStyleSheet(STYLESHEET)

        QShortcut(QKeySequence("Left"), self, activated=self.prev_page)
        QShortcut(QKeySequence("Right"), self, activated=self.next_page)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.open_pdfs)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("rootBody")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- Header ----
        header = QFrame()
        header.setObjectName("headerBar")
        header.setFixedHeight(56)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 0, 14, 0)
        hl.setSpacing(8)

        brand = QLabel("✂  E-Commerce Seller Toolkit")
        brand.setObjectName("brandTitle")
        hl.addWidget(brand)

        badge = QLabel("Win 7+ • Offline")
        badge.setObjectName("winBadge")
        badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        hl.addWidget(badge, 0, Qt.AlignVCenter)
        hl.addStretch(1)

        self.pdf_actions_widget = QWidget()
        pa = QHBoxLayout(self.pdf_actions_widget)
        pa.setContentsMargins(0, 0, 0, 0)
        pa.setSpacing(8)

        btn_open = QPushButton("+ Open PDF(s)")
        btn_open.setObjectName("primaryBtn")
        btn_open.clicked.connect(self.open_pdfs)
        pa.addWidget(btn_open)

        btn_fk = QPushButton("Flipkart Sample")
        btn_fk.clicked.connect(self.load_flipkart_sample)
        pa.addWidget(btn_fk)

        btn_amz = QPushButton("Amazon Sample")
        btn_amz.clicked.connect(self.load_amazon_sample)
        pa.addWidget(btn_amz)

        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self.clear_files)
        pa.addWidget(btn_clear)

        hl.addWidget(self.pdf_actions_widget)
        outer.addWidget(header)

        # ---- Top Tool Tabs ----
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("QTabWidget > QTabBar { background-color: #f8fafc; padding-left: 12px; }")
        self.tabs.currentChanged.connect(self._on_main_tab_changed)

        pdf_tab_widget = QWidget()
        # ---- Body split ----
        body = QHBoxLayout(pdf_tab_widget)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left preview pane
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)

        # Preview Toolbar
        tb = QFrame()
        tb.setObjectName("toolbarBar")
        tb.setFixedHeight(44)
        tbl = QHBoxLayout(tb)
        tbl.setContentsMargins(10, 0, 10, 0)
        tbl.setSpacing(6)

        self.file_combo = QComboBox()
        self.file_combo.setMinimumWidth(160)
        self.file_combo.setEnabled(False)
        self.file_combo.currentIndexChanged.connect(self._on_file_combo_change)
        tbl.addWidget(self.file_combo)

        self.prev_btn = QPushButton("◀ Prev")
        self.prev_btn.setEnabled(False)
        self.prev_btn.clicked.connect(self.prev_page)
        tbl.addWidget(self.prev_btn)

        self.page_label = QLabel("No PDF loaded")
        self.page_label.setAlignment(Qt.AlignCenter)
        self.page_label.setMinimumWidth(92)
        font_b = QFont(self.page_label.font())
        font_b.setBold(True)
        self.page_label.setFont(font_b)
        tbl.addWidget(self.page_label)

        self.next_btn = QPushButton("Next ▶")
        self.next_btn.setEnabled(False)
        self.next_btn.clicked.connect(self.next_page)
        tbl.addWidget(self.next_btn)

        self.autodetect_btn = QPushButton("Auto-Detect")
        self.autodetect_btn.setEnabled(False)
        self.autodetect_btn.clicked.connect(lambda: self.run_autodetect())
        tbl.addWidget(self.autodetect_btn)

        tbl.addStretch(1)

        btn_zout = QPushButton("−")
        btn_zout.setFixedWidth(30)
        btn_zout.clicked.connect(lambda: self.adjust_zoom(-0.2))
        tbl.addWidget(btn_zout)

        self.zoom_label = QLabel("Fit")
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setMinimumWidth(42)
        tbl.addWidget(self.zoom_label)

        btn_zin = QPushButton("+")
        btn_zin.setFixedWidth(30)
        btn_zin.clicked.connect(lambda: self.adjust_zoom(0.2))
        tbl.addWidget(btn_zin)

        btn_fit = QPushButton("Fit")
        btn_fit.clicked.connect(self.reset_zoom)
        tbl.addWidget(btn_fit)

        left.addWidget(tb)

        # Detection Banner
        banner = QFrame()
        banner.setObjectName("detectBanner")
        banner.setFixedHeight(30)
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(14, 0, 14, 0)

        self.detect_label = QLabel("Open or drag & drop a Flipkart, Amazon, or Meesho PDF to start")
        self.detect_label.setObjectName("detectText")
        bl.addWidget(self.detect_label)
        bl.addStretch(1)

        hint = QLabel("Drag box to move • Drag corners/edges to resize")
        hint.setObjectName("detectHint")
        bl.addWidget(hint)
        left.addWidget(banner)

        # Canvas
        self.canvas = PDFPreviewCanvas()
        self.canvas.rectChanged.connect(self._on_canvas_rect_changed)
        self.canvas.manualEditFinished.connect(self._on_manual_edit_finished)
        self.canvas.filesDropped.connect(self.load_file_paths)
        left.addWidget(self.canvas, 1)

        body.addLayout(left, 1)

        # Right sidebar
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(338)
        s_outer = QVBoxLayout(sidebar)
        s_outer.setContentsMargins(0, 0, 0, 0)
        s_outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        sc_widget = QWidget()
        sc_widget.setStyleSheet("background-color: #ffffff;")
        self._build_sidebar_controls(sc_widget)
        scroll.setWidget(sc_widget)
        s_outer.addWidget(scroll, 1)

        # Export Footer
        footer = QFrame()
        footer.setObjectName("sidebarFooter")
        fl = QVBoxLayout(footer)
        fl.setContentsMargins(14, 12, 14, 12)
        fl.setSpacing(6)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        fl.addWidget(self.progress_bar)

        self.progress_label = QLabel("")
        self.progress_label.setObjectName("muted")
        fl.addWidget(self.progress_label)

        self.export_btn = QPushButton("Cut Out && Save Invoice PDF...")
        self.export_btn.setObjectName("exportBtn")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self.export_pdfs)
        fl.addWidget(self.export_btn)

        s_outer.addWidget(footer)
        body.addWidget(sidebar)

        self.tabs.addTab(pdf_tab_widget, "✂  PDF Label && Invoice Cropper")
        self.meesho_tab = MeeshoImageGeneratorTab()
        self.tabs.addTab(self.meesho_tab, "🖼  Meesho Low Shipping Image Generator")
        outer.addWidget(self.tabs, 1)

        # ---- Status Bar ----
        status = QFrame()
        status.setObjectName("statusBar")
        status.setFixedHeight(26)
        stl = QHBoxLayout(status)
        stl.setContentsMargins(12, 0, 12, 0)
        self.status_label = QLabel("100% offline • Zero uploads • Windows 7 SP1+ & macOS compatible")
        self.status_label.setObjectName("muted")
        stl.addWidget(self.status_label)
        outer.addWidget(status)

    def _add_section(self, layout: QVBoxLayout, text: str) -> None:
        lbl = QLabel(text)
        lbl.setObjectName("sectionTitle")
        layout.addWidget(lbl)

    def _add_divider(self, layout: QVBoxLayout) -> None:
        div = QFrame()
        div.setProperty("class", "divider")
        layout.addSpacing(2)
        layout.addWidget(div)
        layout.addSpacing(2)

    def _build_sidebar_controls(self, parent: QWidget) -> None:
        vl = QVBoxLayout(parent)
        vl.setContentsMargins(14, 10, 14, 10)
        vl.setSpacing(4)

        # 1. Platform preset
        self._add_section(vl, "1. PLATFORM PRESET")
        p_grid = QGridLayout()
        p_grid.setSpacing(4)
        self.platform_group = QButtonGroup(self)
        self.platform_radios: Dict[str, QRadioButton] = {}
        for idx, (label, val) in enumerate(PLATFORM_OPTIONS):
            rb = QRadioButton(label)
            if val == "auto":
                rb.setChecked(True)
            rb.toggled.connect(lambda checked, v=val: self._on_platform_change(v) if checked else None)
            self.platform_group.addButton(rb)
            self.platform_radios[val] = rb
            p_grid.addWidget(rb, idx // 2, idx % 2)
        vl.addLayout(p_grid)

        self._add_divider(vl)

        # 2. What to cut out
        self._add_section(vl, "2. WHAT TO CUT OUT")
        self.target_group = QButtonGroup(self)
        self.target_radios: Dict[str, QRadioButton] = {}
        for label, val in [
            ("Invoice Only (Recommended)", "invoice"),
            ("Shipping Label Only (4×6)", "label"),
            ("Both — Save 2 Separate PDFs", "split_files"),
            ("Both — Separate Pages in 1 PDF", "both_pages"),
        ]:
            rb = QRadioButton(label)
            if val == "invoice":
                rb.setChecked(True)
            rb.toggled.connect(lambda checked, v=val: self._on_target_change(v) if checked else None)
            self.target_group.addButton(rb)
            self.target_radios[val] = rb
            vl.addWidget(rb)

        legend = QHBoxLayout()
        l_inv = QLabel("■ Invoice")
        l_inv.setStyleSheet("color: #059669; font-weight: 700; font-size: 11px;")
        l_lbl = QLabel("■ Shipping Label")
        l_lbl.setStyleSheet("color: #d97706; font-weight: 700; font-size: 11px;")
        legend.addWidget(l_inv)
        legend.addSpacing(10)
        legend.addWidget(l_lbl)
        legend.addStretch(1)
        vl.addLayout(legend)

        self._add_divider(vl)

        # 3. Pages to apply
        self._add_section(vl, "3. PAGES TO APPLY")
        s_grid = QGridLayout()
        s_grid.setSpacing(4)
        self.scope_group = QButtonGroup(self)
        self.scope_radios: Dict[str, QRadioButton] = {}
        for idx, (label, val) in enumerate(SCOPE_OPTIONS):
            rb = QRadioButton(label)
            if val == "all":
                rb.setChecked(True)
            rb.toggled.connect(lambda checked, v=val: self._on_scope_change(v) if checked else None)
            self.scope_group.addButton(rb)
            self.scope_radios[val] = rb
            s_grid.addWidget(rb, idx // 2, idx % 2)
        vl.addLayout(s_grid)

        r_row = QHBoxLayout()
        r_row.addWidget(QLabel("Range:"))
        self.range_entry = QLineEdit()
        self.range_entry.setPlaceholderText("e.g. 1-5, 8")
        self.range_entry.setEnabled(False)
        r_row.addWidget(self.range_entry, 1)
        vl.addLayout(r_row)

        self.auto_per_page_cb = QCheckBox("Smart auto-adjust crop per page")
        self.auto_per_page_cb.setChecked(True)
        vl.addWidget(self.auto_per_page_cb)

        sub_hint = QLabel("Automatically fits varying invoice heights across orders.")
        sub_hint.setObjectName("muted")
        sub_hint.setWordWrap(True)
        vl.addWidget(sub_hint)

        self._add_divider(vl)

        # 4. Output & print setup
        self._add_section(vl, "4. OUTPUT & PRINT FORMAT")
        self.format_combo = QComboBox()
        for name, _code in FORMAT_OPTIONS:
            self.format_combo.addItem(name)
        vl.addWidget(self.format_combo)

        o_row = QHBoxLayout()
        o_row.addWidget(QLabel("Margin (mm):"))
        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.0, 20.0)
        self.margin_spin.setSingleStep(0.5)
        self.margin_spin.setValue(3.0)
        o_row.addWidget(self.margin_spin)
        o_row.addSpacing(8)
        o_row.addWidget(QLabel("Rotate:"))
        self.rotate_combo = QComboBox()
        self.rotate_combo.addItems(["0°", "90°", "180°", "270°"])
        o_row.addWidget(self.rotate_combo)
        vl.addLayout(o_row)

        self.border_cb = QCheckBox("Draw dashed scissor cut border")
        vl.addWidget(self.border_cb)

        self._add_divider(vl)

        # 5. Numeric fine-tune
        self._add_section(vl, "5. FINE-TUNE CROP BOX (%)")
        b_row = QHBoxLayout()
        self.box_group = QButtonGroup(self)
        self.rb_box_inv = QRadioButton("Invoice Box")
        self.rb_box_inv.setChecked(True)
        self.rb_box_lbl = QRadioButton("Label Box")
        self.box_group.addButton(self.rb_box_inv)
        self.box_group.addButton(self.rb_box_lbl)
        self.rb_box_inv.toggled.connect(lambda c: self._sync_spins() if c else None)
        self.rb_box_lbl.toggled.connect(lambda c: self._sync_spins() if c else None)
        b_row.addWidget(self.rb_box_inv)
        b_row.addWidget(self.rb_box_lbl)
        b_row.addStretch(1)
        vl.addLayout(b_row)

        c_grid = QGridLayout()
        c_grid.setSpacing(6)
        self.spin_x0 = self._make_pct_spin()
        self.spin_y0 = self._make_pct_spin()
        self.spin_x1 = self._make_pct_spin()
        self.spin_y1 = self._make_pct_spin()
        c_grid.addWidget(QLabel("Left %"), 0, 0)
        c_grid.addWidget(self.spin_x0, 0, 1)
        c_grid.addWidget(QLabel("Top %"), 0, 2)
        c_grid.addWidget(self.spin_y0, 0, 3)
        c_grid.addWidget(QLabel("Right %"), 1, 0)
        c_grid.addWidget(self.spin_x1, 1, 1)
        c_grid.addWidget(QLabel("Bottom %"), 1, 2)
        c_grid.addWidget(self.spin_y1, 1, 3)
        vl.addLayout(c_grid)
        vl.addStretch(1)

        self._sync_spins()

    def _make_pct_spin(self) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(0.0, 100.0)
        sp.setSingleStep(0.5)
        sp.setDecimals(1)
        sp.setFixedWidth(74)
        sp.valueChanged.connect(self._apply_spins_to_rect)
        return sp

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------

    def _current_platform(self) -> str:
        for val, rb in self.platform_radios.items():
            if rb.isChecked():
                return val
        return "auto"

    def _current_target(self) -> str:
        for val, rb in self.target_radios.items():
            if rb.isChecked():
                return val
        return "invoice"

    def _current_scope(self) -> str:
        for val, rb in self.scope_radios.items():
            if rb.isChecked():
                return val
        return "all"

    def _current_active_box(self) -> str:
        return "invoice" if self.rb_box_inv.isChecked() else "label"

    def _visible_boxes(self) -> List[str]:
        t = self._current_target()
        if t == "invoice":
            return ["invoice"]
        if t == "label":
            return ["label"]
        return ["label", "invoice"]

    def _push_boxes_to_canvas(self) -> None:
        self.canvas.set_boxes(
            self.invoice_rect,
            self.label_rect,
            self._visible_boxes(),
            self._current_active_box(),
        )

    def _sync_spins(self) -> None:
        self._updating_spins = True
        try:
            rect = self.invoice_rect if self._current_active_box() == "invoice" else self.label_rect
            self.spin_x0.setValue(round(rect[0] * 100.0, 1))
            self.spin_y0.setValue(round(rect[1] * 100.0, 1))
            self.spin_x1.setValue(round(rect[2] * 100.0, 1))
            self.spin_y1.setValue(round(rect[3] * 100.0, 1))
        finally:
            self._updating_spins = False

    def _apply_spins_to_rect(self) -> None:
        if self._updating_spins:
            return
        rect = clamp_rect((
            self.spin_x0.value() / 100.0,
            self.spin_y0.value() / 100.0,
            self.spin_x1.value() / 100.0,
            self.spin_y1.value() / 100.0,
        ))
        if self._current_active_box() == "invoice":
            self.invoice_rect = rect
        else:
            self.label_rect = rect
        self._push_boxes_to_canvas()

    # ------------------------------------------------------------------
    # File operations
    # ------------------------------------------------------------------

    def open_pdfs(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Flipkart / Amazon / Meesho PDF file(s)",
            "",
            "PDF files (*.pdf);;All files (*.*)",
        )
        if paths:
            self.load_file_paths(paths)

    def load_flipkart_sample(self) -> None:
        fd, path = tempfile.mkstemp(prefix="flipkart_sample_", suffix=".pdf")
        os.close(fd)
        self._temp_files.append(path)
        create_sample_flipkart_pdf(path, orders=3)
        self.load_file_paths([path])

    def load_amazon_sample(self) -> None:
        fd, path = tempfile.mkstemp(prefix="amazon_sample_", suffix=".pdf")
        os.close(fd)
        self._temp_files.append(path)
        create_sample_amazon_pdf(path, orders=2)
        self.load_file_paths([path])

    def load_file_paths(self, paths: List[str]) -> None:
        valid = [p for p in paths if os.path.isfile(p)]
        if not valid:
            return
        self._close_doc()
        self.file_paths = valid
        self.active_file_index = 0
        self.file_combo.blockSignals(True)
        self.file_combo.clear()
        for p in valid:
            self.file_combo.addItem(os.path.basename(p))
        self.file_combo.setCurrentIndex(0)
        self.file_combo.setEnabled(len(valid) > 1)
        self.file_combo.blockSignals(False)
        self._open_active_file(auto_detect=True)

    def clear_files(self) -> None:
        self._close_doc()
        self.file_paths = []
        self.active_file_index = 0
        self.page_index = 0
        self.file_combo.clear()
        self.file_combo.setEnabled(False)
        self.page_label.setText("No PDF loaded")
        self.detect_label.setText("Open or drag & drop a Flipkart, Amazon, or Meesho PDF to start")
        self.status_label.setText("100% offline • Zero uploads • Windows 7 SP1+ & macOS compatible")
        self.prev_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self.autodetect_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_label.setText("")
        self.canvas.clear_page()

    def _close_doc(self) -> None:
        if self.doc is not None:
            try:
                self.doc.close()
            except Exception:
                pass
            self.doc = None

    def _on_file_combo_change(self, idx: int) -> None:
        if 0 <= idx < len(self.file_paths):
            self.active_file_index = idx
            self._open_active_file(auto_detect=True)

    def _open_active_file(self, auto_detect: bool = True) -> None:
        self._close_doc()
        path = self.file_paths[self.active_file_index]
        try:
            self.doc = fitz.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Cannot Open PDF", "Failed to open %s:\n%s" % (os.path.basename(path), exc))
            return
        if len(self.doc) == 0:
            QMessageBox.warning(self, "Empty PDF", "The selected PDF has 0 pages.")
            return

        self.page_index = 0
        self.zoom_factor = 1.0
        self.zoom_label.setText("Fit")
        self.autodetect_btn.setEnabled(True)
        self.export_btn.setEnabled(True)

        if auto_detect:
            plat = self._current_platform()
            if plat == "custom":
                self.detect_label.setText("Custom Crop mode — drag box directly on preview")
            else:
                self.run_autodetect(override_platform=None if plat == "auto" else plat)

        self._update_nav()
        self._render_current_page()

    # ------------------------------------------------------------------
    # Detection & signals
    # ------------------------------------------------------------------

    def _on_platform_change(self, plat: str) -> None:
        if self.doc is None:
            if plat in PRESETS:
                self.invoice_rect = PRESETS[plat]["invoice"]
                self.label_rect = PRESETS[plat]["label"]
                self._sync_spins()
            return
        if plat == "custom":
            self.auto_per_page_cb.setChecked(False)
            self.detect_label.setText("Custom Crop mode — drag box directly on preview")
            self._push_boxes_to_canvas()
        elif plat == "auto":
            self.auto_per_page_cb.setChecked(True)
            self.run_autodetect()
        else:
            self.auto_per_page_cb.setChecked(True)
            self.run_autodetect(override_platform=plat)

    def run_autodetect(self, override_platform: Optional[str] = None) -> None:
        if self.doc is None:
            return
        page = self.doc[self.page_index]
        plat = override_platform or (
            detect_platform(self.doc) if self._current_platform() == "auto" else self._current_platform()
        )
        self.detected_platform = plat
        det = detect_regions_on_page(page, plat)
        self.invoice_rect = det["invoice_rect"]
        self.label_rect = det["label_rect"]

        if det["page_type"] == "invoice":
            self.rb_box_inv.setChecked(True)
        elif det["page_type"] == "label":
            self.rb_box_lbl.setChecked(True)

        plat_name = PRESETS.get(plat, PRESETS["custom"])["label_name"]
        self.detect_label.setText(
            "Detected: %s  •  Page is '%s'  •  %s (%s confidence)"
            % (plat_name, det["page_type"], det["method"], str(det["confidence"]).upper())
        )
        self._sync_spins()
        self._push_boxes_to_canvas()

    def _on_target_change(self, target: str) -> None:
        if target == "invoice":
            self.export_btn.setText("Cut Out && Save Invoice PDF...")
            self.rb_box_inv.setChecked(True)
        elif target == "label":
            self.export_btn.setText("Cut Out && Save Label PDF...")
            self.rb_box_lbl.setChecked(True)
        elif target == "split_files":
            self.export_btn.setText("Save Invoices && Labels (2 PDFs)...")
        else:
            self.export_btn.setText("Cut Out && Save Both PDF...")
        self._sync_spins()
        self._push_boxes_to_canvas()

    def _on_scope_change(self, scope: str) -> None:
        self.range_entry.setEnabled(scope == "range")

    def _on_canvas_rect_changed(self, key: str, rect: tuple) -> None:
        if key == "invoice":
            self.invoice_rect = rect
            if not self.rb_box_inv.isChecked():
                self.rb_box_inv.setChecked(True)
        else:
            self.label_rect = rect
            if not self.rb_box_lbl.isChecked():
                self.rb_box_lbl.setChecked(True)
        self._sync_spins()

    def _on_manual_edit_finished(self, key: str) -> None:
        self.auto_per_page_cb.setChecked(False)
        self.detect_label.setText(
            "Manual %s crop box active — applies your exact box on export (click Auto-Detect to reset)"
            % ("INVOICE" if key == "invoice" else "LABEL")
        )

    # ------------------------------------------------------------------
    # Navigation & rendering
    # ------------------------------------------------------------------

    def prev_page(self) -> None:
        if self.doc is None or self.page_index <= 0:
            return
        self.page_index -= 1
        self._after_page_change()

    def next_page(self) -> None:
        if self.doc is None or self.page_index >= len(self.doc) - 1:
            return
        self.page_index += 1
        self._after_page_change()

    def _after_page_change(self) -> None:
        self._update_nav()
        if self.auto_per_page_cb.isChecked() and self._current_platform() != "custom":
            self.run_autodetect()
        self._render_current_page()

    def _update_nav(self) -> None:
        if self.doc is None:
            self.prev_btn.setEnabled(False)
            self.next_btn.setEnabled(False)
            self.page_label.setText("No PDF loaded")
            return
        n = len(self.doc)
        self.page_label.setText("Page %d / %d" % (self.page_index + 1, n))
        self.prev_btn.setEnabled(self.page_index > 0)
        self.next_btn.setEnabled(self.page_index < n - 1)

    def adjust_zoom(self, delta: float) -> None:
        if self.doc is None:
            return
        self.zoom_factor = clamp(self.zoom_factor + delta, 0.5, 2.4)
        self.zoom_label.setText("%d%%" % int(round(self.zoom_factor * 100)))
        self._render_current_page()

    def reset_zoom(self) -> None:
        if self.doc is None:
            return
        self.zoom_factor = 1.0
        self.zoom_label.setText("Fit")
        self._render_current_page()

    def _render_current_page(self) -> None:
        if self.doc is None:
            self.canvas.clear_page()
            return
        page = self.doc[self.page_index]
        self.canvas.set_page(page, self.zoom_factor)
        self._push_boxes_to_canvas()

        pr = page.rect
        total_files = len(self.file_paths)
        cur_name = os.path.basename(self.file_paths[self.active_file_index])
        self.status_label.setText(
            "%s (%d file%s)  •  Page %d of %d  •  Source: %.0f × %.0f mm  •  100%% Local Processing"
            % (
                cur_name,
                total_files,
                "s" if total_files != 1 else "",
                self.page_index + 1,
                len(self.doc),
                pr.width / PT_PER_MM,
                pr.height / PT_PER_MM,
            )
        )

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export_pdfs(self) -> None:
        if not self.file_paths or (self._worker is not None and self._worker.isRunning()):
            return

        target = self._current_target()
        first_base = os.path.splitext(os.path.basename(self.file_paths[0]))[0]
        first_dir = os.path.dirname(os.path.abspath(self.file_paths[0]))

        split_inv_path = None
        split_lbl_path = None

        if target == "split_files":
            out_dir = QFileDialog.getExistingDirectory(
                self, "Select folder to save Invoices & Labels PDFs", first_dir
            )
            if not out_dir:
                return
            split_inv_path = os.path.join(out_dir, first_base + "_invoices.pdf")
            split_lbl_path = os.path.join(out_dir, first_base + "_labels.pdf")
            out_path = split_inv_path
        else:
            suffix = (
                "_invoices.pdf"
                if target == "invoice"
                else ("_labels.pdf" if target == "label" else "_cropped.pdf")
            )
            out_path, _ = QFileDialog.getSaveFileName(
                self,
                "Save Cropped PDF As",
                os.path.join(first_dir, first_base + suffix),
                "PDF files (*.pdf)",
            )
            if not out_path:
                return

        fmt_code = FORMAT_OPTIONS[self.format_combo.currentIndex()][1]
        rot_deg = int(self.rotate_combo.currentText().replace("°", "").strip())

        params = {
            "file_paths": list(self.file_paths),
            "output_path": out_path,
            "target": target,
            "platform": self._current_platform(),
            "invoice_rect": self.invoice_rect,
            "label_rect": self.label_rect,
            "apply_scope": self._current_scope(),
            "current_page_index": self.page_index,
            "page_range_str": self.range_entry.text(),
            "auto_per_page": bool(self.auto_per_page_cb.isChecked()),
            "page_format": fmt_code,
            "margin_mm": float(self.margin_spin.value()),
            "rotate_deg": rot_deg,
            "draw_border": bool(self.border_cb.isChecked()),
            "split_invoice_path": split_inv_path,
            "split_label_path": split_lbl_path,
        }

        self.export_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_label.setText("Starting...")

        self._worker = ExportWorker(params)
        self._worker.progress.connect(self._on_export_progress)
        self._worker.finished_ok.connect(self._on_export_ok)
        self._worker.failed.connect(self._on_export_fail)
        self._worker.start()

    def _on_export_progress(self, pct: float, msg: str) -> None:
        self.progress_bar.setValue(int(pct))
        self.progress_label.setText(msg)

    def _on_export_ok(self, summary: dict) -> None:
        self.export_btn.setEnabled(True)
        self.progress_bar.setValue(100)
        outputs = summary["outputs"]
        pages_out = summary["pages_written"]
        self.progress_label.setText("Done! Saved %d page(s)." % pages_out)

        files_txt = "\n".join("• " + p for p in outputs)
        reply = QMessageBox.question(
            self,
            "Export Complete",
            "Cropped PDF saved successfully!\n\n"
            "Invoices cut out: %d\n"
            "Labels cut out: %d\n"
            "Output pages written: %d\n\n"
            "Saved to:\n%s\n\n"
            "Open output folder now?"
            % (summary["invoices"], summary["labels"], pages_out, files_txt),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply == QMessageBox.Yes:
            _open_path_in_os(outputs[0])

    def _on_export_fail(self, msg: str) -> None:
        self.export_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.progress_label.setText("Export failed.")
        QMessageBox.critical(self, "Export Failed", msg)

    def _on_main_tab_changed(self, idx: int) -> None:
        if hasattr(self, "pdf_actions_widget"):
            self.pdf_actions_widget.setVisible(idx == 0)
        if not hasattr(self, "status_label"):
            return
        if idx == 1:
            self.status_label.setText(
                "Meesho Image Generator  •  100% Offline  •  RGB JPG / PNG  •  Volumetric Weight Check Included"
            )
        else:
            self.status_label.setText("100% offline • Zero uploads • Windows 7 SP1+ & macOS compatible")

    def closeEvent(self, event) -> None:
        self._close_doc()
        if hasattr(self, "meesho_tab"):
            self.meesho_tab.cleanup_temp_files()
        for path in self._temp_files:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass
        super().closeEvent(event)


class PDFCropperApp:
    """Thin launcher wrapper matching main.py."""

    def __init__(self) -> None:
        # Enable crisp HiDPI scaling on Qt5 (Windows 7+/10/11 & macOS Retina)
        try:
            QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
            QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
        except Exception:
            pass
        self.app = QApplication(sys.argv)
        self.app.setApplicationName("Flipkart & Amazon PDF Label / Invoice Cropper")
        self.window = PDFCropperWindow()

    def run(self) -> None:
        self.window.show()
        sys.exit(self.app.exec_())

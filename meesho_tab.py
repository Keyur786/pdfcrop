# -*- coding: utf-8 -*-
"""
PyQt5 Tab Widget for the Offline Meesho Low-Shipping / Catalog Image Generator.

100% local, zero credits, zero browser extensions, zero extra DLLs on Windows 7.
"""

import os
import random
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QDragEnterEvent, QDropEvent, QFont, QImage, QPixmap
from PyQt5.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from image_generator import (
    BG_MODES,
    BORDER_STYLES,
    CANVAS_PRESETS,
    calculate_shipping_weight,
    create_sample_product_image,
    encode_image_bytes,
    export_variants_to_folder,
    export_variants_to_zip,
    generate_variant_configs,
    load_image_safe,
    render_variant,
)


SWATCH_COLORS = [
    "#ffffff",
    "#e2e8f0",
    "#0f172a",
    "#059669",
    "#2563eb",
    "#d97706",
    "#be185d",
    "#4f46e5",
]


def _open_folder_os(path: str) -> None:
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


class VariantCard(QFrame):
    """Compact preview card displaying one generated image variant with checkbox & KB size."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        qimg: QImage,
        is_original: bool = False,
        selectable: bool = True,
        kb_good: bool = True,
    ) -> None:
        super().__init__()
        self.setObjectName("variantCard")
        self.setStyleSheet(
            "QFrame#variantCard { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; }"
            "QFrame#variantCard QLabel, QFrame#variantCard QCheckBox { background-color: transparent; border: none; }"
        )
        self.setFixedWidth(226)

        vl = QVBoxLayout(self)
        vl.setContentsMargins(10, 10, 10, 10)
        vl.setSpacing(6)

        thumb = QLabel()
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setFixedSize(198, 198)
        thumb.setStyleSheet("background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 4px;")
        pm = QPixmap.fromImage(qimg).scaled(194, 194, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        thumb.setPixmap(pm)
        vl.addWidget(thumb)

        if selectable:
            self.checkbox = QCheckBox(title)
            self.checkbox.setChecked(True)
            f = QFont(self.checkbox.font())
            f.setBold(True)
            f.setPointSize(11)
            self.checkbox.setFont(f)
            vl.addWidget(self.checkbox)
        else:
            self.checkbox = None
            lbl = QLabel(title)
            f = QFont(lbl.font())
            f.setBold(True)
            lbl.setFont(f)
            lbl.setStyleSheet("color: #334155;")
            vl.addWidget(lbl)

        sub = QLabel(subtitle)
        sub_color = "#64748b" if is_original else ("#059669" if kb_good else "#d97706")
        sub.setStyleSheet("color: %s; font-size: 11px; font-weight: 600;" % sub_color)
        vl.addWidget(sub)


class MeeshoDropArea(QScrollArea):
    """Scrollable preview area that also accepts drag-and-drop image files."""

    filesDropped = pyqtSignal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self.setWidgetResizable(True)
        self.setStyleSheet("QScrollArea { background-color: #dde3ec; border: none; }")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp")):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = []
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if os.path.isfile(p) and p.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp")):
                paths.append(p)
        if paths:
            self.filesDropped.emit(paths)


class MeeshoImageGeneratorTab(QWidget):
    """Complete Offline Meesho Low-Shipping / Catalog Image Variant Generator."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.image_paths: List[str] = []
        self.active_image_index: int = 0
        self.src_image: Optional[QImage] = None
        self.generated_items: List[Tuple[str, QImage, VariantCard]] = []
        self._temp_files: List[str] = []
        self._seed: int = 42

        self.border_color: str = "#e2e8f0"
        self.bg_color: str = "#f8fafc"
        self.bg_color_2: str = "#e2e8f0"

        self._build_ui()
        self._update_weight_calc()

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- Left preview pane ----
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)

        # Toolbar
        tb = QFrame()
        tb.setObjectName("toolbarBar")
        tb.setFixedHeight(44)
        tbl = QHBoxLayout(tb)
        tbl.setContentsMargins(10, 0, 10, 0)
        tbl.setSpacing(6)

        btn_add = QPushButton("+ Add Image(s)")
        btn_add.setObjectName("primaryBtn")
        btn_add.clicked.connect(self.open_images)
        tbl.addWidget(btn_add)

        self.img_combo = QComboBox()
        self.img_combo.setMinimumWidth(150)
        self.img_combo.setEnabled(False)
        self.img_combo.currentIndexChanged.connect(self._on_image_combo_changed)
        tbl.addWidget(self.img_combo)

        btn_sample = QPushButton("Sample Product")
        btn_sample.clicked.connect(self.load_sample_product)
        tbl.addWidget(btn_sample)

        self.btn_shuffle = QPushButton("Shuffle Variants")
        self.btn_shuffle.setEnabled(False)
        self.btn_shuffle.clicked.connect(self.shuffle_variants)
        tbl.addWidget(self.btn_shuffle)

        tbl.addStretch(1)

        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self.clear_images)
        tbl.addWidget(btn_clear)
        left.addWidget(tb)

        # Honest info banner
        banner = QFrame()
        banner.setObjectName("detectBanner")
        banner.setFixedHeight(30)
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(14, 0, 14, 0)
        b_lbl = QLabel(
            "Offline Meesho Catalog Variant Generator — RGB JPG • Clean padding, borders & size compression"
        )
        b_lbl.setObjectName("detectText")
        bl.addWidget(b_lbl)
        bl.addStretch(1)
        b_hint = QLabel("Drag & drop JPG / PNG photos below")
        b_hint.setObjectName("detectHint")
        bl.addWidget(b_hint)
        left.addWidget(banner)

        # Scrollable variant grid area
        self.scroll_area = MeeshoDropArea()
        self.scroll_area.filesDropped.connect(self.load_image_paths)

        self.grid_container = QWidget()
        self.grid_container.setStyleSheet("background-color: #dde3ec;")
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(20, 20, 20, 20)
        self.grid_layout.setSpacing(16)
        self.scroll_area.setWidget(self.grid_container)
        left.addWidget(self.scroll_area, 1)

        outer.addLayout(left, 1)

        # ---- Right sidebar ----
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(346)
        s_outer = QVBoxLayout(sidebar)
        s_outer.setContentsMargins(0, 0, 0, 0)
        s_outer.setSpacing(0)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc_w = QWidget()
        sc_w.setStyleSheet("background-color: #ffffff;")
        self._build_sidebar(sc_w)
        sc.setWidget(sc_w)
        s_outer.addWidget(sc, 1)

        # Export footer
        footer = QFrame()
        footer.setObjectName("sidebarFooter")
        fl = QVBoxLayout(footer)
        fl.setContentsMargins(14, 10, 14, 10)
        fl.setSpacing(6)

        self.export_info_lbl = QLabel("Load a product image to generate variants.")
        self.export_info_lbl.setObjectName("muted")
        fl.addWidget(self.export_info_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_save_folder = QPushButton("Save to Folder...")
        self.btn_save_folder.setObjectName("exportBtn")
        self.btn_save_folder.setEnabled(False)
        self.btn_save_folder.clicked.connect(self.save_to_folder)
        btn_row.addWidget(self.btn_save_folder, 1)

        self.btn_save_zip = QPushButton("Save .ZIP...")
        self.btn_save_zip.setEnabled(False)
        self.btn_save_zip.clicked.connect(self.save_to_zip)
        btn_row.addWidget(self.btn_save_zip)
        fl.addLayout(btn_row)

        s_outer.addWidget(footer)
        outer.addWidget(sidebar)

        self._render_empty_state()

    def _add_sec(self, layout: QVBoxLayout, text: str) -> None:
        lbl = QLabel(text)
        lbl.setObjectName("sectionTitle")
        layout.addWidget(lbl)

    def _add_div(self, layout: QVBoxLayout) -> None:
        d = QFrame()
        d.setProperty("class", "divider")
        layout.addSpacing(3)
        layout.addWidget(d)
        layout.addSpacing(3)

    def _build_sidebar(self, parent: QWidget) -> None:
        vl = QVBoxLayout(parent)
        vl.setContentsMargins(14, 10, 14, 12)
        vl.setSpacing(5)

        # 1. Canvas Size
        self._add_sec(vl, "1. CANVAS SIZE (MEESHO PRESET)")
        self.size_combo = QComboBox()
        for label, _w, _h in CANVAS_PRESETS:
            self.size_combo.addItem(label)
        self.size_combo.currentIndexChanged.connect(self._on_size_preset_changed)
        vl.addWidget(self.size_combo)

        dim_row = QHBoxLayout()
        dim_row.addWidget(QLabel("W:"))
        self.custom_w_spin = QSpinBox()
        self.custom_w_spin.setRange(300, 4000)
        self.custom_w_spin.setValue(1000)
        self.custom_w_spin.setEnabled(False)
        self.custom_w_spin.valueChanged.connect(self.regenerate_preview)
        dim_row.addWidget(self.custom_w_spin)
        dim_row.addWidget(QLabel("H:"))
        self.custom_h_spin = QSpinBox()
        self.custom_h_spin.setRange(300, 4000)
        self.custom_h_spin.setValue(1000)
        self.custom_h_spin.setEnabled(False)
        self.custom_h_spin.valueChanged.connect(self.regenerate_preview)
        dim_row.addWidget(self.custom_h_spin)
        dim_row.addWidget(QLabel("px"))
        vl.addLayout(dim_row)

        self._add_div(vl)

        # 2. Framing & Border
        self._add_sec(vl, "2. PADDING, SCALE & BORDER")
        sc_row = QHBoxLayout()
        sc_row.addWidget(QLabel("Product Scale:"))
        self.scale_val_lbl = QLabel("75%")
        self.scale_val_lbl.setStyleSheet("font-weight: 700; color: #3730a3;")
        sc_row.addWidget(self.scale_val_lbl)
        sc_row.addStretch(1)
        vl.addLayout(sc_row)

        self.scale_slider = QSlider(Qt.Horizontal)
        self.scale_slider.setRange(40, 100)
        self.scale_slider.setValue(75)
        self.scale_slider.valueChanged.connect(self._on_scale_changed)
        vl.addWidget(self.scale_slider)

        b_row = QHBoxLayout()
        b_row.addWidget(QLabel("Style:"))
        self.border_style_combo = QComboBox()
        for label, _code in BORDER_STYLES:
            self.border_style_combo.addItem(label)
        self.border_style_combo.currentIndexChanged.connect(self.regenerate_preview)
        b_row.addWidget(self.border_style_combo, 1)
        b_row.addWidget(QLabel("Width:"))
        self.border_w_spin = QSpinBox()
        self.border_w_spin.setRange(0, 80)
        self.border_w_spin.setValue(16)
        self.border_w_spin.valueChanged.connect(self.regenerate_preview)
        b_row.addWidget(self.border_w_spin)
        vl.addLayout(b_row)

        r_row = QHBoxLayout()
        r_row.addWidget(QLabel("Corner Radius:"))
        self.radius_spin = QSpinBox()
        self.radius_spin.setRange(0, 60)
        self.radius_spin.setValue(0)
        self.radius_spin.valueChanged.connect(self.regenerate_preview)
        r_row.addWidget(self.radius_spin)
        self.btn_border_color = QPushButton("Border Color")
        self.btn_border_color.clicked.connect(self._pick_border_color)
        r_row.addWidget(self.btn_border_color, 1)
        vl.addLayout(r_row)

        # Quick color swatches
        sw_row = QHBoxLayout()
        sw_row.setSpacing(4)
        for hex_c in SWATCH_COLORS:
            b = QPushButton()
            b.setFixedSize(22, 18)
            b.setToolTip(hex_c)
            b.setStyleSheet(
                "background-color: %s; border: 1px solid #94a3b8; border-radius: 3px;" % hex_c
            )
            b.clicked.connect(lambda _checked=False, c=hex_c: self._set_border_color(c))
            sw_row.addWidget(b)
        sw_row.addStretch(1)
        vl.addLayout(sw_row)

        self._add_div(vl)

        # 3. Background & Polish
        self._add_sec(vl, "3. BACKGROUND & IMAGE POLISH")
        bg_row = QHBoxLayout()
        self.bg_mode_combo = QComboBox()
        for label, _code in BG_MODES:
            self.bg_mode_combo.addItem(label)
        self.bg_mode_combo.currentIndexChanged.connect(self.regenerate_preview)
        bg_row.addWidget(self.bg_mode_combo, 1)
        self.btn_bg_color = QPushButton("Color")
        self.btn_bg_color.clicked.connect(self._pick_bg_color)
        bg_row.addWidget(self.btn_bg_color)
        vl.addLayout(bg_row)

        chk_row = QHBoxLayout()
        self.shadow_cb = QCheckBox("Soft shadow")
        self.shadow_cb.setChecked(True)
        self.shadow_cb.toggled.connect(self.regenerate_preview)
        chk_row.addWidget(self.shadow_cb)
        self.flip_cb = QCheckBox("Mirror flip")
        self.flip_cb.toggled.connect(self.regenerate_preview)
        chk_row.addWidget(self.flip_cb)
        vl.addLayout(chk_row)

        bc_grid = QGridLayout()
        bc_grid.addWidget(QLabel("Bright:"), 0, 0)
        self.bright_slider = QSlider(Qt.Horizontal)
        self.bright_slider.setRange(-30, 30)
        self.bright_slider.setValue(0)
        self.bright_slider.sliderReleased.connect(self.regenerate_preview)
        bc_grid.addWidget(self.bright_slider, 0, 1)
        bc_grid.addWidget(QLabel("Contrast:"), 1, 0)
        self.contrast_slider = QSlider(Qt.Horizontal)
        self.contrast_slider.setRange(-30, 30)
        self.contrast_slider.setValue(0)
        self.contrast_slider.sliderReleased.connect(self.regenerate_preview)
        bc_grid.addWidget(self.contrast_slider, 1, 1)
        vl.addLayout(bc_grid)

        self._add_div(vl)

        # 4. Bulk Variants Generator
        self._add_sec(vl, "4. GENERATE MULTIPLE VARIANTS")
        vc_row = QHBoxLayout()
        vc_row.addWidget(QLabel("Variants per image:"))
        self.variant_count_spin = QSpinBox()
        self.variant_count_spin.setRange(1, 12)
        self.variant_count_spin.setValue(6)
        self.variant_count_spin.valueChanged.connect(self.regenerate_preview)
        vc_row.addWidget(self.variant_count_spin)
        vc_row.addStretch(1)
        vl.addLayout(vc_row)

        v_grid = QGridLayout()
        v_grid.setHorizontalSpacing(8)
        v_grid.setVerticalSpacing(6)
        self.vary_scale_cb = QCheckBox("Vary padding/scale")
        self.vary_scale_cb.setChecked(True)
        self.vary_scale_cb.toggled.connect(self.regenerate_preview)
        self.vary_border_cb = QCheckBox("Vary border color")
        self.vary_border_cb.setChecked(True)
        self.vary_border_cb.toggled.connect(self.regenerate_preview)
        self.vary_bg_cb = QCheckBox("Vary studio BG")
        self.vary_bg_cb.setChecked(True)
        self.vary_bg_cb.toggled.connect(self.regenerate_preview)
        self.vary_radius_cb = QCheckBox("Vary corner radius")
        self.vary_radius_cb.toggled.connect(self.regenerate_preview)
        self.vary_rot_cb = QCheckBox("Micro-tilt (±0.9°)")
        self.vary_rot_cb.toggled.connect(self.regenerate_preview)
        self.vary_accent_cb = QCheckBox("Minimal corner dots")
        self.vary_accent_cb.toggled.connect(self.regenerate_preview)

        v_grid.addWidget(self.vary_scale_cb, 0, 0)
        v_grid.addWidget(self.vary_border_cb, 0, 1)
        v_grid.addWidget(self.vary_bg_cb, 1, 0)
        v_grid.addWidget(self.vary_radius_cb, 1, 1)
        v_grid.addWidget(self.vary_rot_cb, 2, 0)
        v_grid.addWidget(self.vary_accent_cb, 2, 1)
        vl.addLayout(v_grid)

        self._add_div(vl)

        # 5. Export settings
        self._add_sec(vl, "5. EXPORT FORMAT & COMPRESSION")
        ex_row = QHBoxLayout()
        self.fmt_combo = QComboBox()
        self.fmt_combo.addItems(["JPG (Recommended)", "PNG"])
        self.fmt_combo.currentIndexChanged.connect(self.regenerate_preview)
        ex_row.addWidget(self.fmt_combo, 1)
        ex_row.addWidget(QLabel("Q:"))
        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(50, 98)
        self.quality_spin.setValue(88)
        self.quality_spin.valueChanged.connect(self.regenerate_preview)
        ex_row.addWidget(self.quality_spin)
        vl.addLayout(ex_row)

        self.cap_kb_cb = QCheckBox("Auto-compress under 250 KB (Meesho limit)")
        self.cap_kb_cb.setChecked(True)
        self.cap_kb_cb.toggled.connect(self.regenerate_preview)
        vl.addWidget(self.cap_kb_cb)

        self._add_div(vl)

        # 6. Honest Volumetric Weight Calculator
        self._add_sec(vl, "6. ACTUAL SHIPPING WEIGHT CHECK")
        calc_box = QFrame()
        calc_box.setStyleSheet(
            "background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px;"
        )
        cl = QGridLayout(calc_box)
        cl.setContentsMargins(8, 8, 8, 8)
        cl.setSpacing(4)

        self.wt_l = self._make_wt_spin(18.0)
        self.wt_b = self._make_wt_spin(14.0)
        self.wt_h = self._make_wt_spin(4.0)
        self.wt_g = QDoubleSpinBox()
        self.wt_g.setRange(1.0, 50000.0)
        self.wt_g.setValue(220.0)
        self.wt_g.setSuffix(" g")
        self.wt_g.valueChanged.connect(self._update_weight_calc)

        cl.addWidget(QLabel("L (cm)"), 0, 0)
        cl.addWidget(self.wt_l, 0, 1)
        cl.addWidget(QLabel("B (cm)"), 0, 2)
        cl.addWidget(self.wt_b, 0, 3)
        cl.addWidget(QLabel("H (cm)"), 1, 0)
        cl.addWidget(self.wt_h, 1, 1)
        cl.addWidget(QLabel("Wt"), 1, 2)
        cl.addWidget(self.wt_g, 1, 3)

        self.wt_result_lbl = QLabel("")
        self.wt_result_lbl.setWordWrap(True)
        self.wt_result_lbl.setStyleSheet("color: #334155; font-size: 11px; font-weight: 600; border: none;")
        cl.addWidget(self.wt_result_lbl, 2, 0, 1, 4)

        vl.addWidget(calc_box)
        note = QLabel(
            "Note: Real courier charges depend on hub weight/dimensions (L×B×H÷5000). "
            "Borders improve framing & catalog compliance, not physical weight."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        vl.addWidget(note)
        vl.addStretch(1)

    def _make_wt_spin(self, val: float) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(1.0, 200.0)
        sp.setValue(val)
        sp.setDecimals(1)
        sp.valueChanged.connect(self._update_weight_calc)
        return sp

    def _update_weight_calc(self) -> None:
        res = calculate_shipping_weight(
            self.wt_l.value(), self.wt_b.value(), self.wt_h.value(), self.wt_g.value()
        )
        driver = "Volumetric" if res["is_volumetric_higher"] else "Actual"
        self.wt_result_lbl.setText(
            "Vol: %.0f g  •  Billable: %.0f g (%s)  •  Slab: %.0f g"
            % (res["volumetric_g"], res["billable_g"], driver, res["slab_g"])
        )

    # ------------------------------------------------------------------
    # Color & control handlers
    # ------------------------------------------------------------------

    def _on_size_preset_changed(self, idx: int) -> None:
        is_custom = idx == len(CANVAS_PRESETS) - 1
        self.custom_w_spin.setEnabled(is_custom)
        self.custom_h_spin.setEnabled(is_custom)
        if not is_custom:
            self.custom_w_spin.blockSignals(True)
            self.custom_h_spin.blockSignals(True)
            self.custom_w_spin.setValue(CANVAS_PRESETS[idx][1])
            self.custom_h_spin.setValue(CANVAS_PRESETS[idx][2])
            self.custom_w_spin.blockSignals(False)
            self.custom_h_spin.blockSignals(False)
        self.regenerate_preview()

    def _on_scale_changed(self, val: int) -> None:
        self.scale_val_lbl.setText("%d%%" % val)
        self.regenerate_preview()

    def _pick_border_color(self) -> None:
        col = QColorDialog.getColor(QColor(self.border_color), self, "Pick Border Color")
        if col.isValid():
            self._set_border_color(col.name())

    def _set_border_color(self, hex_color: str) -> None:
        self.border_color = hex_color
        self.btn_border_color.setStyleSheet(
            "border-left: 10px solid %s;" % hex_color
        )
        self.regenerate_preview()

    def _pick_bg_color(self) -> None:
        col = QColorDialog.getColor(QColor(self.bg_color), self, "Pick Background Color")
        if col.isValid():
            self.bg_color = col.name()
            self.bg_color_2 = col.darker(108).name()
            self.regenerate_preview()

    # ------------------------------------------------------------------
    # Image loading
    # ------------------------------------------------------------------

    def open_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Product Image(s)",
            "",
            "Images (*.jpg *.jpeg *.png *.bmp *.webp);;All files (*.*)",
        )
        if paths:
            self.load_image_paths(paths)

    def load_sample_product(self) -> None:
        fd, path = tempfile.mkstemp(prefix="meesho_sample_", suffix=".jpg")
        os.close(fd)
        self._temp_files.append(path)
        create_sample_product_image(path)
        self.load_image_paths([path])

    def load_image_paths(self, paths: List[str]) -> None:
        valid = [p for p in paths if os.path.isfile(p)]
        if not valid:
            return
        self.image_paths = valid
        self.active_image_index = 0
        self.img_combo.blockSignals(True)
        self.img_combo.clear()
        for p in valid:
            self.img_combo.addItem(os.path.basename(p))
        self.img_combo.setCurrentIndex(0)
        self.img_combo.setEnabled(len(valid) > 1)
        self.img_combo.blockSignals(False)
        self._open_active_image()

    def _on_image_combo_changed(self, idx: int) -> None:
        if 0 <= idx < len(self.image_paths):
            self.active_image_index = idx
            self._open_active_image()

    def _open_active_image(self) -> None:
        path = self.image_paths[self.active_image_index]
        try:
            self.src_image = load_image_safe(path)
        except Exception as exc:
            QMessageBox.critical(self, "Cannot Open Image", str(exc))
            return
        self.btn_shuffle.setEnabled(True)
        self.btn_save_folder.setEnabled(True)
        self.btn_save_zip.setEnabled(True)
        self.regenerate_preview()

    def clear_images(self) -> None:
        self.image_paths = []
        self.active_image_index = 0
        self.src_image = None
        self.generated_items = []
        self.img_combo.clear()
        self.img_combo.setEnabled(False)
        self.btn_shuffle.setEnabled(False)
        self.btn_save_folder.setEnabled(False)
        self.btn_save_zip.setEnabled(False)
        self.export_info_lbl.setText("Load a product image to generate variants.")
        self._render_empty_state()

    def shuffle_variants(self) -> None:
        self._seed = random.randint(1, 999999)
        self.regenerate_preview()

    # ------------------------------------------------------------------
    # Rendering preview grid
    # ------------------------------------------------------------------

    def _clear_grid(self) -> None:
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _render_empty_state(self) -> None:
        self._clear_grid()
        card = QFrame()
        card.setFixedSize(490, 245)
        card.setStyleSheet(
            "background-color: #ffffff; border: 2px dashed #94a3b8; border-radius: 14px;"
        )
        vl = QVBoxLayout(card)
        vl.setAlignment(Qt.AlignCenter)
        vl.setSpacing(10)

        t1 = QLabel("🖼  Meesho Image Generator")
        t1.setAlignment(Qt.AlignCenter)
        t1.setStyleSheet("border: none; font-size: 20px; font-weight: 700; color: #3730a3;")
        vl.addWidget(t1)

        t2 = QLabel(
            "Add or drag & drop product photos to generate clean, square/portrait\n"
            "Meesho catalog variants with custom borders, padding & RGB JPG compression."
        )
        t2.setAlignment(Qt.AlignCenter)
        t2.setStyleSheet("border: none; font-size: 12px; color: #475569;")
        vl.addWidget(t2)

        t3 = QLabel("No photo handy? Click  “Sample Product”  above.")
        t3.setAlignment(Qt.AlignCenter)
        t3.setStyleSheet("border: none; font-size: 12px; font-weight: 700; color: #059669;")
        vl.addWidget(t3)

        self.grid_layout.addWidget(card, 0, 0, alignment=Qt.AlignCenter)

    def _current_base_config(self) -> Dict[str, object]:
        return {
            "canvas_w": self.custom_w_spin.value(),
            "canvas_h": self.custom_h_spin.value(),
            "scale_pct": float(self.scale_slider.value()),
            "bg_mode": BG_MODES[self.bg_mode_combo.currentIndex()][1],
            "bg_color": self.bg_color,
            "bg_color_2": self.bg_color_2,
            "border_style": BORDER_STYLES[self.border_style_combo.currentIndex()][1],
            "border_width": self.border_w_spin.value(),
            "border_color": self.border_color,
            "corner_radius": self.radius_spin.value(),
            "soft_shadow": bool(self.shadow_cb.isChecked()),
            "flip_horizontal": bool(self.flip_cb.isChecked()),
            "brightness": self.bright_slider.value(),
            "contrast": self.contrast_slider.value(),
            "rotation_deg": 0.0,
            "corner_accent": False,
        }

    def _current_export_fmt(self) -> Tuple[str, int, Optional[int]]:
        fmt = "JPG" if self.fmt_combo.currentIndex() == 0 else "PNG"
        q = self.quality_spin.value()
        max_kb = 250 if (fmt == "JPG" and self.cap_kb_cb.isChecked()) else None
        return (fmt, q, max_kb)

    def regenerate_preview(self) -> None:
        if self.src_image is None:
            return
        self._clear_grid()
        self.generated_items = []

        fmt, q, max_kb = self._current_export_fmt()
        base_cfg = self._current_base_config()
        configs = generate_variant_configs(
            base_cfg,
            count=self.variant_count_spin.value(),
            vary_scale=self.vary_scale_cb.isChecked(),
            vary_border=self.vary_border_cb.isChecked(),
            vary_bg=self.vary_bg_cb.isChecked(),
            vary_radius=self.vary_radius_cb.isChecked(),
            vary_rotation=self.vary_rot_cb.isChecked(),
            vary_accent=self.vary_accent_cb.isChecked(),
            seed=self._seed,
        )

        # Card 0: Original Reference
        orig_path = self.image_paths[self.active_image_index]
        orig_kb = os.path.getsize(orig_path) / 1024.0 if os.path.exists(orig_path) else 0.0
        orig_card = VariantCard(
            "Original Photo",
            "%d × %d px  •  %.0f KB" % (self.src_image.width(), self.src_image.height(), orig_kb),
            self.src_image,
            is_original=True,
            selectable=False,
        )

        cols = 3
        self.grid_layout.addWidget(orig_card, 0, 0)

        stem_base = os.path.splitext(os.path.basename(orig_path))[0]
        for idx, cfg in enumerate(configs):
            render_kwargs = {k: v for k, v in cfg.items() if k != "label"}
            out_img = render_variant(self.src_image, **render_kwargs)
            data = encode_image_bytes(out_img, fmt=fmt, quality=q, max_kb=max_kb)
            kb = len(data) / 1024.0
            card = VariantCard(
                str(cfg["label"]),
                "%d × %d px  •  %.0f KB (%s)" % (out_img.width(), out_img.height(), kb, fmt),
                out_img,
                is_original=False,
                selectable=True,
                kb_good=(kb <= 260.0),
            )
            slot = idx + 1
            self.grid_layout.addWidget(card, slot // cols, slot % cols)
            stem = "%s_v%d" % (stem_base, idx + 1)
            self.generated_items.append((stem, out_img, card))

        self.grid_layout.setRowStretch((len(configs) + 1) // cols + 1, 1)
        self.export_info_lbl.setText(
            "Ready: %d variant(s) generated (%d file(s) loaded)."
            % (len(self.generated_items), len(self.image_paths))
        )

    # ------------------------------------------------------------------
    # Exporting (supports both active preview selection & batch images!)
    # ------------------------------------------------------------------

    def _collect_export_items(self) -> List[Tuple[str, QImage]]:
        if len(self.image_paths) <= 1:
            selected = []
            for stem, img, card in self.generated_items:
                if card.checkbox is None or card.checkbox.isChecked():
                    selected.append((stem, img))
            return selected

        # Batch mode: apply same variant configs to ALL loaded product images
        base_cfg = self._current_base_config()
        configs = generate_variant_configs(
            base_cfg,
            count=self.variant_count_spin.value(),
            vary_scale=self.vary_scale_cb.isChecked(),
            vary_border=self.vary_border_cb.isChecked(),
            vary_bg=self.vary_bg_cb.isChecked(),
            vary_radius=self.vary_radius_cb.isChecked(),
            vary_rotation=self.vary_rot_cb.isChecked(),
            vary_accent=self.vary_accent_cb.isChecked(),
            seed=self._seed,
        )
        # Keep only checked indices from preview
        checked_indices = [
            i for i, (_s, _im, card) in enumerate(self.generated_items)
            if card.checkbox is None or card.checkbox.isChecked()
        ]
        out_items = []
        for path in self.image_paths:
            src = load_image_safe(path)
            stem_base = os.path.splitext(os.path.basename(path))[0]
            for i in checked_indices:
                render_kwargs = {k: v for k, v in configs[i].items() if k != "label"}
                img = render_variant(src, **render_kwargs)
                out_items.append(("%s_v%d" % (stem_base, i + 1), img))
        return out_items

    def save_to_folder(self) -> None:
        items = self._collect_export_items()
        if not items:
            QMessageBox.warning(self, "No Variants Selected", "Please check at least one variant to save.")
            return
        start_dir = os.path.dirname(os.path.abspath(self.image_paths[0])) if self.image_paths else ""
        out_dir = QFileDialog.getExistingDirectory(self, "Select Folder to Save Variants", start_dir)
        if not out_dir:
            return
        fmt, q, max_kb = self._current_export_fmt()
        try:
            written = export_variants_to_folder(items, out_dir, fmt=fmt, quality=q, max_kb=max_kb)
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))
            return
        reply = QMessageBox.question(
            self,
            "Saved Successfully",
            "Saved %d catalog image variant(s) to:\n%s\n\nOpen folder now?" % (len(written), out_dir),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply == QMessageBox.Yes:
            _open_folder_os(out_dir)

    def save_to_zip(self) -> None:
        items = self._collect_export_items()
        if not items:
            QMessageBox.warning(self, "No Variants Selected", "Please check at least one variant to save.")
            return
        first_base = os.path.splitext(os.path.basename(self.image_paths[0]))[0]
        start_dir = os.path.dirname(os.path.abspath(self.image_paths[0]))
        zip_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Variants as ZIP",
            os.path.join(start_dir, first_base + "_meesho_variants.zip"),
            "ZIP Archive (*.zip)",
        )
        if not zip_path:
            return
        fmt, q, max_kb = self._current_export_fmt()
        try:
            count = export_variants_to_zip(items, zip_path, fmt=fmt, quality=q, max_kb=max_kb)
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))
            return
        reply = QMessageBox.question(
            self,
            "ZIP Created",
            "Saved %d catalog image variant(s) into:\n%s\n\nOpen folder now?" % (count, zip_path),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply == QMessageBox.Yes:
            _open_folder_os(zip_path)

    def cleanup_temp_files(self) -> None:
        for p in self._temp_files:
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass

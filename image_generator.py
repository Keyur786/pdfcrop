# -*- coding: utf-8 -*-
"""
Offline Meesho Catalog & Low-Shipping Image Variant Generator Engine.

Built purely on Python 3.8 + PyQt5 (QImage/QPainter) — zero extra DLLs or
dependencies (no Pillow/OpenCV needed), keeping Windows 7 builds tiny & reliable.

NOTE: Courier shipping charges on Meesho depend on physical scale weight vs.
volumetric weight ((L x B x H cm) / 5000). This tool creates clean, compliant
padded/bordered catalog variants (RGB JPEG, recommended dimensions & file sizes)
for faster catalog uploads and testing — and includes a real volumetric weight
calculator so sellers can optimize packaging accurately.
"""

import io
import math
import os
import random
import zipfile
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)


# Standard Meesho / Indian e-commerce catalog canvas sizes (width, height)
CANVAS_PRESETS = [
    ("1000 × 1000 px (1:1 Meesho Recommended)", 1000, 1000),
    ("1080 × 1080 px (1:1 Square HD)", 1080, 1080),
    ("1080 × 1440 px (3:4 Portrait)", 1080, 1440),
    ("1200 × 1600 px (3:4 High-Res)", 1200, 1600),
    ("1080 × 1350 px (4:5 Catalog)", 1080, 1350),
    ("Custom Size", 1000, 1000),
]

BORDER_STYLES = [
    ("Solid", "solid"),
    ("Double Frame", "double"),
    ("Dashed", "dashed"),
    ("None", "none"),
]

BG_MODES = [
    ("Pure White (#FFFFFF)", "white"),
    ("Solid Color", "solid"),
    ("Soft Studio Gradient", "gradient"),
]

# Tasteful studio palettes used when generating multiple clean catalog variants
STUDIO_BORDER_PALETTE = [
    "#ffffff",
    "#e2e8f0",
    "#cbd5e1",
    "#0f172a",
    "#059669",
    "#2563eb",
    "#d97706",
    "#be185d",
    "#4f46e5",
    "#0d9488",
]

STUDIO_GRADIENTS = [
    ("#ffffff", "#f1f5f9"),
    ("#f8fafc", "#e2e8f0"),
    ("#fffbeb", "#fef3c7"),
    ("#ecfdf5", "#d1fae5"),
    ("#eff6ff", "#dbeafe"),
    ("#fdf2f8", "#fce7f3"),
    ("#f5f3ff", "#ede9fe"),
    ("#f0fdfa", "#ccfbf1"),
]

STUDIO_SOLID_BGS = [
    "#ffffff",
    "#fafafa",
    "#f8fafc",
    "#f4f4f5",
    "#f0f9ff",
    "#fefce8",
    "#f0fdf4",
    "#fdf4ff",
]


def calculate_shipping_weight(
    length_cm: float,
    breadth_cm: float,
    height_cm: float,
    actual_weight_g: float,
    divisor: float = 5000.0,
) -> Dict[str, float]:
    """
    Calculate volumetric vs. actual weight and 500 g billing slab.
    Standard Indian courier volumetric formula: (L * B * H cm) / 5000 = kg.
    """
    l_cm = max(0.0, float(length_cm))
    b_cm = max(0.0, float(breadth_cm))
    h_cm = max(0.0, float(height_cm))
    act_g = max(0.0, float(actual_weight_g))

    vol_kg = (l_cm * b_cm * h_cm) / float(divisor) if divisor > 0 else 0.0
    vol_g = vol_kg * 1000.0
    billable_g = max(act_g, vol_g)
    slab_500g = int(math.ceil(billable_g / 500.0)) * 500 if billable_g > 0 else 0

    return {
        "actual_g": round(act_g, 1),
        "volumetric_g": round(vol_g, 1),
        "billable_g": round(billable_g, 1),
        "slab_g": float(slab_500g),
        "is_volumetric_higher": 1.0 if vol_g > act_g else 0.0,
    }


def load_image_safe(path: str) -> QImage:
    """Load an image file into an ARGB32 QImage for reliable painting."""
    img = QImage(path)
    if img.isNull():
        raise ValueError("Cannot open image file: %s" % path)
    return img.convertToFormat(QImage.Format_ARGB32_Premultiplied)


def _clamp_byte(val: float) -> int:
    if val < 0:
        return 0
    if val > 255:
        return 255
    return int(val)


def apply_brightness_contrast(
    img: QImage, brightness: int = 0, contrast: int = 0
) -> QImage:
    """
    Fast pure-Qt brightness (-30..+30) and contrast (-30..+30) adjustment
    using a precomputed 256-entry lookup table on a resized preview/export image.
    """
    if brightness == 0 and contrast == 0:
        return img

    b_shift = brightness * 2.0
    c_factor = (259.0 * (contrast * 2.0 + 255.0)) / (255.0 * (259.0 - contrast * 2.0))
    lut = [_clamp_byte(c_factor * (i - 128.0) + 128.0 + b_shift) for i in range(256)]

    out = img.convertToFormat(QImage.Format_ARGB32)
    w, h = out.width(), out.height()
    # Process scanlines directly via memoryview (fast even on Windows 7 Python 3.8)
    for y in range(h):
        ptr = out.scanLine(y)
        ptr.setsize(w * 4)
        row = bytearray(ptr)
        for idx in range(0, w * 4, 4):
            # Little-endian ARGB32 in Qt is B, G, R, A
            row[idx] = lut[row[idx]]
            row[idx + 1] = lut[row[idx + 1]]
            row[idx + 2] = lut[row[idx + 2]]
        ptr[:] = row
    return out.convertToFormat(QImage.Format_ARGB32_Premultiplied)


def render_variant(
    src_img: QImage,
    canvas_w: int = 1000,
    canvas_h: int = 1000,
    scale_pct: float = 75.0,
    bg_mode: str = "white",
    bg_color: str = "#ffffff",
    bg_color_2: str = "#e2e8f0",
    border_style: str = "solid",
    border_width: int = 16,
    border_color: str = "#e2e8f0",
    corner_radius: int = 0,
    soft_shadow: bool = False,
    rotation_deg: float = 0.0,
    flip_horizontal: bool = False,
    brightness: int = 0,
    contrast: int = 0,
    corner_accent: bool = False,
    accent_color: str = "#059669",
) -> QImage:
    """
    Render a single clean, studio-framed Meesho catalog image variant onto a RGB32 canvas.
    Preserves product aspect ratio without stretching or clipping.
    """
    cw = max(200, min(4000, int(canvas_w)))
    ch = max(200, min(4000, int(canvas_h)))
    scale = max(0.35, min(1.0, float(scale_pct) / 100.0))
    bw = max(0, min(120, int(border_width)))
    radius = max(0, min(120, int(corner_radius)))

    canvas = QImage(cw, ch, QImage.Format_RGB32)
    canvas.fill(QColor("#ffffff"))

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

    full_rect = QRectF(0.0, 0.0, float(cw), float(ch))

    # 1. Background fill
    if bg_mode == "gradient":
        grad = QLinearGradient(0.0, 0.0, float(cw), float(ch))
        grad.setColorAt(0.0, QColor(bg_color))
        grad.setColorAt(1.0, QColor(bg_color_2))
        painter.fillRect(full_rect, QBrush(grad))
    elif bg_mode == "solid":
        painter.fillRect(full_rect, QColor(bg_color))
    else:
        painter.fillRect(full_rect, QColor("#ffffff"))

    # 2. Compute safe inner product area inside border & padding
    safe_margin = float(bw) + 4.0 if border_style != "none" else 0.0
    max_w = max(40.0, (cw - safe_margin * 2.0) * scale)
    max_h = max(40.0, (ch - safe_margin * 2.0) * scale)

    src_w = float(max(1, src_img.width()))
    src_h = float(max(1, src_img.height()))
    fit = min(max_w / src_w, max_h / src_h)
    draw_w = src_w * fit
    draw_h = src_h * fit

    # Pre-scale image before brightness/contrast so pixel loop is super fast
    work_img = src_img.scaled(
        max(1, int(round(draw_w))),
        max(1, int(round(draw_h))),
        Qt.KeepAspectRatio,
        Qt.SmoothTransformation,
    )
    if flip_horizontal:
        work_img = work_img.mirrored(True, False)
    if brightness != 0 or contrast != 0:
        work_img = apply_brightness_contrast(work_img, brightness, contrast)

    w_draw = float(work_img.width())
    h_draw = float(work_img.height())
    dest_rect = QRectF(-w_draw / 2.0, -h_draw / 2.0, w_draw, h_draw)

    # 3. Draw centered product (with optional soft studio shadow, rounding, subtle angle)
    painter.save()
    painter.translate(cw / 2.0, ch / 2.0)
    if abs(rotation_deg) > 0.01:
        painter.rotate(rotation_deg)

    if soft_shadow:
        for i in range(4, 0, -1):
            offset = i * 3.0
            sh_rect = dest_rect.adjusted(-offset * 0.4, offset * 0.5, offset * 0.6, offset * 1.1)
            sh_color = QColor(15, 23, 42, 12 + (4 - i) * 6)
            painter.setPen(Qt.NoPen)
            painter.setBrush(sh_color)
            if radius > 0:
                painter.drawRoundedRect(sh_rect, radius * 0.6, radius * 0.6)
            else:
                painter.drawRect(sh_rect)

    if radius > 0:
        clip_path = QPainterPath()
        clip_path.addRoundedRect(dest_rect, radius * 0.6, radius * 0.6)
        painter.setClipPath(clip_path)

    painter.drawImage(dest_rect, work_img)
    painter.restore()

    # 4. Outer border frame
    if border_style != "none" and bw > 0:
        painter.setBrush(Qt.NoBrush)
        b_col = QColor(border_color)
        inset = bw / 2.0
        frame_rect = QRectF(inset, inset, cw - bw, ch - bw)

        if border_style == "solid":
            pen = QPen(b_col, float(bw), Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin)
            painter.setPen(pen)
            if radius > 0:
                painter.drawRoundedRect(frame_rect, radius, radius)
            else:
                painter.drawRect(frame_rect)
        elif border_style == "double":
            outer_w = max(2.0, bw * 0.42)
            inner_w = max(1.5, bw * 0.25)
            gap = max(4.0, bw * 0.35)
            r_outer = QRectF(outer_w / 2.0, outer_w / 2.0, cw - outer_w, ch - outer_w)
            r_inner = QRectF(outer_w + gap, outer_w + gap, cw - (outer_w + gap) * 2.0, ch - (outer_w + gap) * 2.0)
            painter.setPen(QPen(b_col, outer_w))
            if radius > 0:
                painter.drawRoundedRect(r_outer, radius, radius)
            else:
                painter.drawRect(r_outer)
            painter.setPen(QPen(b_col, inner_w))
            if radius > 0:
                painter.drawRoundedRect(r_inner, max(2.0, radius - gap), max(2.0, radius - gap))
            else:
                painter.drawRect(r_inner)
        elif border_style == "dashed":
            dash_w = max(2.0, min(14.0, bw * 0.55))
            pen = QPen(b_col, dash_w, Qt.CustomDashLine)
            pen.setDashPattern([4.0, 2.5])
            painter.setPen(pen)
            r_dash = QRectF(bw * 0.75, bw * 0.75, cw - bw * 1.5, ch - bw * 1.5)
            if radius > 0:
                painter.drawRoundedRect(r_dash, radius, radius)
            else:
                painter.drawRect(r_dash)

    # 5. Optional tiny decorative corner accent dots (minimal, off by default)
    if corner_accent:
        dot_r = max(5.0, min(14.0, cw * 0.011))
        pad = max(dot_r * 2.0, bw + dot_r * 1.6)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(accent_color))
        for cx, cy in (
            (pad, pad),
            (cw - pad, pad),
            (pad, ch - pad),
            (cw - pad, ch - pad),
        ):
            painter.drawEllipse(QPointF(cx, cy), dot_r, dot_r)

    painter.end()
    return canvas


def generate_variant_configs(
    base_config: Dict[str, object],
    count: int = 4,
    vary_scale: bool = True,
    vary_border: bool = True,
    vary_bg: bool = False,
    vary_radius: bool = False,
    vary_rotation: bool = False,
    vary_accent: bool = False,
    seed: Optional[int] = None,
) -> List[Dict[str, object]]:
    """
    Generate `count` distinct, clean catalog variant parameter dicts.
    Variant #1 always preserves the user's exact configured base style.
    """
    n = max(1, min(12, int(count)))
    rng = random.Random(seed)
    configs = [dict(base_config, label="Variant 1 (Base)")]

    styles_pool = ["solid", "double", "dashed"]
    for i in range(1, n):
        cfg = dict(base_config)
        tags = []

        if vary_scale:
            base_s = float(base_config.get("scale_pct", 75.0))
            delta = rng.choice([-14, -10, -6, 4, 8, 12])
            new_s = max(52.0, min(90.0, base_s + delta))
            cfg["scale_pct"] = round(new_s, 1)
            tags.append("%d%%" % int(round(new_s)))

        if vary_border:
            col = STUDIO_BORDER_PALETTE[(i + rng.randint(0, len(STUDIO_BORDER_PALETTE) - 1)) % len(STUDIO_BORDER_PALETTE)]
            b_style = rng.choice(styles_pool) if i % 2 == 0 else "solid"
            b_w = rng.choice([8, 12, 16, 22, 28])
            cfg["border_style"] = b_style
            cfg["border_width"] = b_w
            cfg["border_color"] = col
            tags.append(b_style)

        if vary_bg:
            if i % 2 == 0:
                c1, c2 = rng.choice(STUDIO_GRADIENTS)
                cfg["bg_mode"] = "gradient"
                cfg["bg_color"] = c1
                cfg["bg_color_2"] = c2
                tags.append("grad")
            else:
                cfg["bg_mode"] = "solid"
                cfg["bg_color"] = rng.choice(STUDIO_SOLID_BGS)
                tags.append("tint")

        if vary_radius:
            cfg["corner_radius"] = rng.choice([0, 12, 20, 32])

        if vary_rotation:
            cfg["rotation_deg"] = round(rng.uniform(-0.9, 0.9), 2)

        if vary_accent:
            cfg["corner_accent"] = True
            cfg["accent_color"] = rng.choice(["#059669", "#2563eb", "#d97706", "#4f46e5"])

        cfg["label"] = "Variant %d (%s)" % (i + 1, ", ".join(tags) if tags else "clean")
        configs.append(cfg)

    return configs


def encode_image_bytes(
    img: QImage,
    fmt: str = "JPG",
    quality: int = 88,
    max_kb: Optional[int] = None,
) -> bytes:
    """
    Encode a QImage to clean RGB JPEG (strips all EXIF/source metadata automatically)
    or PNG bytes. Optionally lowers JPEG quality iteratively to fit under `max_kb`.
    """
    out_fmt = "JPG" if fmt.upper() in ("JPG", "JPEG") else "PNG"
    q = max(40, min(98, int(quality)))
    rgb_img = img.convertToFormat(QImage.Format_RGB888) if out_fmt == "JPG" else img

    def _dump(cur_q: int) -> bytes:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        rgb_img.save(buf, out_fmt, cur_q if out_fmt == "JPG" else -1)
        data = bytes(buf.data())
        buf.close()
        return data

    data = _dump(q)
    if out_fmt == "JPG" and max_kb and max_kb > 20:
        limit = int(max_kb) * 1024
        cur_q = q
        while len(data) > limit and cur_q > 42:
            cur_q = max(42, cur_q - 6)
            data = _dump(cur_q)
    return data


def export_variants_to_folder(
    items: List[Tuple[str, QImage]],
    output_dir: str,
    fmt: str = "JPG",
    quality: int = 88,
    max_kb: Optional[int] = None,
) -> List[str]:
    """Save a list of (filename_stem, QImage) pairs into `output_dir`."""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    ext = ".jpg" if fmt.upper() in ("JPG", "JPEG") else ".png"
    written = []
    for stem, img in items:
        data = encode_image_bytes(img, fmt=fmt, quality=quality, max_kb=max_kb)
        out_path = os.path.join(output_dir, stem + ext)
        with open(out_path, "wb") as f:
            f.write(data)
        written.append(out_path)
    return written


def export_variants_to_zip(
    items: List[Tuple[str, QImage]],
    zip_path: str,
    fmt: str = "JPG",
    quality: int = 88,
    max_kb: Optional[int] = None,
) -> int:
    """Save a list of (filename_stem, QImage) pairs into a single ZIP archive."""
    ext = ".jpg" if fmt.upper() in ("JPG", "JPEG") else ".png"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for stem, img in items:
            data = encode_image_bytes(img, fmt=fmt, quality=quality, max_kb=max_kb)
            zf.writestr(stem + ext, data)
    return len(items)


def create_sample_product_image(output_path: str) -> str:
    """Generate a clean sample product photo (wireless earbuds box) for instant testing."""
    w, h = 900, 900
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor("#f8fafc"))

    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)

    # Soft studio backdrop
    grad = QLinearGradient(0, 0, 0, h)
    grad.setColorAt(0.0, QColor("#eef2f6"))
    grad.setColorAt(1.0, QColor("#dde4ee"))
    painter.fillRect(0, 0, w, h, QBrush(grad))

    # Ground shadow
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(15, 23, 42, 42))
    painter.drawEllipse(QRectF(210, 675, 480, 72))

    # Product case body (sleek matte white wireless earbuds case)
    case_rect = QRectF(230, 260, 440, 430)
    case_grad = QLinearGradient(230, 260, 670, 690)
    case_grad.setColorAt(0.0, QColor("#ffffff"))
    case_grad.setColorAt(1.0, QColor("#e2e8f0"))
    painter.setBrush(QBrush(case_grad))
    painter.setPen(QPen(QColor("#cbd5e1"), 3))
    painter.drawRoundedRect(case_rect, 110, 110)

    # Lid seam
    painter.setPen(QPen(QColor("#94a3b8"), 4))
    painter.drawLine(QPointF(235, 405), QPointF(665, 405))

    # Hinge bar
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#cbd5e1"))
    painter.drawRoundedRect(QRectF(365, 396, 170, 18), 9, 9)

    # Charging LED
    painter.setBrush(QColor("#10b981"))
    painter.drawEllipse(QPointF(450, 475), 11, 11)

    # Subtle accent ring
    painter.setPen(QPen(QColor("#4f46e5"), 6))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(QRectF(275, 530, 350, 100), 28, 28)

    # Product label band
    painter.setPen(QColor("#1e293b"))
    f = painter.font()
    f.setPointSize(28)
    f.setBold(True)
    painter.setFont(f)
    painter.drawText(QRectF(275, 530, 350, 100), Qt.AlignCenter, "PODS PRO")

    painter.end()
    img.save(output_path, "JPG", 92)
    return output_path

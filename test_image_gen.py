# -*- coding: utf-8 -*-
"""Automated unit tests for image_generator.py (Meesho Catalog & Variant Engine)."""

import os
import sys
import tempfile
import unittest
import zipfile

from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication

# Qt requires a QApplication instance before using fonts / QPainter text.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_APP = QApplication.instance() or QApplication(sys.argv)

from image_generator import (
    calculate_shipping_weight,
    create_sample_product_image,
    encode_image_bytes,
    export_variants_to_folder,
    export_variants_to_zip,
    generate_variant_configs,
    load_image_safe,
    render_variant,
)


class TestImageGenerator(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.sample_path = os.path.join(self.tmpdir.name, "product.jpg")
        create_sample_product_image(self.sample_path)
        self.src = load_image_safe(self.sample_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_sample_product_created(self) -> None:
        self.assertFalse(self.src.isNull())
        self.assertEqual(self.src.width(), 900)
        self.assertEqual(self.src.height(), 900)

    def test_shipping_weight_calculator(self) -> None:
        # 20 x 15 x 10 / 5000 = 0.6 kg = 600 g > actual 250 g -> 1000 g slab
        res = calculate_shipping_weight(20, 15, 10, 250)
        self.assertEqual(res["volumetric_g"], 600.0)
        self.assertEqual(res["billable_g"], 600.0)
        self.assertEqual(res["slab_g"], 1000.0)
        self.assertEqual(res["is_volumetric_higher"], 1.0)

        # Actual heavier than volumetric
        res2 = calculate_shipping_weight(10, 10, 5, 420)
        self.assertEqual(res2["volumetric_g"], 100.0)
        self.assertEqual(res2["billable_g"], 420.0)
        self.assertEqual(res2["slab_g"], 500.0)
        self.assertEqual(res2["is_volumetric_higher"], 0.0)

    def test_render_variant_dimensions_and_styles(self) -> None:
        for style in ("solid", "double", "dashed", "none"):
            for bg in ("white", "solid", "gradient"):
                out = render_variant(
                    self.src,
                    canvas_w=1000,
                    canvas_h=1000,
                    scale_pct=72.0,
                    bg_mode=bg,
                    bg_color="#f8fafc",
                    bg_color_2="#dbeafe",
                    border_style=style,
                    border_width=18,
                    border_color="#059669",
                    corner_radius=16,
                    soft_shadow=True,
                )
                self.assertEqual(out.width(), 1000)
                self.assertEqual(out.height(), 1000)

    def test_portrait_3_4_and_brightness(self) -> None:
        out = render_variant(
            self.src,
            canvas_w=1080,
            canvas_h=1440,
            scale_pct=75.0,
            brightness=10,
            contrast=8,
            flip_horizontal=True,
            rotation_deg=0.7,
            corner_accent=True,
        )
        self.assertEqual(out.width(), 1080)
        self.assertEqual(out.height(), 1440)

    def test_generate_variants_and_compression(self) -> None:
        base = {
            "canvas_w": 1000,
            "canvas_h": 1000,
            "scale_pct": 75.0,
            "bg_mode": "white",
            "bg_color": "#ffffff",
            "bg_color_2": "#e2e8f0",
            "border_style": "solid",
            "border_width": 16,
            "border_color": "#e2e8f0",
            "corner_radius": 0,
            "soft_shadow": True,
        }
        configs = generate_variant_configs(
            base,
            count=6,
            vary_scale=True,
            vary_border=True,
            vary_bg=True,
            vary_radius=True,
            vary_rotation=True,
            seed=123,
        )
        self.assertEqual(len(configs), 6)

        items = []
        for idx, cfg in enumerate(configs):
            kw = {k: v for k, v in cfg.items() if k != "label"}
            img = render_variant(self.src, **kw)
            jpg = encode_image_bytes(img, fmt="JPG", quality=88, max_kb=250)
            self.assertTrue(jpg.startswith(b"\xff\xd8"))  # Valid JPEG header
            self.assertLessEqual(len(jpg), 250 * 1024)
            items.append(("prod_v%d" % (idx + 1), img))

        # Test folder export
        out_dir = os.path.join(self.tmpdir.name, "variants")
        written = export_variants_to_folder(items, out_dir, fmt="JPG", quality=88, max_kb=250)
        self.assertEqual(len(written), 6)
        for p in written:
            self.assertTrue(os.path.exists(p))
            reloaded = QImage(p)
            self.assertFalse(reloaded.isNull())

        # Test ZIP export
        zip_path = os.path.join(self.tmpdir.name, "variants.zip")
        cnt = export_variants_to_zip(items, zip_path, fmt="JPG", quality=88, max_kb=250)
        self.assertEqual(cnt, 6)
        with zipfile.ZipFile(zip_path, "r") as zf:
            self.assertEqual(len(zf.namelist()), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)

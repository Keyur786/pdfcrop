# -*- coding: utf-8 -*-
"""Automated end-to-end tests for pdf_engine.py."""

import os
import tempfile
import unittest

import fitz

from pdf_engine import (
    create_sample_amazon_pdf,
    create_sample_flipkart_pdf,
    detect_platform,
    detect_regions_on_page,
    export_cropped_pdfs,
    parse_page_range,
)


class TestPDFEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.fk_pdf = os.path.join(self.tmpdir.name, "flipkart_orders.pdf")
        self.amz_pdf = os.path.join(self.tmpdir.name, "amazon_orders.pdf")
        create_sample_flipkart_pdf(self.fk_pdf, orders=3)
        create_sample_amazon_pdf(self.amz_pdf, orders=2)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_parse_page_range(self) -> None:
        self.assertEqual(parse_page_range("1-3, 5, 7-8", 10), [0, 1, 2, 4, 6, 7])
        self.assertEqual(parse_page_range("3-1", 5), [0, 1, 2])
        self.assertEqual(parse_page_range("", 4), [0, 1, 2, 3])
        self.assertEqual(parse_page_range("99", 5), [])

    def test_detect_platform(self) -> None:
        with fitz.open(self.fk_pdf) as d:
            self.assertEqual(detect_platform(d), "flipkart")
        with fitz.open(self.amz_pdf) as d:
            self.assertEqual(detect_platform(d), "amazon")

    def test_flipkart_region_detection(self) -> None:
        with fitz.open(self.fk_pdf) as d:
            det = detect_regions_on_page(d[0], "flipkart")
            self.assertEqual(det["page_type"], "combined")
            self.assertIn(det["confidence"], ("high", "medium"))
            inv = det["invoice_rect"]
            lbl = det["label_rect"]
            # Label should sit strictly above invoice
            self.assertLess(lbl[3], inv[1] + 0.02)
            # Invoice box should cover wide bottom half
            self.assertGreater(inv[2] - inv[0], 0.70)
            self.assertGreater(inv[1], 0.40)

    def test_flipkart_invoice_only_export(self) -> None:
        out = os.path.join(self.tmpdir.name, "fk_invoices.pdf")
        summary = export_cropped_pdfs(
            [self.fk_pdf],
            out,
            target="invoice",
            platform="auto",
            auto_per_page=True,
            page_format="fit",
            margin_mm=3.0,
        )
        self.assertEqual(summary["invoices"], 3)
        self.assertEqual(summary["labels"], 0)
        self.assertEqual(summary["pages_written"], 3)
        with fitz.open(out) as res:
            self.assertEqual(len(res), 3)
            txt = res[0].get_text("text")
            self.assertIn("Tax Invoice", txt)
            self.assertIn("Grand Total", txt)
            # Shipping label content should NOT be in the invoice cutout
            self.assertNotIn("E-KART LOGISTICS", txt)
            # Page height should be noticeably shorter than full A4 (842 pt)
            self.assertLess(res[0].rect.height, 520)

    def test_flipkart_label_only_thermal_export(self) -> None:
        out = os.path.join(self.tmpdir.name, "fk_labels_4x6.pdf")
        summary = export_cropped_pdfs(
            [self.fk_pdf],
            out,
            target="label",
            platform="flipkart",
            auto_per_page=True,
            page_format="thermal_4x6",
            margin_mm=2.0,
        )
        self.assertEqual(summary["labels"], 3)
        self.assertEqual(summary["pages_written"], 3)
        with fitz.open(out) as res:
            self.assertAlmostEqual(res[0].rect.width, 288.0, delta=1.0)
            self.assertAlmostEqual(res[0].rect.height, 432.0, delta=1.0)
            txt = res[0].get_text("text")
            self.assertIn("E-KART LOGISTICS", txt)
            self.assertNotIn("Tax Invoice", txt)

    def test_amazon_invoice_only_auto_filter(self) -> None:
        out = os.path.join(self.tmpdir.name, "amz_invoices.pdf")
        summary = export_cropped_pdfs(
            [self.amz_pdf],
            out,
            target="invoice",
            platform="auto",
            auto_per_page=True,
            page_format="fit",
            margin_mm=3.0,
        )
        # Amazon sample has 4 pages (2 labels, 2 invoices) -> must output ONLY the 2 invoices
        self.assertEqual(summary["invoices"], 2)
        self.assertEqual(summary["pages_written"], 2)
        with fitz.open(out) as res:
            for p in res:
                txt = p.get_text("text")
                self.assertIn("Tax Invoice", txt)
                self.assertNotIn("EASY SHIP", txt)

    def test_split_files_export(self) -> None:
        inv_out = os.path.join(self.tmpdir.name, "split_inv.pdf")
        lbl_out = os.path.join(self.tmpdir.name, "split_lbl.pdf")
        summary = export_cropped_pdfs(
            [self.fk_pdf],
            inv_out,
            target="split_files",
            platform="flipkart",
            split_invoice_path=inv_out,
            split_label_path=lbl_out,
        )
        self.assertEqual(len(summary["outputs"]), 2)
        self.assertTrue(os.path.exists(inv_out))
        self.assertTrue(os.path.exists(lbl_out))
        with fitz.open(inv_out) as d1, fitz.open(lbl_out) as d2:
            self.assertEqual(len(d1), 3)
            self.assertEqual(len(d2), 3)

    def test_nup_4_tiling(self) -> None:
        out = os.path.join(self.tmpdir.name, "fk_4up.pdf")
        summary = export_cropped_pdfs(
            [self.fk_pdf],
            out,
            target="invoice",
            platform="flipkart",
            page_format="nup_4",
            margin_mm=2.0,
        )
        # 3 invoices fit onto 1 A4 sheet in 4-up mode
        self.assertEqual(summary["invoices"], 3)
        self.assertEqual(summary["pages_written"], 1)
        with fitz.open(out) as res:
            txt = res[0].get_text("text")
            self.assertIn("OD430198271001", txt)
            self.assertIn("OD430198271002", txt)
            self.assertIn("OD430198271003", txt)

    def test_batch_multiple_pdfs_combined(self) -> None:
        out = os.path.join(self.tmpdir.name, "all_invoices.pdf")
        summary = export_cropped_pdfs(
            [self.fk_pdf, self.amz_pdf],
            out,
            target="invoice",
            platform="auto",
            auto_per_page=True,
            page_format="a5",
        )
        # 3 Flipkart invoices + 2 Amazon invoices = 5 invoices total
        self.assertEqual(summary["invoices"], 5)
        self.assertEqual(summary["pages_written"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)

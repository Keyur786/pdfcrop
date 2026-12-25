# -*- coding: utf-8 -*-
"""
PDF processing engine for Flipkart, Amazon, and Meesho shipping label / invoice cropping.

Strictly compatible with Python 3.8 (last official Python supporting Windows 7)
and PyMuPDF (fitz) >= 1.22.0 (1.24.11 is the final release supporting Python 3.8).
"""

import os
import re
from typing import Callable, Dict, List, Optional, Tuple

import fitz  # PyMuPDF

# Points per millimeter (1 inch = 72 pt = 25.4 mm)
PT_PER_MM = 72.0 / 25.4

# Standard page sizes in points (width, height)
PAGE_SIZES_PT = {
    "a4": (595.28, 841.89),
    "a5": (419.53, 595.28),
    "thermal_4x6": (288.0, 432.0),  # 4 x 6 inches
}

# Normalized rectangle tuple: (x0, y0, x1, y1) in [0.0, 1.0], top-left origin
NormRect = Tuple[float, float, float, float]

# Fallback static presets when a page has no detectable text/gaps
PRESETS = {
    "flipkart": {
        "label_name": "Flipkart",
        "description": "Top half shipping label, bottom half Tax Invoice (A4)",
        "label": (0.26, 0.02, 0.74, 0.45),
        "invoice": (0.02, 0.46, 0.98, 0.98),
        "mode": "combined",
    },
    "amazon": {
        "label_name": "Amazon",
        "description": "Auto-detects 2-page (Label + Invoice) or 1-page combined PDF",
        "label": (0.03, 0.02, 0.97, 0.48),
        "invoice": (0.03, 0.03, 0.97, 0.97),
        "mode": "auto",
    },
    "meesho": {
        "label_name": "Meesho",
        "description": "Top shipping label, bottom Tax Invoice (A4)",
        "label": (0.02, 0.01, 0.98, 0.44),
        "invoice": (0.02, 0.44, 0.98, 0.98),
        "mode": "combined",
    },
    "custom": {
        "label_name": "Custom Crop",
        "description": "Freehand drag crop rectangle on preview",
        "label": (0.03, 0.02, 0.97, 0.48),
        "invoice": (0.03, 0.50, 0.97, 0.97),
        "mode": "combined",
    },
}

# Keywords used for smart detection
_FLIPKART_KEYS = (
    "flipkart",
    "ekart",
    "e-kart",
    "instakart",
    "fmpp",
    "fmp",
    "hbd",
    "cpd",
    "surface",
    "flipkart wholesale",
    "ordered through flipkart",
)

_AMAZON_KEYS = (
    "amazon",
    "easy ship",
    "amazon seller",
    "asspl",
    "ats",
    "amazon transportation",
    "amazon.in",
    "amazon retail",
    "cloudtail",
    "appario",
)

_MEESHO_KEYS = (
    "meesho",
    "fashnear",
    "valmo",
    "meesho.com",
)

_INVOICE_KEYS = (
    "tax invoice",
    "invoice number",
    "invoice no",
    "invoice date",
    "invoice details",
    "sold by",
    "bill to",
    "billing address",
    "grand total",
    "total price",
    "total amount",
    "net total",
    "taxable value",
    "tax amount",
    "hsn",
    "gstin",
    "igst",
    "cgst",
    "sgst",
    "authorized signatory",
    "authorised signatory",
    "amount in words",
    "bill of supply",
    "whether tax is payable",
    "reverse charge",
    "pan no",
)

_LABEL_KEYS = (
    "awb",
    "tracking id",
    "waybill",
    "e-kart",
    "ekart",
    "cod",
    "prepaid",
    "shipping/customer address",
    "shipping address",
    "ship to",
    "delivery address",
    "deliver to",
    "not for resale",
    "courier",
    "delhivery",
    "bluedart",
    "xpressbees",
    "shadowfax",
    "dtdc",
    "easy ship",
    "return address",
    "undelivered",
    "if undelivered",
    "pickup",
    "surface",
    "air",
    "std",
    "priority",
    "route",
    "station",
    "zone",
    "sort",
)

_CUT_LINE_KEYS = (
    "cut here",
    "fold here",
    "detach here",
    "tear here",
    "---",
)


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def clamp_rect(rect: NormRect, min_size: float = 0.03) -> NormRect:
    x0, y0, x1, y1 = rect
    x0 = clamp(min(x0, x1), 0.0, 1.0 - min_size)
    y0 = clamp(min(y0, y1), 0.0, 1.0 - min_size)
    x1 = clamp(max(rect[0], rect[2]), x0 + min_size, 1.0)
    y1 = clamp(max(rect[1], rect[3]), y0 + min_size, 1.0)
    return (x0, y0, x1, y1)


def parse_page_range(spec: str, total_pages: int) -> List[int]:
    """Parse a 1-based page range string like '1-3, 5, 7-9' into sorted 0-based indices."""
    if total_pages <= 0:
        return []
    cleaned = (spec or "").strip()
    if not cleaned:
        return list(range(total_pages))

    result = set()
    parts = re.split(r"[,;\s]+", cleaned)
    for part in parts:
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                start = int(bounds[0]) if bounds[0].strip() else 1
                end = int(bounds[1]) if bounds[1].strip() else total_pages
            except ValueError:
                continue
            if start > end:
                start, end = end, start
            for p in range(max(1, start), min(total_pages, end) + 1):
                result.add(p - 1)
        else:
            try:
                p = int(part)
            except ValueError:
                continue
            if 1 <= p <= total_pages:
                result.add(p - 1)

    return sorted(result)


def _count_keyword_hits(text_lower: str, keywords: Tuple[str, ...]) -> int:
    hits = 0
    for kw in keywords:
        if kw in text_lower:
            hits += 1
    return hits


def detect_platform(doc: fitz.Document, sample_pages: int = 4) -> str:
    """Detect whether a PDF is from Flipkart, Amazon, Meesho, or Custom/Unknown."""
    if len(doc) == 0:
        return "custom"

    fk_score = 0
    amz_score = 0
    msh_score = 0
    pages_to_scan = min(len(doc), sample_pages)

    for i in range(pages_to_scan):
        text_lower = (doc[i].get_text("text") or "").lower()
        fk_score += _count_keyword_hits(text_lower, _FLIPKART_KEYS)
        amz_score += _count_keyword_hits(text_lower, _AMAZON_KEYS)
        msh_score += _count_keyword_hits(text_lower, _MEESHO_KEYS)

    best_score = max(fk_score, amz_score, msh_score)
    if best_score == 0:
        return "custom"
    if fk_score == best_score and fk_score >= amz_score and fk_score >= msh_score:
        return "flipkart"
    if amz_score == best_score and amz_score >= msh_score:
        return "amazon"
    return "meesho"


def classify_page(page: fitz.Page) -> str:
    """
    Classify a single PDF page as:
      - 'combined' : contains both shipping label and tax invoice on one page
      - 'invoice'  : mostly/only tax invoice
      - 'label'    : mostly/only shipping label
      - 'unknown'  : insufficient text (e.g. scanned image)
    """
    text_lower = (page.get_text("text") or "").lower()
    if len(text_lower.strip()) < 20:
        return "unknown"

    inv_hits = _count_keyword_hits(text_lower, _INVOICE_KEYS)
    lbl_hits = _count_keyword_hits(text_lower, _LABEL_KEYS)

    has_tax_invoice = "tax invoice" in text_lower or "bill of supply" in text_lower
    has_label_strong = any(
        k in text_lower
        for k in (
            "awb",
            "tracking id",
            "e-kart",
            "ekart",
            "shipping/customer address",
            "not for resale",
            "if undelivered",
            "easy ship",
            "waybill",
        )
    )

    # Check spatial separation between label-like and invoice-like blocks
    if (inv_hits >= 2 and lbl_hits >= 2) or (has_tax_invoice and has_label_strong):
        return "combined"
    if has_tax_invoice or (inv_hits >= 2 and lbl_hits <= 1):
        return "invoice"
    if has_label_strong or (lbl_hits >= 2 and inv_hits <= 1):
        return "label"
    return "combined" if (inv_hits > 0 and lbl_hits > 0) else "unknown"


def _find_horizontal_split_by_ink(
    page: fitz.Page, y_min_frac: float = 0.25, y_max_frac: float = 0.72
) -> Optional[float]:
    """
    Render a low-resolution grayscale bitmap to find the cleanest horizontal
    whitespace gap (or dashed separator) separating top label from bottom invoice.
    Returns normalized y coordinate in [0.0, 1.0], or None if no clear gap found.
    """
    try:
        mat = fitz.Matrix(0.35, 0.35)
        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csGRAY, alpha=False)
        w, h = pix.width, pix.height
        if w < 20 or h < 40:
            return None
        samples = pix.samples  # bytes, 1 byte per pixel (0=black, 255=white)

        row_ink = []
        for y in range(h):
            start = y * w
            row = samples[start : start + w]
            # Count dark pixels (threshold < 225)
            dark = 0
            for px in row:
                if px < 225:
                    dark += 1
            row_ink.append(dark / float(w))

        y0 = max(1, int(h * y_min_frac))
        y1 = min(h - 2, int(h * y_max_frac))

        # Find the longest contiguous band of nearly-blank rows (< 0.8% ink)
        best_start = -1
        best_len = 0
        cur_start = -1
        cur_len = 0

        for y in range(y0, y1):
            if row_ink[y] < 0.008:
                if cur_start < 0:
                    cur_start = y
                    cur_len = 1
                else:
                    cur_len += 1
                if cur_len > best_len:
                    best_len = cur_len
                    best_start = cur_start
            else:
                cur_start = -1
                cur_len = 0

        if best_len >= 4:
            split_y = (best_start + best_len / 2.0) / float(h)
            return split_y

        # Fallback: find minimum ink row using a small moving average
        win = 5
        min_val = 999.0
        min_y = -1
        for y in range(y0, y1 - win):
            avg = sum(row_ink[y : y + win]) / float(win)
            if avg < min_val:
                min_val = avg
                min_y = y + win / 2.0
        if min_y >= 0 and min_val < 0.025:
            return min_y / float(h)
    except Exception:
        return None
    return None


def _trim_ink_bounds(
    page: fitz.Page, region: NormRect, pad_frac: float = 0.012
) -> NormRect:
    """Tightly trim blank outer whitespace inside `region` using grayscale ink density."""
    try:
        pw, ph = page.rect.width, page.rect.height
        if pw <= 0 or ph <= 0:
            return region

        mat = fitz.Matrix(0.45, 0.45)
        pix = page.get_pixmap(matrix=mat, colorspace=fitz.csGRAY, alpha=False)
        w, h = pix.width, pix.height
        samples = pix.samples

        rx0 = max(0, int(region[0] * w))
        ry0 = max(0, int(region[1] * h))
        rx1 = min(w - 1, int(region[2] * w))
        ry1 = min(h - 1, int(region[3] * h))

        if rx1 - rx0 < 8 or ry1 - ry0 < 8:
            return region

        min_x = rx1
        max_x = rx0
        min_y = ry1
        max_y = ry0
        found = False

        for y in range(ry0, ry1 + 1):
            row_offset = y * w
            for x in range(rx0, rx1 + 1):
                if samples[row_offset + x] < 235:
                    found = True
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y

        if not found:
            return region

        nx0 = clamp(min_x / float(w) - pad_frac, region[0], 1.0)
        ny0 = clamp(min_y / float(h) - pad_frac, region[1], 1.0)
        nx1 = clamp((max_x + 1) / float(w) + pad_frac, 0.0, region[2])
        ny1 = clamp((max_y + 1) / float(h) + pad_frac, 0.0, region[3])

        # Also prevent over-shrinking tiny boxes
        if (nx1 - nx0) < 0.08 or (ny1 - ny0) < 0.08:
            return region
        return clamp_rect((nx0, ny0, nx1, ny1))
    except Exception:
        return region


def detect_regions_on_page(
    page: fitz.Page, platform: str = "auto"
) -> Dict[str, object]:
    """
    Detect shipping label and tax invoice normalized rectangles on a page.

    Returns dict:
      {
        "page_type": "combined" | "invoice" | "label" | "unknown",
        "label_rect": NormRect,
        "invoice_rect": NormRect,
        "split_y": Optional[float],
        "confidence": "high" | "medium" | "low",
        "method": str,
      }
    """
    pw = page.rect.width
    ph = page.rect.height
    if pw <= 0 or ph <= 0:
        return {
            "page_type": "unknown",
            "label_rect": (0.02, 0.02, 0.98, 0.48),
            "invoice_rect": (0.02, 0.50, 0.98, 0.98),
            "split_y": 0.49,
            "confidence": "low",
            "method": "default",
        }

    page_type = classify_page(page)
    preset = PRESETS.get(platform, PRESETS["flipkart"])

    # If Amazon/standalone page is purely an invoice or purely a label
    if page_type == "invoice":
        trimmed = _trim_ink_bounds(page, (0.0, 0.0, 1.0, 1.0), pad_frac=0.015)
        return {
            "page_type": "invoice",
            "label_rect": preset["label"],
            "invoice_rect": trimmed,
            "split_y": None,
            "confidence": "high",
            "method": "full-page invoice auto-trim",
        }

    if page_type == "label":
        trimmed = _trim_ink_bounds(page, (0.0, 0.0, 1.0, 1.0), pad_frac=0.015)
        return {
            "page_type": "label",
            "label_rect": trimmed,
            "invoice_rect": preset["invoice"],
            "split_y": None,
            "confidence": "high",
            "method": "full-page label auto-trim",
        }

    # Combined page (Flipkart / Meesho / combined Amazon): find split line!
    blocks = page.get_text("blocks") or []
    inv_top_candidates = []
    lbl_bottom_candidates = []
    cut_y_candidates = []

    for b in blocks:
        if len(b) < 5:
            continue
        bx0, by0, bx1, by1, btext = b[0], b[1], b[2], b[3], (b[4] or "").strip()
        if not btext:
            continue
        ny0 = by0 / ph
        ny1 = by1 / ph
        low = btext.lower()

        if any(k in low for k in _CUT_LINE_KEYS) and 0.25 <= ny0 <= 0.72:
            cut_y_candidates.append((ny0 + ny1) / 2.0)
            continue

        # Strong invoice start markers (especially "Tax Invoice")
        if "tax invoice" in low or "bill of supply" in low:
            if 0.22 <= ny0 <= 0.80:
                inv_top_candidates.append(ny0)
        elif _count_keyword_hits(low, _INVOICE_KEYS) >= 1 and ny0 >= 0.30:
            inv_top_candidates.append(ny0)

        # Label markers generally sit in upper region
        if _count_keyword_hits(low, _LABEL_KEYS) >= 1 and ny1 <= 0.65:
            lbl_bottom_candidates.append(ny1)

    split_y = None
    method = "preset"
    confidence = "low"

    # 1. Explicit "Cut here" text line (nudge slightly below accompanying dashed line)
    if cut_y_candidates:
        cut_y = cut_y_candidates[0]
        split_y = cut_y + 0.014
        try:
            for d in (page.get_drawings() or []):
                r = d.get("rect")
                if not r:
                    continue
                if r.width / pw >= 0.55 and r.height / ph <= 0.008:
                    ry = r.y1 / ph
                    if cut_y - 0.01 <= ry <= cut_y + 0.035:
                        split_y = max(split_y, ry + 0.008)
        except Exception:
            pass
        method = "cut-line text"
        confidence = "high"

    # 2. Vector horizontal divider line near the middle of the page
    if split_y is None:
        try:
            drawings = page.get_drawings() or []
            horiz_ys = []
            for d in drawings:
                r = d.get("rect")
                if not r:
                    continue
                rw = r.width / pw
                rh = r.height / ph
                ry = r.y0 / ph
                # Long horizontal thin line or dashed cut rule in middle band
                if rw >= 0.55 and rh <= 0.008 and 0.30 <= ry <= 0.66:
                    horiz_ys.append(ry)
            if horiz_ys:
                # Prefer line closest to 0.45-0.49 (Flipkart/Meesho norm) or right above "Tax Invoice"
                if inv_top_candidates:
                    target = min(inv_top_candidates)
                    above = [y for y in horiz_ys if y <= target + 0.015 and y >= target - 0.12]
                    if above:
                        split_y = max(above)
                        method = "divider line above Tax Invoice"
                        confidence = "high"
                if split_y is None:
                    split_y = min(horiz_ys, key=lambda y: abs(y - 0.46))
                    method = "horizontal divider line"
                    confidence = "medium"
        except Exception:
            pass

    # 3. Anchor text gap ("Tax Invoice" header vs lowest label block)
    if split_y is None and inv_top_candidates:
        inv_top = min(inv_top_candidates)
        below_lbl = [y for y in lbl_bottom_candidates if y < inv_top]
        if below_lbl:
            lbl_bot = max(below_lbl)
            split_y = (lbl_bot + inv_top) / 2.0
            method = "label/invoice text anchors"
            confidence = "high"
        else:
            split_y = max(0.25, inv_top - 0.025)
            method = "Tax Invoice header anchor"
            confidence = "medium"

    # 4. Pure visual whitespace gap (works even on scanned PDFs!)
    if split_y is None:
        gap_y = _find_horizontal_split_by_ink(page, 0.25, 0.72)
        if gap_y is not None:
            split_y = gap_y
            method = "whitespace gap scan"
            confidence = "medium"

    # 5. Final fallback to platform preset
    if split_y is None:
        split_y = (preset["label"][3] + preset["invoice"][1]) / 2.0
        method = "preset fallback"
        confidence = "low"

    split_y = clamp(split_y, 0.20, 0.80)

    # Tightly trim each half using actual page ink bounds
    raw_label = (0.0, 0.0, 1.0, max(0.18, split_y - 0.012))
    raw_invoice = (0.0, min(0.82, split_y + 0.008), 1.0, 1.0)

    label_rect = _trim_ink_bounds(page, raw_label, pad_frac=0.012)
    invoice_rect = _trim_ink_bounds(page, raw_invoice, pad_frac=0.012)

    return {
        "page_type": "combined",
        "label_rect": label_rect,
        "invoice_rect": invoice_rect,
        "split_y": split_y,
        "confidence": confidence,
        "method": method,
    }


def _place_clipped_region(
    out_doc: fitz.Document,
    src_doc: fitz.Document,
    src_page_index: int,
    norm_rect: NormRect,
    target_page: fitz.Page,
    dest_rect: fitz.Rect,
    margin_pt: float = 0.0,
    rotate_deg: int = 0,
    draw_border: bool = False,
) -> None:
    """
    Place a cropped vector region from src_doc[src_page_index] into target_page's dest_rect,
    preserving crisp vector text and scannable barcodes.
    """
    src_page = src_doc[src_page_index]
    pr = src_page.rect
    x0, y0, x1, y1 = clamp_rect(norm_rect)
    clip = fitz.Rect(
        pr.x0 + x0 * pr.width,
        pr.y0 + y0 * pr.height,
        pr.x0 + x1 * pr.width,
        pr.y0 + y1 * pr.height,
    )
    if clip.width < 4 or clip.height < 4:
        return

    inner = fitz.Rect(
        dest_rect.x0 + margin_pt,
        dest_rect.y0 + margin_pt,
        dest_rect.x1 - margin_pt,
        dest_rect.y1 - margin_pt,
    )
    if inner.width < 4 or inner.height < 4:
        inner = dest_rect

    # Scale proportionally & center inside inner rect
    target_page.show_pdf_page(
        inner,
        src_doc,
        src_page_index,
        clip=clip,
        rotate=rotate_deg,
        keep_proportion=True,
    )

    if draw_border:
        shape = target_page.new_shape()
        shape.draw_rect(dest_rect)
        shape.finish(color=(0.65, 0.65, 0.65), width=0.5, dashes="[3 3] 0")
        shape.commit()


def _build_output_pdf(
    items: List[Tuple[fitz.Document, int, NormRect]],
    output_path: str,
    page_format: str = "fit",
    margin_mm: float = 3.0,
    rotate_deg: int = 0,
    draw_border: bool = False,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> int:
    """
    Create a crisp vector PDF from a list of (src_doc, page_index, norm_rect).
    Returns number of pages written.
    """
    out_doc = fitz.open()
    margin_pt = max(0.0, margin_mm) * PT_PER_MM
    rotate_deg = rotate_deg % 360
    total = len(items)

    if total == 0:
        out_doc.close()
        raise ValueError("No pages matched your selected filter/range.")

    if page_format in ("nup_2", "nup_4"):
        a4_w, a4_h = PAGE_SIZES_PT["a4"]
        sheet_pad = 14.0  # ~5mm outer printer safe margin
        if page_format == "nup_2":
            cols, rows = 1, 2
        else:
            cols, rows = 2, 2
        per_sheet = cols * rows
        cell_w = (a4_w - sheet_pad * 2) / cols
        cell_h = (a4_h - sheet_pad * 2) / rows

        for idx, (src_doc, p_idx, nrect) in enumerate(items):
            slot = idx % per_sheet
            if slot == 0:
                target_page = out_doc.new_page(width=a4_w, height=a4_h)
            col = slot % cols
            row = slot // cols
            dx0 = sheet_pad + col * cell_w
            dy0 = sheet_pad + row * cell_h
            dest = fitz.Rect(dx0, dy0, dx0 + cell_w, dy0 + cell_h)
            _place_clipped_region(
                out_doc,
                src_doc,
                p_idx,
                nrect,
                target_page,
                dest,
                margin_pt=margin_pt,
                rotate_deg=rotate_deg,
                draw_border=draw_border or True,
            )
            if progress_cb:
                progress_cb(idx + 1, total, "Tiling item %d of %d..." % (idx + 1, total))
    else:
        for idx, (src_doc, p_idx, nrect) in enumerate(items):
            src_page = src_doc[p_idx]
            pr = src_page.rect
            x0, y0, x1, y1 = clamp_rect(nrect)
            clip_w = max(10.0, (x1 - x0) * pr.width)
            clip_h = max(10.0, (y1 - y0) * pr.height)

            if page_format == "fit":
                if rotate_deg in (90, 270):
                    pw = clip_h + margin_pt * 2
                    ph = clip_w + margin_pt * 2
                else:
                    pw = clip_w + margin_pt * 2
                    ph = clip_h + margin_pt * 2
                target_page = out_doc.new_page(width=pw, height=ph)
                dest = fitz.Rect(0, 0, pw, ph)
                _place_clipped_region(
                    out_doc,
                    src_doc,
                    p_idx,
                    nrect,
                    target_page,
                    dest,
                    margin_pt=margin_pt,
                    rotate_deg=rotate_deg,
                    draw_border=draw_border,
                )
            else:
                std_w, std_h = PAGE_SIZES_PT.get(page_format, PAGE_SIZES_PT["a4"])
                target_page = out_doc.new_page(width=std_w, height=std_h)
                dest = fitz.Rect(0, 0, std_w, std_h)
                _place_clipped_region(
                    out_doc,
                    src_doc,
                    p_idx,
                    nrect,
                    target_page,
                    dest,
                    margin_pt=margin_pt,
                    rotate_deg=rotate_deg,
                    draw_border=draw_border,
                )

            if progress_cb:
                progress_cb(idx + 1, total, "Cropping page %d of %d..." % (idx + 1, total))

    parent_dir = os.path.dirname(os.path.abspath(output_path))
    if parent_dir and not os.path.exists(parent_dir):
        os.makedirs(parent_dir)

    out_doc.save(output_path, garbage=3, deflate=True)
    pages_written = len(out_doc)
    out_doc.close()
    return pages_written


def export_cropped_pdfs(
    file_paths: List[str],
    output_path: str,
    target: str = "invoice",  # 'invoice' | 'label' | 'both_pages' | 'split_files'
    platform: str = "flipkart",
    invoice_rect: NormRect = (0.02, 0.46, 0.98, 0.98),
    label_rect: NormRect = (0.26, 0.02, 0.74, 0.45),
    apply_scope: str = "all",  # 'all' | 'odd' | 'even' | 'current' | 'range'
    current_page_index: int = 0,
    page_range_str: str = "",
    auto_per_page: bool = True,
    page_format: str = "fit",
    margin_mm: float = 3.0,
    rotate_deg: int = 0,
    draw_border: bool = False,
    split_invoice_path: Optional[str] = None,
    split_label_path: Optional[str] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, object]:
    """
    Process one or more input PDFs and export cropped vector PDF(s).

    Returns a summary dict with output paths, item counts, and page counts.
    """
    opened_docs = []
    invoice_items = []  # type: List[Tuple[fitz.Document, int, NormRect]]
    label_items = []  # type: List[Tuple[fitz.Document, int, NormRect]]
    combined_items = []  # type: List[Tuple[fitz.Document, int, NormRect]]

    try:
        total_pages_all = 0
        for path in file_paths:
            doc = fitz.open(path)
            opened_docs.append((path, doc))
            total_pages_all += len(doc)

        processed = 0
        for file_idx, (path, doc) in enumerate(opened_docs):
            n_pages = len(doc)
            if apply_scope == "all":
                selected = list(range(n_pages))
            elif apply_scope == "odd":
                selected = [i for i in range(n_pages) if (i + 1) % 2 == 1]
            elif apply_scope == "even":
                selected = [i for i in range(n_pages) if (i + 1) % 2 == 0]
            elif apply_scope == "current":
                if file_idx == 0 and 0 <= current_page_index < n_pages:
                    selected = [current_page_index]
                else:
                    selected = []
            elif apply_scope == "range":
                selected = parse_page_range(page_range_str, n_pages)
            else:
                selected = list(range(n_pages))

            effective_platform = (
                detect_platform(doc) if platform == "auto" else platform
            )

            for p_idx in selected:
                page = doc[p_idx]
                processed += 1
                if progress_cb:
                    progress_cb(
                        processed,
                        max(1, total_pages_all),
                        "Analyzing %s (page %d/%d)..."
                        % (os.path.basename(path), p_idx + 1, n_pages),
                    )

                det = None
                if auto_per_page:
                    det = detect_regions_on_page(page, effective_platform)
                    ptype = det["page_type"]
                else:
                    ptype = "combined"
                    if effective_platform == "amazon":
                        ptype = classify_page(page)

                # Decide which cutout(s) to take from this page
                wants_inv = target in ("invoice", "both_pages", "split_files")
                wants_lbl = target in ("label", "both_pages", "split_files")

                inv_box = invoice_rect
                lbl_box = label_rect
                if auto_per_page and det is not None and det["confidence"] in ("high", "medium"):
                    inv_box = det["invoice_rect"]
                    lbl_box = det["label_rect"]

                if ptype == "invoice":
                    if wants_inv:
                        # For pure invoice pages, prefer detected trimmed full page if auto_per_page
                        box = det["invoice_rect"] if (auto_per_page and det) else invoice_rect
                        invoice_items.append((doc, p_idx, box))
                        combined_items.append((doc, p_idx, box))
                elif ptype == "label":
                    if wants_lbl:
                        box = det["label_rect"] if (auto_per_page and det) else label_rect
                        label_items.append((doc, p_idx, box))
                        combined_items.append((doc, p_idx, box))
                else:
                    # Combined (Label + Invoice on same page) or unknown
                    if wants_lbl:
                        label_items.append((doc, p_idx, lbl_box))
                        if target == "both_pages":
                            combined_items.append((doc, p_idx, lbl_box))
                    if wants_inv:
                        invoice_items.append((doc, p_idx, inv_box))
                        if target in ("invoice", "both_pages"):
                            combined_items.append((doc, p_idx, inv_box))
                    if target == "label":
                        combined_items.append((doc, p_idx, lbl_box))

        outputs = []
        summary = {}

        if target == "invoice":
            if not invoice_items:
                raise ValueError(
                    "No invoice pages found in the selected pages/range."
                )
            pages_out = _build_output_pdf(
                invoice_items,
                output_path,
                page_format=page_format,
                margin_mm=margin_mm,
                rotate_deg=rotate_deg,
                draw_border=draw_border,
                progress_cb=progress_cb,
            )
            outputs.append(output_path)
            summary = {
                "outputs": outputs,
                "invoices": len(invoice_items),
                "labels": 0,
                "pages_written": pages_out,
            }
        elif target == "label":
            if not label_items:
                raise ValueError(
                    "No shipping label pages found in the selected pages/range."
                )
            pages_out = _build_output_pdf(
                label_items,
                output_path,
                page_format=page_format,
                margin_mm=margin_mm,
                rotate_deg=rotate_deg,
                draw_border=draw_border,
                progress_cb=progress_cb,
            )
            outputs.append(output_path)
            summary = {
                "outputs": outputs,
                "invoices": 0,
                "labels": len(label_items),
                "pages_written": pages_out,
            }
        elif target == "both_pages":
            if not combined_items:
                raise ValueError("No pages found to export.")
            pages_out = _build_output_pdf(
                combined_items,
                output_path,
                page_format=page_format,
                margin_mm=margin_mm,
                rotate_deg=rotate_deg,
                draw_border=draw_border,
                progress_cb=progress_cb,
            )
            outputs.append(output_path)
            summary = {
                "outputs": outputs,
                "invoices": len(invoice_items),
                "labels": len(label_items),
                "pages_written": pages_out,
            }
        elif target == "split_files":
            inv_out = split_invoice_path or output_path
            lbl_out = split_label_path
            if not lbl_out:
                base, ext = os.path.splitext(inv_out)
                lbl_out = base + "_labels" + (ext or ".pdf")
            pages_out = 0
            if invoice_items:
                pages_out += _build_output_pdf(
                    invoice_items,
                    inv_out,
                    page_format=page_format,
                    margin_mm=margin_mm,
                    rotate_deg=rotate_deg,
                    draw_border=draw_border,
                    progress_cb=progress_cb,
                )
                outputs.append(inv_out)
            if label_items:
                pages_out += _build_output_pdf(
                    label_items,
                    lbl_out,
                    page_format=page_format,
                    margin_mm=margin_mm,
                    rotate_deg=rotate_deg,
                    draw_border=draw_border,
                    progress_cb=progress_cb,
                )
                outputs.append(lbl_out)
            if not outputs:
                raise ValueError("No labels or invoices found to export.")
            summary = {
                "outputs": outputs,
                "invoices": len(invoice_items),
                "labels": len(label_items),
                "pages_written": pages_out,
            }
        else:
            raise ValueError("Unknown cutout target: %s" % target)

        return summary
    finally:
        for _, doc in opened_docs:
            try:
                doc.close()
            except Exception:
                pass


def _draw_fake_barcode(page: fitz.Page, x0: float, y0: float, w: float, h: float) -> None:
    """Draw a crisp vector barcode-like pattern for realistic sample PDFs."""
    shape = page.new_shape()
    pattern = [2, 1, 3, 1, 1, 2, 1, 2, 3, 1, 1, 1, 2, 2, 1, 3, 1, 2, 1, 1, 2, 3, 1, 2, 1]
    total_units = sum(pattern) * 2
    unit_w = w / float(total_units)
    cx = x0
    for idx, p in enumerate(pattern * 2):
        bw = p * unit_w
        if idx % 2 == 0:
            shape.draw_rect(fitz.Rect(cx, y0, cx + bw, y0 + h))
            shape.finish(color=None, fill=(0, 0, 0))
        cx += bw
    shape.commit()


def create_sample_flipkart_pdf(output_path: str, orders: int = 3) -> str:
    """Generate a realistic multi-order Flipkart A4 PDF (top label + bottom Tax Invoice)."""
    doc = fitz.open()
    w, h = PAGE_SIZES_PT["a4"]

    sample_orders = [
        ("OD430198271001", "Rahul Sharma", "Bengaluru, KA - 560034", "Wireless Mouse Pro", "WM-102", "84716060", 699.0),
        ("OD430198271002", "Priya Patel", "Ahmedabad, GJ - 380015", "Cotton Kurta Set (M)", "CK-204-M", "62044290", 1249.0),
        ("OD430198271003", "Amit Verma", "Lucknow, UP - 226010", "Stainless Steel Flask 1L", "SF-1000", "96170011", 549.0),
    ]

    for i in range(orders):
        oid, name, city, item, sku, hsn, price = sample_orders[i % len(sample_orders)]
        page = doc.new_page(width=w, height=h)

        # ---- Top Shipping Label (centered box typical of Flipkart) ----
        lb = fitz.Rect(160, 26, 435, 368)
        shape = page.new_shape()
        shape.draw_rect(lb)
        shape.finish(color=(0, 0, 0), width=1.1)
        shape.draw_line(fitz.Point(lb.x0, 74), fitz.Point(lb.x1, 74))
        shape.finish(color=(0, 0, 0), width=0.8)
        shape.draw_line(fitz.Point(lb.x0, 152), fitz.Point(lb.x1, 152))
        shape.finish(color=(0, 0, 0), width=0.8)
        shape.draw_line(fitz.Point(lb.x0, 240), fitz.Point(lb.x1, 240))
        shape.finish(color=(0, 0, 0), width=0.8)
        shape.commit()

        page.insert_text((lb.x0 + 12, 50), "E-KART LOGISTICS   |   STD   |   PREPAID", fontsize=10, fontname="helv")
        page.insert_text((lb.x0 + 12, 65), "Order ID: %s   AWB: FMPC00%d9481" % (oid, 12 + i), fontsize=8, fontname="helv")

        page.insert_text((lb.x0 + 12, 92), "Shipping/Customer Address:", fontsize=8, fontname="hebo")
        page.insert_text((lb.x0 + 12, 108), name, fontsize=10, fontname="hebo")
        page.insert_text((lb.x0 + 12, 122), "42 MG Road, Near Central Mall", fontsize=8.5, fontname="helv")
        page.insert_text((lb.x0 + 12, 136), city, fontsize=9, fontname="hebo")

        _draw_fake_barcode(page, lb.x0 + 24, 166, lb.width - 48, 48)
        page.insert_text((lb.x0 + 82, 229), "FMPC00%d9481" % (12 + i), fontsize=9, fontname="hebo")

        page.insert_text((lb.x0 + 12, 260), "Seller: Demo Retail Pvt Ltd (GSTIN: 29ABCDE1234F1Z5)", fontsize=7.5, fontname="helv")
        page.insert_text((lb.x0 + 12, 276), "SKU: %s   |   QTY: 1   |   Weight: 0.45 kg" % sku, fontsize=8, fontname="hebo")
        page.insert_text((lb.x0 + 12, 294), "HBD: 25-12  |  CPD: 28-12  |  Route: BLR/CTR/04", fontsize=7.5, fontname="helv")
        page.insert_text((lb.x0 + 12, 355), "Ordered through Flipkart  |  Not for resale", fontsize=7, fontname="helv")

        # ---- Cut here dashed line ----
        cut_y = 398
        shape = page.new_shape()
        shape.draw_line(fitz.Point(24, cut_y), fitz.Point(w - 24, cut_y))
        shape.finish(color=(0.4, 0.4, 0.4), width=0.8, dashes="[5 4] 0")
        shape.commit()
        page.insert_text((w / 2.0 - 24, cut_y - 4), "Cut here", fontsize=7, fontname="helv", color=(0.35, 0.35, 0.35))

        # ---- Bottom Tax Invoice (full width typical of Flipkart) ----
        inv_top = 424
        page.insert_text((32, inv_top + 14), "Tax Invoice", fontsize=14, fontname="hebo")
        page.insert_text((390, inv_top + 14), "Invoice No: FAINV-2026-0%d" % (101 + i), fontsize=9, fontname="hebo")
        page.insert_text((32, inv_top + 34), "Order ID: %s" % oid, fontsize=9, fontname="helv")
        page.insert_text((240, inv_top + 34), "Order Date: 25-12-2026", fontsize=9, fontname="helv")
        page.insert_text((390, inv_top + 34), "Invoice Date: 25-12-2026", fontsize=9, fontname="helv")

        page.insert_text((32, inv_top + 62), "Sold By:", fontsize=8.5, fontname="hebo")
        page.insert_text((32, inv_top + 76), "Demo Retail Pvt Ltd, Indiranagar, Bengaluru 560038", fontsize=8, fontname="helv")
        page.insert_text((32, inv_top + 90), "GSTIN: 29ABCDE1234F1Z5   PAN: ABCDE1234F", fontsize=8, fontname="helv")

        page.insert_text((320, inv_top + 62), "Bill To / Ship To:", fontsize=8.5, fontname="hebo")
        page.insert_text((320, inv_top + 76), name, fontsize=8.5, fontname="helv")
        page.insert_text((320, inv_top + 90), city, fontsize=8, fontname="helv")

        # Table header & row
        ty = inv_top + 118
        shape = page.new_shape()
        shape.draw_rect(fitz.Rect(30, ty, w - 30, ty + 24))
        shape.finish(color=(0, 0, 0), fill=(0.93, 0.94, 0.96), width=0.7)
        shape.draw_rect(fitz.Rect(30, ty + 24, w - 30, ty + 70))
        shape.finish(color=(0, 0, 0), width=0.7)
        shape.draw_rect(fitz.Rect(30, ty + 70, w - 30, ty + 98))
        shape.finish(color=(0, 0, 0), fill=(0.97, 0.97, 0.98), width=0.7)
        shape.commit()

        page.insert_text((38, ty + 16), "Product Description", fontsize=8.5, fontname="hebo")
        page.insert_text((260, ty + 16), "HSN", fontsize=8.5, fontname="hebo")
        page.insert_text((320, ty + 16), "Qty", fontsize=8.5, fontname="hebo")
        page.insert_text((370, ty + 16), "Taxable Value", fontsize=8.5, fontname="hebo")
        page.insert_text((445, ty + 16), "IGST 18%", fontsize=8.5, fontname="hebo")
        page.insert_text((512, ty + 16), "Total", fontsize=8.5, fontname="hebo")

        taxable = round(price / 1.18, 2)
        tax = round(price - taxable, 2)
        page.insert_text((38, ty + 48), "%s (SKU: %s)" % (item, sku), fontsize=8.5, fontname="helv")
        page.insert_text((260, ty + 48), hsn, fontsize=8.5, fontname="helv")
        page.insert_text((325, ty + 48), "1", fontsize=8.5, fontname="helv")
        page.insert_text((375, ty + 48), "Rs. %.2f" % taxable, fontsize=8.5, fontname="helv")
        page.insert_text((445, ty + 48), "Rs. %.2f" % tax, fontsize=8.5, fontname="helv")
        page.insert_text((505, ty + 48), "Rs. %.2f" % price, fontsize=8.5, fontname="hebo")

        page.insert_text((370, ty + 88), "Grand Total:", fontsize=9.5, fontname="hebo")
        page.insert_text((495, ty + 88), "Rs. %.2f" % price, fontsize=10, fontname="hebo")

        # Vary invoice footer height slightly across pages to demonstrate per-page smart crop
        extra = i * 42
        fy = ty + 150 + extra
        page.insert_text((32, fy), "Declaration: Goods sold are intended for end user consumption.", fontsize=7.5, fontname="helv")
        page.insert_text((395, fy + 28), "Authorized Signatory", fontsize=8.5, fontname="hebo")
        page.insert_text((395, fy + 42), "Demo Retail Pvt Ltd", fontsize=7.5, fontname="helv")

    doc.save(output_path)
    doc.close()
    return output_path


def create_sample_amazon_pdf(output_path: str, orders: int = 2) -> str:
    """Generate a realistic Amazon Seller Central 2-page-per-order PDF (Odd=Label, Even=Tax Invoice)."""
    doc = fitz.open()
    w, h = PAGE_SIZES_PT["a4"]

    sample_orders = [
        ("404-1298431-8839201", "Neha Kulkarni", "Pune, MH - 411038", "USB-C Fast Charger 65W", 1499.0),
        ("404-7745120-5591024", "Suresh Nair", "Kochi, KL - 682016", "Ceramic Coffee Mug Set", 899.0),
    ]

    for i in range(orders):
        oid, name, city, item, price = sample_orders[i % len(sample_orders)]

        # Odd page: Shipping Label
        p_lbl = doc.new_page(width=w, height=h)
        box = fitz.Rect(70, 56, w - 70, 465)
        shape = p_lbl.new_shape()
        shape.draw_rect(box)
        shape.finish(color=(0, 0, 0), width=1.4)
        shape.commit()

        p_lbl.insert_text((90, 92), "AMAZON.IN   |   EASY SHIP   |   ATS", fontsize=14, fontname="hebo")
        p_lbl.insert_text((90, 118), "AWB: 32948102%d49   |   PREPAID" % (i + 1), fontsize=10, fontname="hebo")
        _draw_fake_barcode(p_lbl, 95, 138, box.width - 50, 62)

        p_lbl.insert_text((90, 232), "Ship To:", fontsize=10, fontname="hebo")
        p_lbl.insert_text((90, 252), name, fontsize=13, fontname="hebo")
        p_lbl.insert_text((90, 272), "18 Park Avenue, Sector 7", fontsize=10, fontname="helv")
        p_lbl.insert_text((90, 290), city, fontsize=11, fontname="hebo")
        p_lbl.insert_text((90, 336), "Order ID: %s" % oid, fontsize=9.5, fontname="helv")
        p_lbl.insert_text((90, 356), "Return Address: Demo Seller Hub, Mumbai 400001", fontsize=8.5, fontname="helv")
        p_lbl.insert_text((90, 438), "If undelivered, please return to Amazon Transportation Services", fontsize=8, fontname="helv")

        # Even page: Tax Invoice
        p_inv = doc.new_page(width=w, height=h)
        p_inv.insert_text((42, 62), "Tax Invoice / Bill of Supply / Cash Memo", fontsize=15, fontname="hebo")
        p_inv.insert_text((42, 84), "Sold By: Demo Amazon Seller Pvt Ltd", fontsize=9.5, fontname="hebo")
        p_inv.insert_text((42, 100), "GSTIN: 27XYZAB5678C1Z9", fontsize=9, fontname="helv")
        p_inv.insert_text((360, 84), "Invoice Number: IN-AMZ-00%d" % (i + 1), fontsize=9.5, fontname="hebo")
        p_inv.insert_text((360, 100), "Order Number: %s" % oid, fontsize=9, fontname="helv")
        p_inv.insert_text((360, 116), "Invoice Date: 25.12.2026", fontsize=9, fontname="helv")

        p_inv.insert_text((42, 146), "Billing Address:", fontsize=9.5, fontname="hebo")
        p_inv.insert_text((42, 162), name + ", " + city, fontsize=9, fontname="helv")

        ty = 196
        shape = p_inv.new_shape()
        shape.draw_rect(fitz.Rect(42, ty, w - 42, ty + 26))
        shape.finish(color=(0, 0, 0), fill=(0.93, 0.94, 0.96), width=0.8)
        shape.draw_rect(fitz.Rect(42, ty + 26, w - 42, ty + 84))
        shape.finish(color=(0, 0, 0), width=0.8)
        shape.draw_rect(fitz.Rect(42, ty + 84, w - 42, ty + 114))
        shape.finish(color=(0, 0, 0), fill=(0.97, 0.97, 0.98), width=0.8)
        shape.commit()

        taxable = round(price / 1.18, 2)
        tax = round(price - taxable, 2)
        p_inv.insert_text((50, ty + 17), "Description", fontsize=9, fontname="hebo")
        p_inv.insert_text((300, ty + 17), "Unit Price", fontsize=9, fontname="hebo")
        p_inv.insert_text((385, ty + 17), "GST 18%", fontsize=9, fontname="hebo")
        p_inv.insert_text((475, ty + 17), "Total Amount", fontsize=9, fontname="hebo")

        p_inv.insert_text((50, ty + 54), item, fontsize=9.5, fontname="helv")
        p_inv.insert_text((300, ty + 54), "Rs. %.2f" % taxable, fontsize=9, fontname="helv")
        p_inv.insert_text((385, ty + 54), "Rs. %.2f" % tax, fontsize=9, fontname="helv")
        p_inv.insert_text((475, ty + 54), "Rs. %.2f" % price, fontsize=9.5, fontname="hebo")

        p_inv.insert_text((380, ty + 104), "TOTAL:", fontsize=10, fontname="hebo")
        p_inv.insert_text((475, ty + 104), "Rs. %.2f" % price, fontsize=10.5, fontname="hebo")

        p_inv.insert_text((370, ty + 176), "Authorized Signatory", fontsize=9.5, fontname="hebo")
        p_inv.insert_text((370, ty + 192), "Demo Amazon Seller Pvt Ltd", fontsize=8.5, fontname="helv")

    doc.save(output_path)
    doc.close()
    return output_path

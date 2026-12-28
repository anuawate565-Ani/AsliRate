"""JSON, formula-safe CSV, and Unicode TrueType PDF exports for AsliRate (F03).

Generates real, searchable vector PDF files with embedded Unicode TrueType fonts
so the Indian Rupee symbol (₹, U+20B9) renders cleanly across platforms when a
Unicode system font is available (with explicit ASCII 'Rs. ' fallback otherwise).
"""

from __future__ import annotations

import csv
import io
import json
import os
import struct
import zlib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from asli_rate.config import APR_CONVENTION, ENGINE_VERSION
from asli_rate.domain.enums import TaxStatus
from asli_rate.domain.schemas import Analysis, AnalyzeResponse, Offer
from asli_rate.engine.charges import amount as charge_amount_pre_tax
from asli_rate.engine.money import fmt_inr, fmt_pct
from asli_rate.narrate.templates import footer_text, render_flag_explanation, select_questions

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_FONT_CANDIDATES = (
    os.environ.get("ASLIRATE_PDF_FONT", "").strip(),
    str(Path(__file__).resolve().parent.parent.parent / "assets" / "fonts" / "DejaVuSans.ttf"),
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


def neutralize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection for untrusted text while keeping numeric types numeric."""
    if value is None:
        return ""
    if isinstance(value, (int, float, Decimal)):
        return value
    s = str(value)
    if s and s[0] in _FORMULA_PREFIXES:
        return "'" + s
    return s


def _money_str(val: Decimal | None, use_rupee: bool) -> str:
    if val is None:
        return "Not available"
    formatted = fmt_inr(val)
    return formatted if use_rupee else formatted.replace("₹", "Rs. ")


def _find_unicode_ttf() -> Path | None:
    for candidate in _FONT_CANDIDATES:
        if not candidate:
            continue
        p = Path(candidate)
        if p.is_file() and p.suffix.lower() == ".ttf":
            return p
    return None


def _export_meta_dict(
    response: AnalyzeResponse,
    *,
    offer_name: str,
    is_synthetic: bool,
    exported_at: str | None = None,
) -> dict[str, Any]:
    return {
        "offer_name": offer_name,
        "synthetic_sample": is_synthetic,
        "status": response.status,
        "reason_code": response.reason_code.value if response.reason_code else None,
        "engine_version": ENGINE_VERSION,
        "apr_convention": APR_CONVENTION,
        "exported_at_utc": exported_at or datetime.now(UTC).isoformat(),
        "disclaimer": (
            "Synthetic demonstration result — not a real lender offer. " if is_synthetic else ""
        )
        + "Estimate from the provided terms only. Not financial advice, a Key Facts Statement, "
        "lender APR, regulatory certification, or legal opinion.",
    }


def export_json_bytes(
    response: AnalyzeResponse,
    *,
    offer_name: str = "Loan offer",
    is_synthetic: bool = True,
    exported_at: str | None = None,
) -> bytes:
    """Export normalized, secret-free JSON preserving the engine schema contract."""
    payload = {
        "export_meta": _export_meta_dict(
            response, offer_name=offer_name, is_synthetic=is_synthetic, exported_at=exported_at
        ),
        "response": response.model_dump(mode="json"),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def export_csv_bytes(
    response: AnalyzeResponse,
    *,
    offer_name: str = "Loan offer",
    is_synthetic: bool = True,
    exported_at: str | None = None,
) -> bytes:
    """Export reconciled summary, charges, flags, and schedule to formula-safe CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    meta = _export_meta_dict(
        response, offer_name=offer_name, is_synthetic=is_synthetic, exported_at=exported_at
    )

    def row(*cells: Any) -> None:
        writer.writerow([neutralize_csv_cell(c) for c in cells])

    row("Section", "Field", "Value", "NumericValue", "Notes")
    row("Meta", "Offer Name", offer_name, "", "Synthetic sample" if is_synthetic else "User provided")
    row("Meta", "Synthetic Data", "Yes" if is_synthetic else "No", "", "")
    row("Meta", "Status", response.status, "", meta["reason_code"] or "")
    row("Meta", "Engine Version", ENGINE_VERSION, "", "")
    row("Meta", "APR Convention", APR_CONVENTION, "", "Nominal 12 x monthly IRR; distinct from effective annual rate")
    row("Meta", "Exported At (UTC)", meta["exported_at_utc"], "", "")
    row("Meta", "Disclaimer", meta["disclaimer"], "", "")

    offer: Offer | None = response.reconciliation.offer
    if offer is not None:
        row("Input", "Lender", offer.lender_name, "", offer.lender_category.value)
        row("Input", "Product Type", offer.product_type.value, "", "")
        row("Input", "Rate Basis", offer.rate.basis.value, "", offer.rate.rate_type.value)
        row("Input", "Stated Rate (%)", f"{offer.rate.headline_pct:.2f}", offer.rate.headline_pct, "Annual quoted rate")
        row("Input", "Principal (INR)", fmt_inr(offer.principal_rs), offer.principal_rs, "")
        row("Input", "Tenure (months)", str(offer.tenure_months), offer.tenure_months, "")
        row("Input", "Sanction Date", offer.sanction_date.isoformat(), "", "")
        row("Input", "First EMI Date", offer.first_emi_date.isoformat(), "", "")
        for idx, ch in enumerate(offer.charges, start=1):
            pre = charge_amount_pre_tax(ch, offer.principal_rs)
            row(
                "Charge",
                f"Charge {idx}: {ch.kind.value}",
                f"{ch.timing.value if ch.timing else 'unknown'} | tax={ch.tax.status.value}",
                pre,
                ch.label_text or "",
            )

    if response.analysis is not None:
        a: Analysis = response.analysis
        row("Result", "Verdict", a.verdict.value, "", "Educational heuristic")
        row("Result", "Principal (INR)", fmt_inr(a.principal_rs), a.principal_rs, "")
        row("Result", "Net Disbursal (INR)", fmt_inr(a.net_disbursal_rs), a.net_disbursal_rs, "")
        row("Result", "Total Repayable (INR)", fmt_inr(a.total_repayable_rs), a.total_repayable_rs, "")
        row("Result", "Total Interest (INR)", fmt_inr(a.interest_rs), a.interest_rs, "")
        row("Result", "Upfront Charges (INR)", fmt_inr(a.upfront_charges_rs), a.upfront_charges_rs, "")
        row("Result", "Financed Charges (INR)", fmt_inr(a.financed_charges_rs), a.financed_charges_rs, "")
        row("Result", "Disclosed GST (INR)", fmt_inr(a.gst_rs), a.gst_rs, "")
        row("Result", "Insurance (INR)", fmt_inr(a.insurance_rs), a.insurance_rs, "")
        row("Result", "All-in Cost (INR)", fmt_inr(a.all_in_cost_rs), a.all_in_cost_rs, "")
        row("Result", "AsliRate APR Estimate (% nominal 12x monthly IRR)", fmt_pct(a.asli_rate_apr_estimate_pct), a.asli_rate_apr_estimate_pct, a.apr_estimate_note)
        row("Result", "Effective Annual Rate (% (1+r)^12-1)", fmt_pct(a.effective_annual_pct), a.effective_annual_pct, "Separate diagnostic")
        row("Result", "Clean Loan Reference Rate (%)", fmt_pct(a.clean_loan_rate_reference_pct), a.clean_loan_rate_reference_pct, "")
        row("Result", "Structure Effect (INR)", fmt_inr(a.structure_effect_rs), a.structure_effect_rs, "")
        row("Result", "Add-on Effect (INR)", fmt_inr(a.addon_effect_rs), a.addon_effect_rs, "")
        row("Result", "Extra Cost vs Advertised (INR)", fmt_inr(a.extra_cost_vs_advertised_rs), a.extra_cost_vs_advertised_rs, "")
        if a.scenario_status == "computed" and a.scenario_cost_rs is not None:
            row("Scenario", "Stress Scenario Cost (INR)", fmt_inr(a.scenario_cost_rs), a.scenario_cost_rs, "Non-contractual stress assumption")
        if a.scenario_status == "computed" and a.scenario_apr_pct is not None:
            row("Scenario", "Stress Scenario APR (%)", fmt_pct(a.scenario_apr_pct), a.scenario_apr_pct, "Non-contractual stress assumption")

        for flag in a.flags:
            row(
                "Flag",
                flag.code.value,
                f"{flag.severity.value}: {render_flag_explanation(flag)}",
                flag.rupee_impact_rs if flag.rupee_impact_rs is not None else "",
                f"apr_impact_pp={flag.apr_impact_pp}" if flag.apr_impact_pp is not None else "",
            )

        if a.schedule:
            row("Schedule", "Month", "Due Date | Opening | Interest | Principal | Closing", "PaymentRs", "EventRs")
            for sr in a.schedule:
                row(
                    "Schedule",
                    str(sr.month),
                    f"{sr.due_date or ''} | open={sr.opening_rs} | int={sr.interest_rs} | prin={sr.principal_rs} | close={sr.closing_rs}",
                    sr.pay_rs,
                    sr.event_rs,
                )
    else:
        for iss in response.reconciliation.issues:
            row("Issue", iss.code.value, f"{iss.severity.value}: {iss.message}", "", iss.path)

    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# --- Minimal pure-Python Unicode TrueType PDF 1.4 writer ----------------------


class _TrueTypeMetrics:
    """Minimal TTF parser for cmap(fmt 4), head, hhea, OS/2, hmtx, post."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = path.read_bytes()
        tables: dict[bytes, tuple[int, int]] = {}
        num_tables = struct.unpack_from(">H", self.data, 4)[0]
        for i in range(num_tables):
            tag, _cs, off, length = struct.unpack_from(">4sIII", self.data, 12 + i * 16)
            tables[tag] = (off, length)
        self._tables = tables

        head_off = tables[b"head"][0]
        self.units_per_em = struct.unpack_from(">H", self.data, head_off + 18)[0]
        self.bbox = struct.unpack_from(">hhhh", self.data, head_off + 36)

        hhea_off = tables[b"hhea"][0]
        self.ascent = struct.unpack_from(">h", self.data, hhea_off + 4)[0]
        self.descent = struct.unpack_from(">h", self.data, hhea_off + 6)[0]
        self.num_hmetrics = struct.unpack_from(">H", self.data, hhea_off + 34)[0]

        maxp_off = tables[b"maxp"][0]
        self.num_glyphs = struct.unpack_from(">H", self.data, maxp_off + 4)[0]

        hmtx_off = tables[b"hmtx"][0]
        self._adv: list[int] = []
        last_adv = 600
        for g in range(self.num_glyphs):
            if g < self.num_hmetrics:
                last_adv = struct.unpack_from(">H", self.data, hmtx_off + g * 4)[0]
            self._adv.append(last_adv)

        self.cmap: dict[int, int] = self._parse_cmap_fmt4(tables[b"cmap"][0])
        self.has_rupee = 0x20B9 in self.cmap

    def _parse_cmap_fmt4(self, cmap_off: int) -> dict[int, int]:
        _ver, nsub = struct.unpack_from(">HH", self.data, cmap_off)
        chosen: int | None = None
        for i in range(nsub):
            pid, eid, soff = struct.unpack_from(">HHI", self.data, cmap_off + 4 + i * 8)
            st = cmap_off + soff
            fmt = struct.unpack_from(">H", self.data, st)[0]
            if fmt == 4 and (pid == 3 and eid in (1, 10) or pid == 0):
                chosen = st
                if pid == 3 and eid == 1:
                    break
        if chosen is None:
            return {}
        segx2 = struct.unpack_from(">H", self.data, chosen + 6)[0]
        sc = segx2 // 2
        end_codes = struct.unpack_from(f">{sc}H", self.data, chosen + 14)
        start_codes = struct.unpack_from(f">{sc}H", self.data, chosen + 16 + sc * 2)
        id_delta = struct.unpack_from(f">{sc}h", self.data, chosen + 16 + sc * 4)
        id_ro_pos = chosen + 16 + sc * 6
        id_ro = struct.unpack_from(f">{sc}H", self.data, id_ro_pos)
        mapping: dict[int, int] = {}
        for idx in range(sc):
            s = start_codes[idx]
            e = end_codes[idx]
            if s == 0xFFFF and e == 0xFFFF:
                break
            d = id_delta[idx]
            ro = id_ro[idx]
            for cp in range(s, e + 1):
                if ro == 0:
                    gid = (cp + d) & 0xFFFF
                else:
                    gpos = id_ro_pos + idx * 2 + ro + (cp - s) * 2
                    gid = struct.unpack_from(">H", self.data, gpos)[0]
                    if gid != 0:
                        gid = (gid + d) & 0xFFFF
                if gid != 0:
                    mapping[cp] = gid
        return mapping

    def glyph_width_1000(self, gid: int) -> int:
        if 0 <= gid < len(self._adv):
            return int(round(self._adv[gid] * 1000 / self.units_per_em))
        return 500

    def text_width_pt(self, text: str, size_pt: float) -> float:
        total = 0
        for ch in text:
            gid = self.cmap.get(ord(ch), 0)
            total += self.glyph_width_1000(gid)
        return total * size_pt / 1000.0

    def encode_hex(self, text: str, used_gids: dict[int, int]) -> str:
        parts: list[str] = []
        for ch in text:
            cp = ord(ch)
            gid = self.cmap.get(cp, self.cmap.get(ord("?"), 0))
            if gid not in used_gids:
                used_gids[gid] = cp
            parts.append(f"{gid:04X}")
        return "<" + "".join(parts) + ">"


def _pdf_escape_ascii(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return "(" + safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def _wrap_text(text: str, max_width_pt: float, size_pt: float, metrics: _TrueTypeMetrics | None) -> list[str]:
    if not text:
        return [""]
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]

    def width(s: str) -> float:
        if metrics is not None:
            return metrics.text_width_pt(s, size_pt)
        return len(s) * size_pt * 0.52

    for w in words[1:]:
        cand = cur + " " + w
        if width(cand) <= max_width_pt:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    # Break any overlong unbroken tokens
    final: list[str] = []
    for line in lines:
        if width(line) <= max_width_pt:
            final.append(line)
        else:
            chunk = ""
            for ch in line:
                if width(chunk + ch) > max_width_pt and chunk:
                    final.append(chunk)
                    chunk = ch
                else:
                    chunk += ch
            if chunk:
                final.append(chunk)
    return final


def _build_tounicode_cmap(used_gids: dict[int, int]) -> bytes:
    items = sorted(used_gids.items())
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Adobe-Identity-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
    ]
    chunk_size = 100
    for i in range(0, len(items), chunk_size):
        chunk = items[i : i + chunk_size]
        lines.append(f"{len(chunk)} beginbfchar")
        for gid, cp in chunk:
            lines.append(f"<{gid:04X}> <{cp:04X}>")
        lines.append("endbfchar")
    lines.extend(["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"])
    return "\n".join(lines).encode("ascii")


def _build_w_array(used_gids: dict[int, int], metrics: _TrueTypeMetrics) -> str:
    entries = []
    for gid in sorted(used_gids.keys()):
        entries.append(f"{gid} [{metrics.glyph_width_1000(gid)}]")
    return "[" + " ".join(entries) + "]"


def _assemble_pdf(pages_streams: list[bytes], metrics: _TrueTypeMetrics | None, used_gids: dict[int, int]) -> bytes:
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder
    pages_id = add_obj(b"")  # placeholder

    if metrics is not None:
        font_stream = zlib.compress(metrics.data, level=6)
        font_file_id = add_obj(
            f"<< /Length {len(font_stream)} /Length1 {len(metrics.data)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + font_stream
            + b"\nendstream"
        )
        scale = 1000.0 / metrics.units_per_em
        x0, y0, x1, y1 = (int(round(v * scale)) for v in metrics.bbox)
        asc = int(round(metrics.ascent * scale))
        dsc = int(round(metrics.descent * scale))
        font_desc_id = add_obj(
            (
                f"<< /Type /FontDescriptor /FontName /AsliRateUnicode /Flags 32 "
                f"/FontBBox [{x0} {y0} {x1} {y1}] /ItalicAngle 0 /Ascent {asc} /Descent {dsc} "
                f"/CapHeight {asc} /StemV 80 /FontFile2 {font_file_id} 0 R >>"
            ).encode("ascii")
        )
        w_str = _build_w_array(used_gids, metrics)
        cid_font_id = add_obj(
            (
                f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /AsliRateUnicode "
                f"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
                f"/FontDescriptor {font_desc_id} 0 R /CIDToGIDMap /Identity /DW 500 /W {w_str} >>"
            ).encode("ascii")
        )
        tounicode_bytes = zlib.compress(_build_tounicode_cmap(used_gids), level=6)
        tounicode_id = add_obj(
            f"<< /Length {len(tounicode_bytes)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + tounicode_bytes
            + b"\nendstream"
        )
        font_id = add_obj(
            (
                f"<< /Type /Font /Subtype /Type0 /BaseFont /AsliRateUnicode "
                f"/Encoding /Identity-H /DescendantFonts [{cid_font_id} 0 R] "
                f"/ToUnicode {tounicode_id} 0 R >>"
            ).encode("ascii")
        )
    else:
        font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for raw_stream in pages_streams:
        comp = zlib.compress(raw_stream, level=6)
        content_id = add_obj(
            f"<< /Length {len(comp)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + comp
            + b"\nendstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 595.28 841.89] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


def export_pdf_bytes(
    response: AnalyzeResponse,
    *,
    offer_name: str = "Loan offer",
    is_synthetic: bool = True,
    exported_at: str | None = None,
) -> bytes:
    """Export a clean, multi-page Unicode PDF report with ₹ symbol support (F03)."""
    ttf_path = _find_unicode_ttf()
    metrics: _TrueTypeMetrics | None = None
    if ttf_path is not None:
        try:
            cand = _TrueTypeMetrics(ttf_path)
            if cand.has_rupee:
                metrics = cand
        except Exception:
            metrics = None

    use_rupee = metrics is not None
    used_gids: dict[int, int] = {}
    meta = _export_meta_dict(
        response, offer_name=offer_name, is_synthetic=is_synthetic, exported_at=exported_at
    )

    page_w, page_h = 595.28, 841.89
    margin_x = 44.0
    content_w = page_w - 2 * margin_x
    bottom_y = 52.0

    pages_cmds: list[list[str]] = []
    cur_cmds: list[str] = []
    y = page_h - 48.0

    def new_page() -> None:
        nonlocal cur_cmds, y
        if cur_cmds:
            pages_cmds.append(cur_cmds)
        cur_cmds = []
        # Subtle top accent bar
        cur_cmds.append("0.400 0.220 0.839 rg")
        cur_cmds.append(f"0 {page_h - 6:.2f} {page_w:.2f} 6 re f")
        y = page_h - 42.0

    def ensure_space(needed: float) -> None:
        if y - needed < bottom_y:
            new_page()

    def draw_rect(x: float, ry: float, w: float, h: float, fill_rgb: tuple[float, float, float], stroke_rgb: tuple[float, float, float] | None = None) -> None:
        cur_cmds.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
        if stroke_rgb:
            cur_cmds.append(f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG 0.6 w")
            cur_cmds.append(f"{x:.2f} {ry:.2f} {w:.2f} {h:.2f} re B")
        else:
            cur_cmds.append(f"{x:.2f} {ry:.2f} {w:.2f} {h:.2f} re f")

    def draw_text(x: float, ty: float, text: str, size: float = 9.5, rgb: tuple[float, float, float] = (0.09, 0.086, 0.161)) -> None:
        encoded = metrics.encode_hex(text, used_gids) if metrics is not None else _pdf_escape_ascii(text)
        cur_cmds.append(
            f"BT /F1 {size:.2f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg 1 0 0 1 {x:.2f} {ty:.2f} Tm {encoded} Tj ET"
        )

    def draw_wrapped(text: str, *, size: float = 9.5, line_h: float = 13.5, x: float = margin_x, max_w: float = content_w, rgb: tuple[float, float, float] = (0.09, 0.086, 0.161)) -> None:
        nonlocal y
        for line in _wrap_text(text, max_w, size, metrics):
            ensure_space(line_h)
            draw_text(x, y, line, size=size, rgb=rgb)
            y -= line_h

    def draw_section_title(title: str) -> None:
        nonlocal y
        ensure_space(28)
        y -= 6
        draw_text(margin_x, y, title, size=11.5, rgb=(0.376, 0.208, 0.788))
        y -= 5
        cur_cmds.append("0.875 0.859 0.922 RG 0.8 w")
        cur_cmds.append(f"{margin_x:.2f} {y:.2f} m {margin_x + content_w:.2f} {y:.2f} l S")
        y -= 13

    def draw_kv_row(label: str, value: str, *, highlight: bool = False) -> None:
        nonlocal y
        ensure_space(16)
        if highlight:
            draw_rect(margin_x, y - 3.5, content_w, 15.5, (0.961, 0.949, 0.988))
        draw_text(margin_x + 6, y, label, size=9.0, rgb=(0.329, 0.322, 0.408))
        val_lines = _wrap_text(value, content_w - 205, 9.0, metrics)
        draw_text(margin_x + 200, y, val_lines[0], size=9.0, rgb=(0.09, 0.086, 0.161))
        y -= 14.5
        for extra in val_lines[1:]:
            ensure_space(13)
            draw_text(margin_x + 200, y, extra, size=9.0, rgb=(0.09, 0.086, 0.161))
            y -= 13.0

    # --- Page 1 header ---
    new_page()
    # Approved Option 01 AR navy icon tile (pure PDF vector, 28x28 pt)
    tile_x, tile_y, tile_s = margin_x, y - 8.0, 28.0
    k = tile_s / 128.0
    r_pt = 30.0 * k
    # Rounded square path using cubic Bezier quarter arcs
    c = 0.55228475 * r_pt
    tx0, ty0, tx1, ty1 = tile_x, tile_y, tile_x + tile_s, tile_y + tile_s
    cur_cmds.append(
        "0.047 0.110 0.231 rg "
        f"{tx0 + r_pt:.2f} {ty0:.2f} m {tx1 - r_pt:.2f} {ty0:.2f} l "
        f"{tx1 - r_pt + c:.2f} {ty0:.2f} {tx1:.2f} {ty0 + r_pt - c:.2f} {tx1:.2f} {ty0 + r_pt:.2f} c "
        f"{tx1:.2f} {ty1 - r_pt:.2f} l "
        f"{tx1:.2f} {ty1 - r_pt + c:.2f} {tx1 - r_pt + c:.2f} {ty1:.2f} {tx1 - r_pt:.2f} {ty1:.2f} c "
        f"{tx0 + r_pt:.2f} {ty1:.2f} l "
        f"{tx0 + r_pt - c:.2f} {ty1:.2f} {tx0:.2f} {ty1 - r_pt + c:.2f} {tx0:.2f} {ty1 - r_pt:.2f} c "
        f"{tx0:.2f} {ty0 + r_pt:.2f} l "
        f"{tx0:.2f} {ty0 + r_pt - c:.2f} {tx0 + r_pt - c:.2f} {ty0:.2f} {tx0 + r_pt:.2f} {ty0:.2f} c f"
    )
    sc = 0.903 * k
    ox = tile_x + 17.0 * k
    oy_top = tile_y + tile_s - 34.0 * k

    def _px(sx: float) -> float:
        return ox + sx * sc

    def _py(sy: float) -> float:
        return oy_top - sy * sc

    # White A + shared leg
    cur_cmds.append(
        "1 1 1 rg "
        f"{_px(33.8):.2f} {_py(2):.2f} m {_px(44.2):.2f} {_py(2):.2f} l "
        f"{_px(74.6):.2f} {_py(64):.2f} l {_px(63.4):.2f} {_py(64):.2f} l "
        f"{_px(39.0):.2f} {_py(13.6):.2f} l {_px(11.8):.2f} {_py(64):.2f} l "
        f"{_px(0.6):.2f} {_py(64):.2f} l f"
    )
    # White R bowl + leg
    cur_cmds.append(
        "1 1 1 rg "
        f"{_px(52.6):.2f} {_py(2):.2f} m {_px(79.5):.2f} {_py(2):.2f} l "
        f"{_px(93.2):.2f} {_py(2):.2f} {_px(101.6):.2f} {_py(10.6):.2f} {_px(101.6):.2f} {_py(22.0):.2f} c "
        f"{_px(101.6):.2f} {_py(31.8):.2f} {_px(95.3):.2f} {_py(39.3):.2f} {_px(85.4):.2f} {_py(41.2):.2f} c "
        f"{_px(100.4):.2f} {_py(64):.2f} l {_px(88.2):.2f} {_py(64):.2f} l "
        f"{_px(74.2):.2f} {_py(42.1):.2f} l "
        f"{_px(72.1):.2f} {_py(42.1):.2f} {_px(69.8):.2f} {_py(42.0):.2f} {_px(67.8):.2f} {_py(41.7):.2f} c "
        f"{_px(64.2):.2f} {_py(34.4):.2f} l "
        f"{_px(68.5):.2f} {_py(34.6):.2f} {_px(74.0):.2f} {_py(34.6):.2f} {_px(78.6):.2f} {_py(34.1):.2f} c "
        f"{_px(86.7):.2f} {_py(33.2):.2f} {_px(91.2):.2f} {_py(28.4):.2f} {_px(91.2):.2f} {_py(22.0):.2f} c "
        f"{_px(91.2):.2f} {_py(15.2):.2f} {_px(86.5):.2f} {_py(10.8):.2f} {_px(78.6):.2f} {_py(10.8):.2f} c "
        f"{_px(56.9):.2f} {_py(10.8):.2f} l f"
    )
    # Violet S-curve (#8E70E8)
    cur_cmds.append(
        "0.557 0.439 0.910 rg "
        f"{_px(16.5):.2f} {_py(55.6):.2f} m "
        f"{_px(24.5):.2f} {_py(55.4):.2f} {_px(33.2):.2f} {_py(52.2):.2f} {_px(42.0):.2f} {_py(46.0):.2f} c "
        f"{_px(50.8):.2f} {_py(39.8):.2f} {_px(59.0):.2f} {_py(33.6):.2f} {_px(72.5):.2f} {_py(32.8):.2f} c "
        f"{_px(83.8):.2f} {_py(32.6):.2f} l "
        f"{_px(87.2):.2f} {_py(31.1):.2f} {_px(89.2):.2f} {_py(28.5):.2f} {_px(90.0):.2f} {_py(25.0):.2f} c "
        f"{_px(72.5):.2f} {_py(25.2):.2f} l "
        f"{_px(56.8):.2f} {_py(26.2):.2f} {_px(47.0):.2f} {_py(33.4):.2f} {_px(37.8):.2f} {_py(40.0):.2f} c "
        f"{_px(30.8):.2f} {_py(45.0):.2f} {_px(24.6):.2f} {_py(47.3):.2f} {_px(20.6):.2f} {_py(47.7):.2f} c f"
    )
    draw_text(margin_x + tile_s + 10.0, y, "AsliRate Loan Analysis Report", size=18.0, rgb=(0.047, 0.110, 0.231))
    y -= 22
    badge_line = (
        f"Offer: {offer_name}  |  "
        + ("SYNTHETIC SAMPLE" if is_synthetic else "USER-SUPPLIED TERMS")
        + f"  |  Engine v{ENGINE_VERSION}"
    )
    draw_wrapped(badge_line, size=9.0, line_h=12.5, rgb=(0.329, 0.322, 0.408))
    draw_wrapped(
        f"Exported: {meta['exported_at_utc']}  |  APR method: {APR_CONVENTION} (nominal 12 × monthly IRR)",
        size=8.3,
        line_h=11.5,
        rgb=(0.329, 0.322, 0.408),
    )
    y -= 6

    # Disclaimer strip
    draw_rect(margin_x, y - 34, content_w, 38, (1.0, 0.945, 0.808), (0.88, 0.78, 0.56))
    y -= 11
    disc_lines = _wrap_text(meta["disclaimer"], content_w - 16, 8.0, metrics)
    for dl in disc_lines[:3]:
        draw_text(margin_x + 8, y, dl, size=8.0, rgb=(0.522, 0.275, 0.0))
        y -= 10.5
    y -= 12

    offer = response.reconciliation.offer
    if response.status == "ok" and response.analysis is not None:
        a = response.analysis
        # Summary KPI box row
        ensure_space(56)
        box_w = (content_w - 24) / 4
        kpis = [
            ("Loan Principal", _money_str(a.principal_rs, use_rupee), (0.09, 0.086, 0.161)),
            ("Total Repayment", _money_str(a.total_repayable_rs, use_rupee), (0.09, 0.086, 0.161)),
            ("Net Disbursed", _money_str(a.net_disbursal_rs, use_rupee), (0.09, 0.086, 0.161)),
            ("APR Estimate", fmt_pct(a.asli_rate_apr_estimate_pct), (0.012, 0.420, 0.537)),
        ]
        for idx, (k_label, k_val, k_rgb) in enumerate(kpis):
            bx = margin_x + idx * (box_w + 8)
            draw_rect(bx, y - 42, box_w, 46, (1.0, 1.0, 1.0), (0.875, 0.859, 0.922))
            draw_text(bx + 8, y - 14, k_label, size=7.8, rgb=(0.329, 0.322, 0.408))
            draw_text(bx + 8, y - 31, k_val, size=11.0, rgb=k_rgb)
        y -= 58

        draw_section_title("Verdict & Key Rate Conventions")
        draw_kv_row("Verdict (educational heuristic)", a.verdict.value, highlight=True)
        draw_kv_row("Stated headline rate", fmt_pct(a.advertised_rate_pct))
        draw_kv_row("AsliRate APR estimate (12 × monthly IRR)", fmt_pct(a.asli_rate_apr_estimate_pct), highlight=True)
        draw_kv_row("Effective annual rate (1 + r)^12 - 1", fmt_pct(a.effective_annual_pct))
        draw_kv_row("Clean loan reference rate", fmt_pct(a.clean_loan_rate_reference_pct))
        draw_kv_row("All-in borrowing cost", _money_str(a.all_in_cost_rs, use_rupee), highlight=True)
        draw_kv_row("Total interest", _money_str(a.interest_rs, use_rupee))
        draw_kv_row("Upfront charges (incl. disclosed tax)", _money_str(a.upfront_charges_rs, use_rupee))
        draw_kv_row("Financed charges", _money_str(a.financed_charges_rs, use_rupee))
        draw_kv_row("Disclosed GST on charges", _money_str(a.gst_rs, use_rupee))
        draw_kv_row("Structure effect", _money_str(a.structure_effect_rs, use_rupee))
        draw_kv_row("Add-on effect", _money_str(a.addon_effect_rs, use_rupee))
        draw_kv_row("Extra cost vs advertised", _money_str(a.extra_cost_vs_advertised_rs, use_rupee))
        draw_kv_row("Prepayment regime (info)", a.prepay_regime.value)

        if offer is not None:
            draw_section_title("Input Basis & Disclosed Charges")
            draw_kv_row("Lender", f"{offer.lender_name} ({offer.lender_category.value})")
            draw_kv_row("Product / rate basis", f"{offer.product_type.value} | {offer.rate.basis.value} | {offer.rate.rate_type.value}")
            draw_kv_row("Tenure / dates", f"{offer.tenure_months} months | sanction {offer.sanction_date} | first EMI {offer.first_emi_date}")
            if offer.charges:
                for idx, ch in enumerate(offer.charges, start=1):
                    pre = charge_amount_pre_tax(ch, offer.principal_rs)
                    timing = ch.timing.value if ch.timing else "unknown"
                    tax_desc = (
                        f"{fmt_pct(ch.tax.rate_pct)} GST"
                        if ch.tax.status == TaxStatus.RATE_STATED and ch.tax.rate_pct is not None
                        else ch.tax.status.value
                    )
                    draw_kv_row(
                        f"Charge {idx}: {ch.kind.value.replace('_', ' ')}",
                        f"{_money_str(pre, use_rupee)} | {timing} | tax: {tax_desc}",
                        highlight=(idx % 2 == 0),
                    )
            else:
                draw_kv_row("Charges", "No charges disclosed (fee-free baseline)")

        if a.flags:
            draw_section_title("Deterministic Flags & Observations")
            for f in a.flags:
                draw_wrapped(
                    f"[{f.severity.value}] {f.code.value}: {render_flag_explanation(f)}",
                    size=8.6,
                    line_h=12.0,
                )
                y -= 2.5

        draw_section_title("Questions to Ask the Lender")
        for idx, q in enumerate(select_questions(a.flags), start=1):
            draw_wrapped(f"{idx}. {q}", size=8.6, line_h=12.0)
            y -= 2.0

        if a.schedule:
            draw_section_title("Modelled Repayment Schedule")
            ensure_space(18)
            cols = [margin_x, margin_x + 40, margin_x + 112, margin_x + 195, margin_x + 275, margin_x + 355, margin_x + 432]
            draw_rect(margin_x, y - 3.5, content_w, 15, (0.961, 0.949, 0.988))
            headers = ["Mo", "Due Date", "Opening", "Interest", "Principal", "Payment", "Closing"]
            for cx, h in zip(cols, headers):
                draw_text(cx + 3, y, h, size=8.0, rgb=(0.329, 0.322, 0.408))
            y -= 13.5
            for idx, sr in enumerate(a.schedule):
                ensure_space(13)
                if idx % 2 == 1:
                    draw_rect(margin_x, y - 2.8, content_w, 12.2, (0.984, 0.980, 0.992))
                vals = [
                    str(sr.month),
                    sr.due_date.isoformat() if sr.due_date else "-",
                    _money_str(sr.opening_rs, use_rupee),
                    _money_str(sr.interest_rs, use_rupee),
                    _money_str(sr.principal_rs, use_rupee),
                    _money_str(sr.pay_rs, use_rupee),
                    _money_str(sr.closing_rs, use_rupee),
                ]
                for cx, val in zip(cols, vals):
                    draw_text(cx + 3, y, val, size=7.6)
                y -= 12.0
    else:
        draw_section_title("Validation / Review Required")
        draw_kv_row("Status", f"{response.status} ({response.reason_code.value if response.reason_code else 'NEEDS_REVIEW'})", highlight=True)
        for iss in response.reconciliation.issues:
            draw_wrapped(f"[{iss.severity.value}] {iss.code.value} ({iss.path or 'offer'}): {iss.message}", size=8.8, line_h=12.5)
            y -= 2.0

    # Assumptions footer
    draw_section_title("Method & Limitations")
    draw_wrapped(footer_text().replace("\n", " "), size=7.8, line_h=11.0, rgb=(0.329, 0.322, 0.408))
    if not use_rupee:
        draw_wrapped(
            "Note: No Unicode TrueType font containing U+20B9 was found on this host; currency values use 'Rs. ' prefix.",
            size=7.6,
            line_h=10.5,
            rgb=(0.522, 0.275, 0.0),
        )

    pages_cmds.append(cur_cmds)

    # Stamp page numbers on every page
    total_pages = len(pages_cmds)
    page_streams: list[bytes] = []
    for pno, cmds in enumerate(pages_cmds, start=1):
        footer_label = f"AsliRate v{ENGINE_VERSION}  |  Page {pno} of {total_pages}"
        encoded = metrics.encode_hex(footer_label, used_gids) if metrics is not None else _pdf_escape_ascii(footer_label)
        cmds.append(
            f"BT /F1 7.60 Tf 0.45 0.45 0.52 rg 1 0 0 1 {margin_x:.2f} 24.00 Tm {encoded} Tj ET"
        )
        page_streams.append("\n".join(cmds).encode("latin-1"))

    return _assemble_pdf(page_streams, metrics, used_gids)

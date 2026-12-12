"""Tiny generators for realistic-looking test documents: PDFs, PNGs and HTML email.

Used only by the fake provider (development). No third-party packages: the
PDFs are plain PDF 1.4 with the standard Helvetica fonts, so ``pypdf`` (and
any PDF viewer) can read them, and the PNGs are written with ``zlib``.
Text must be ASCII-safe (write "Rs", not the rupee sign).
"""

from __future__ import annotations

import html
import struct
import textwrap
import zlib
from dataclasses import dataclass, field

Color = tuple[float, float, float]

PAGE_W, PAGE_H = 595, 842  # A4 in points
MARGIN = 48


def _esc(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _rgb(color: Color) -> str:
    return " ".join(f"{c:.3f}" for c in color)


@dataclass
class _Page:
    ops: list[str] = field(default_factory=list)


class PdfBuilder:
    """Top-to-bottom page layout with automatic page breaks."""

    def __init__(self) -> None:
        self.pages: list[_Page] = [_Page()]
        self.y = PAGE_H - MARGIN

    @property
    def _ops(self) -> list[str]:
        return self.pages[-1].ops

    def _need(self, height: float) -> None:
        if self.y - height < MARGIN + 30:
            self.pages.append(_Page())
            self.y = PAGE_H - MARGIN

    def rect(self, x: float, y: float, w: float, h: float, color: Color) -> None:
        self._ops.append(f"{_rgb(color)} rg {x:.1f} {y:.1f} {w:.1f} {h:.1f} re f")

    def text_at(self, x: float, y: float, text: str, size: float = 10, bold: bool = False,
                color: Color = (0.1, 0.1, 0.12)) -> None:
        font = "F2" if bold else "F1"
        self._ops.append(f"BT {_rgb(color)} rg /{font} {size} Tf {x:.1f} {y:.1f} Td ({_esc(text)}) Tj ET")

    def hline(self, color: Color = (0.82, 0.84, 0.87)) -> None:
        self._ops.append(f"{_rgb(color)} RG 0.6 w {MARGIN} {self.y:.1f} m {PAGE_W - MARGIN} {self.y:.1f} l S")

    def band(self, issuer: str, tagline: str, color: Color) -> None:
        self.rect(0, PAGE_H - 78, PAGE_W, 78, color)
        self.text_at(MARGIN, PAGE_H - 44, issuer, 20, True, (1, 1, 1))
        self.text_at(MARGIN, PAGE_H - 62, tagline, 9, False, (0.92, 0.94, 0.98))
        self.y = PAGE_H - 110

    def heading(self, text: str, size: float = 14) -> None:
        self._need(size + 12)
        self.text_at(MARGIN, self.y, text, size, True)
        self.y -= size + 8

    def para(self, text: str, size: float = 9.5, color: Color = (0.2, 0.22, 0.26)) -> None:
        width = int((PAGE_W - 2 * MARGIN) / (size * 0.5))
        for line in textwrap.wrap(text, width) or [""]:
            self._need(size + 4)
            self.text_at(MARGIN, self.y, line, size, False, color)
            self.y -= size + 4
        self.y -= 4

    def fields(self, pairs: list[tuple[str, str]]) -> None:
        """Label/value pairs in two columns."""
        half = (PAGE_W - 2 * MARGIN) / 2
        for i in range(0, len(pairs), 2):
            self._need(28)
            for j, (label, value) in enumerate(pairs[i:i + 2]):
                x = MARGIN + j * half
                self.text_at(x, self.y, label.upper(), 7, False, (0.45, 0.48, 0.53))
                self.text_at(x, self.y - 12, value, 10, True)
            self.y -= 30
        self.y -= 2

    def table(self, headers: list[str], rows: list[list[str]], widths: list[float],
              accent: Color = (0.93, 0.94, 0.96)) -> None:
        total = sum(widths)
        scale = (PAGE_W - 2 * MARGIN) / total
        xs = [MARGIN]
        for w in widths[:-1]:
            xs.append(xs[-1] + w * scale)
        self._need(40)
        self.rect(MARGIN, self.y - 5, PAGE_W - 2 * MARGIN, 18, accent)
        for x, h in zip(xs, headers):
            self.text_at(x + 4, self.y, h, 8, True)
        self.y -= 18
        for row in rows:
            self._need(16)
            for x, cell in zip(xs, row):
                self.text_at(x + 4, self.y, cell, 8.5)
            self.y -= 6
            self.hline()
            self.y -= 10
        self.y -= 6

    def footer_all(self, text: str) -> None:
        for number, page in enumerate(self.pages, 1):
            page.ops.append(f"BT 0.5 0.52 0.56 rg /F1 7 Tf {MARGIN} 28 Td "
                            f"({_esc(f'{text}    Page {number} of {len(self.pages)}')}) Tj ET")

    def build(self) -> bytes:
        objects: list[bytes] = []
        page_ids = []
        # 1 catalog, 2 pages, 3/4 fonts, then (page, content) pairs
        for i, page in enumerate(self.pages):
            page_ids.append(5 + 2 * i)
        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join(f"{p} 0 R" for p in page_ids)
        objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(self.pages)} >>".encode())
        for base in ("Helvetica", "Helvetica-Bold"):
            objects.append(f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} "
                           "/Encoding /WinAnsiEncoding >>".encode())
        for i, page in enumerate(self.pages):
            stream = "\n".join(page.ops).encode("latin-1")
            objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
                           f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                           f"/Contents {6 + 2 * i} 0 R >>".encode())
            objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        for offset in offsets:
            out += f"{offset:010d} 00000 n \n".encode()
        out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                f"startxref\n{xref}\n%%EOF\n").encode()
        return bytes(out)


def document_pdf(issuer: str, tagline: str, color: Color, title: str,
                 fields: list[tuple[str, str]] | None = None,
                 table: tuple[list[str], list[list[str]], list[float]] | None = None,
                 paragraphs: list[str] | None = None, footer: str = "",
                 after_table: list[str] | None = None) -> bytes:
    """A one-issuer document: coloured header band, title, key fields, a table, notes."""
    pdf = PdfBuilder()
    pdf.band(issuer, tagline, color)
    pdf.heading(title)
    for text in paragraphs or []:
        pdf.para(text)
    if fields:
        pdf.fields(fields)
    if table:
        pdf.table(*table)
    for text in after_table or []:
        pdf.para(text)
    pdf.footer_all(footer or f"{issuer}. This is a computer-generated document.")
    return pdf.build()


def letter_pdf(title: str, lines: list[str], footer: str = "") -> bytes:
    """A plain typed letter or deed: no colour band, serif-like spacing."""
    pdf = PdfBuilder()
    pdf.y = PAGE_H - 80
    pdf.heading(title, 16)
    pdf.y -= 6
    for line in lines:
        if line.startswith("## "):
            pdf.y -= 4
            pdf.heading(line[3:], 11)
        else:
            pdf.para(line, 10, (0.12, 0.12, 0.14))
    if footer:
        pdf.footer_all(footer)
    return pdf.build()


# ------------------------------------------------------------------- PNG
def png(width: int, height: int, top: Color, bottom: Color, sun: bool = False) -> bytes:
    """A gradient picture (a sky), optionally with a sun and a sea line."""
    rows = []
    cx, cy, r = width * 0.62, height * 0.58, height * 0.16
    for y in range(height):
        t = y / max(height - 1, 1)
        base = [int(255 * (a + (b - a) * t)) for a, b in zip(top, bottom)]
        row = bytearray([0])
        for x in range(width):
            pixel = base
            if sun and (x - cx) ** 2 + (y - cy) ** 2 < r * r:
                pixel = [255, 214, 120]
            if y > height * 0.68:
                pixel = [int(c * 0.55) for c in base[:2]] + [min(255, int(base[2] * 0.9) + 40)]
            row += bytes(pixel)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def text_picture(lines: list[str], width: int = 640, height: int = 400,
                 paper: tuple[int, int, int] = (246, 240, 222), ink: tuple[int, int, int] = (30, 40, 70),
                 tilt: float = -2.5) -> bytes:
    """A photo-like scan of a paper with text on it, for AI picture reading.

    Uses Pillow when it is installed (it comes with fastembed); without it the
    picture is a plain gradient, which is enough for the rules-only tests.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return png(width // 4, height // 4, (paper[0] / 255, paper[1] / 255, paper[2] / 255),
                   (0.6, 0.6, 0.6))
    import io

    canvas = Image.new("RGB", (width, height), (92, 84, 74))  # the table under the paper
    sheet = Image.new("RGB", (width - 60, height - 50), paper)
    draw = ImageDraw.Draw(sheet)
    try:
        title = ImageFont.load_default(size=24)
        body = ImageFont.load_default(size=19)
    except TypeError:  # very old Pillow
        title = body = ImageFont.load_default()
    y = 22
    for number, line in enumerate(lines):
        draw.text((26, y), line, fill=ink, font=title if number == 0 else body)
        y += 38 if number == 0 else 30
    sheet = sheet.rotate(tilt, expand=True, fillcolor=(92, 84, 74))
    canvas.paste(sheet, ((width - sheet.width) // 2, (height - sheet.height) // 2))
    out = io.BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    return out.getvalue()


# ------------------------------------------------------------- HTML mail
def mail_html(brand: str, color: str, paragraphs: list[str],
              rows: list[tuple[str, str]] | None = None, button: str | None = None,
              footer: str = "", greeting: str = "Dear Asha Rao,") -> str:
    """Table-based HTML in the style banks and services use for transactional mail."""
    def esc(text: str) -> str:
        return html.escape(text, quote=True)

    body = "".join(f'<p style="margin:0 0 14px">{esc(p)}</p>' for p in paragraphs)
    table = ""
    if rows:
        cells = "".join(
            f'<tr><td style="padding:8px 12px;border-bottom:1px solid #e6e8ec;color:#5b6370">{esc(k)}</td>'
            f'<td style="padding:8px 12px;border-bottom:1px solid #e6e8ec;font-weight:600">{esc(v)}</td></tr>'
            for k, v in rows)
        table = (f'<table role="presentation" width="100%" cellspacing="0" '
                 f'style="border:1px solid #e6e8ec;border-radius:6px;margin:6px 0 18px">{cells}</table>')
    action = (f'<p style="margin:8px 0 18px"><span style="display:inline-block;background:{color};'
              f'color:#fff;padding:10px 18px;border-radius:4px;font-weight:600">{esc(button)}</span></p>'
              if button else "")
    return (
        '<!DOCTYPE html><html><body style="margin:0;background:#f2f4f7;'
        'font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1f2430">'
        '<table role="presentation" width="100%" cellspacing="0" style="background:#f2f4f7;padding:24px 0">'
        '<tr><td align="center"><table role="presentation" width="600" cellspacing="0" '
        'style="background:#fff;border-radius:8px;overflow:hidden">'
        f'<tr><td style="background:{color};color:#fff;padding:18px 24px;font-size:20px;'
        f'font-weight:700">{esc(brand)}</td></tr>'
        f'<tr><td style="padding:24px"><p style="margin:0 0 14px">{esc(greeting)}</p>'
        f'{body}{table}{action}</td></tr>'
        f'<tr><td style="padding:16px 24px;background:#f7f8fa;color:#7a828f;font-size:11px">'
        f'{esc(footer)}</td></tr></table></td></tr></table></body></html>')


def mail_text(paragraphs: list[str], rows: list[tuple[str, str]] | None = None,
              footer: str = "", greeting: str = "Dear Asha Rao,") -> str:
    """The plain-text part that goes with ``mail_html``."""
    lines = [greeting, ""] + [p + "\n" for p in paragraphs]
    if rows:
        lines += [f"{k}: {v}" for k, v in rows] + [""]
    if footer:
        lines += ["--", footer]
    return "\n".join(lines).strip()

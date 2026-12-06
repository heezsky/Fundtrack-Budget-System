"""Dependency-free PDF and Excel writers.

Reports and the Audit Trail both export the same shape (a title, a period line
and a table of text rows), so one small writer each keeps the buttons working
without adding a PDF or spreadsheet library to requirements.txt.
"""

import re
import zipfile
from xml.sax.saxutils import escape

PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN = 36
FONT_SIZE = 8
LINE_HEIGHT = 13
ROWS_PER_PAGE = 48


def _ascii(text):
    """PDF base fonts only cover Latin-1; swap the peso sign and drop the rest."""

    text = str(text).replace("₱", "PHP ")
    return text.encode("latin-1", "replace").decode("latin-1")


def _pdf_text(text):
    return (
        _ascii(text)
        .replace("\\", r"\\")
        .replace("(", r"\(")
        .replace(")", r"\)")
    )


def _clip(text, width, size=FONT_SIZE):
    """Rough character fit for Helvetica: average glyph is about 0.52 em."""

    limit = max(int(width / (size * 0.52)), 1)
    text = str(text)
    if len(text) <= limit:
        return text
    return text[: max(limit - 3, 0)] + "..."


def _cell(x, y, text, size=FONT_SIZE, bold=False):
    font = "F2" if bold else "F1"
    return (
        f"BT /{font} {size} Tf {x:.1f} {y:.1f} Td "
        f"({_pdf_text(text)}) Tj ET\n"
    )


def _column_layout(columns, weights=None):
    usable = PAGE_WIDTH - (MARGIN * 2)
    weights = list(weights or [1] * len(columns))
    total = float(sum(weights)) or 1.0
    layout = []
    x = MARGIN
    for weight in weights:
        width = usable * (weight / total)
        layout.append((x, width))
        x += width
    return layout


def write_pdf(path, title, subtitle, columns, rows, weights=None, summary=None):
    """Write a simple table PDF. Rows hold plain text, already formatted."""

    layout = _column_layout(columns, weights)
    pages = []

    row_groups = [
        rows[index : index + ROWS_PER_PAGE]
        for index in range(0, len(rows), ROWS_PER_PAGE)
    ] or [[]]

    for number, group in enumerate(row_groups, start=1):

        parts = []
        parts.append(_cell(MARGIN, PAGE_HEIGHT - 60, title, 14, bold=True))
        parts.append(_cell(MARGIN, PAGE_HEIGHT - 78, subtitle, 9))

        header_y = PAGE_HEIGHT - 106

        if summary:
            line = "     ".join(f"{label}: {value}" for label, value in summary)
            parts.append(_cell(MARGIN, PAGE_HEIGHT - 96, line, 9, bold=True))
            header_y = PAGE_HEIGHT - 122
        for (x, width), heading in zip(layout, columns):
            parts.append(_cell(x, header_y, _clip(heading, width, 8), 8, bold=True))
        parts.append(
            f"{MARGIN} {header_y - 4:.1f} m "
            f"{PAGE_WIDTH - MARGIN} {header_y - 4:.1f} l S\n"
        )

        y = header_y - 20
        for row in group:
            for (x, width), value in zip(layout, row):
                parts.append(_cell(x, y, _clip(value, width - 6)))
            y -= LINE_HEIGHT

        parts.append(
            _cell(
                MARGIN,
                28,
                f"FundTrack | Marikina Polytechnic College   "
                f"Page {number} of {len(row_groups)}",
                8,
            )
        )
        pages.append("".join(parts))

    _write_pdf_document(path, pages)


def _write_pdf_document(path, pages_content):

    count = len(pages_content)
    font_regular = 3 + (2 * count)
    font_bold = font_regular + 1

    kids = " ".join(f"{3 + (2 * index)} 0 R" for index in range(count))

    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>",
    ]

    for index, content in enumerate(pages_content):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 {font_regular} 0 R "
            f"/F2 {font_bold} 0 R >> >> "
            f"/Contents {4 + (2 * index)} 0 R >>"
        )
        objects.append(
            f"<< /Length {len(content.encode('latin-1'))} >>\n"
            f"stream\n{content}endstream"
        )

    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []

    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")

    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1")
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("latin-1")

    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode("latin-1")

    with open(path, "wb") as handle:
        handle.write(out)


def _column_letter(index):

    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _sheet_cell(reference, value):

    if isinstance(value, bool):
        value = "Yes" if value else "No"

    if isinstance(value, (int, float)):
        return f'<c r="{reference}"><v>{value}</v></c>'

    text = escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value)))
    return f'<c r="{reference}" t="inlineStr"><is><t>{text}</t></is></c>'


def write_xlsx(path, title, subtitle, columns, rows, summary=None):
    """Write a minimal .xlsx workbook: a title, a subtitle and one table."""

    sheet_rows = [[title], [subtitle], []]

    if summary:
        sheet_rows.extend([list(pair) for pair in summary])
        sheet_rows.append([])

    sheet_rows.append(list(columns))
    sheet_rows.extend([list(row) for row in rows])

    xml_rows = []
    for row_number, values in enumerate(sheet_rows, start=1):

        cells = "".join(
            _sheet_cell(f"{_column_letter(index)}{row_number}", value)
            for index, value in enumerate(values)
        )
        xml_rows.append(f'<row r="{row_number}">{cells}</row>')

    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/'
        'spreadsheetml/2006/main"><sheetData>'
        + "".join(xml_rows)
        + "</sheetData></worksheet>"
    )

    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/'
        'spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships"><sheets><sheet name="Report" sheetId="1" '
        'r:id="rId1"/></sheets></workbook>'
    )

    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships"><Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )

    package_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships"><Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
        'content-types"><Default Extension="rels" ContentType="application/'
        'vnd.openxmlformats-package.relationships+xml"/><Default '
        'Extension="xml" ContentType="application/xml"/><Override '
        'PartName="/xl/workbook.xml" ContentType="application/vnd.'
        'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="'
        'application/vnd.openxmlformats-officedocument.spreadsheetml.'
        'worksheet+xml"/></Types>'
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", package_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/worksheets/sheet1.xml", sheet)

from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _pdf_safe_text(value):
    text = str(value if value is not None else "-")
    # Built-in Helvetica cannot render the Rupee glyph (U+20B9)
    return text.replace("₹", "Rs.")


def export_table(file_path, title, headers, rows, summary=None):
    """Export a titled report table with wrapped cells to a landscape A4 PDF."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(target),
        pagesize=landscape(A4),
        leftMargin=28,
        rightMargin=28,
        topMargin=28,
        bottomMargin=28,
    )
    styles = getSampleStyleSheet()
    cell_style = ParagraphStyle(
        "ReportCell",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#1E293B"),
    )
    header_style = ParagraphStyle(
        "ReportHeader",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.white,
    )
    meta_style = ParagraphStyle(
        "ReportMeta",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
    )

    story = [
        Paragraph(escape(_pdf_safe_text(title)), styles["Title"]),
        Paragraph(
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            meta_style,
        ),
        Spacer(1, 12),
    ]

    table_data = [[Paragraph(escape(_pdf_safe_text(h)), header_style) for h in headers]]
    if rows:
        for row in rows:
            table_data.append([
                Paragraph(escape(_pdf_safe_text(cell)), cell_style)
                for cell in row
            ])
    else:
        empty_row = [Paragraph("No records found for this report.", cell_style)]
        empty_row.extend(Paragraph("", cell_style) for _ in range(max(0, len(headers) - 1)))
        table_data.append(empty_row)

    usable_width = landscape(A4)[0] - 56
    col_count = max(len(headers), 1)
    col_widths = [usable_width / col_count] * col_count
    if col_count == 4:
        col_widths = [
            usable_width * 0.14,
            usable_width * 0.24,
            usable_width * 0.38,
            usable_width * 0.24,
        ]
    elif col_count == 5:
        col_widths = [
            usable_width * 0.14,
            usable_width * 0.22,
            usable_width * 0.16,
            usable_width * 0.28,
            usable_width * 0.20,
        ]

    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#151E30")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
        ("TOPPADDING", (0, 0), (-1, 0), 8),
        ("TOPPADDING", (0, 1), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 6),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F6FA")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(table)
    if summary:
        story.extend([
            Spacer(1, 10),
            Paragraph(escape(_pdf_safe_text(summary)), meta_style),
        ])
    document.build(story)
    return str(target)
